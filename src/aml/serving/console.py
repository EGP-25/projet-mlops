"""Routes de la console analyste. L'interface React ne lit jamais SQLite directement."""

from __future__ import annotations

import json
from typing import Annotated, Literal

import pandas as pd
from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field

from aml.alerts.ranking import ranking_label
from aml.alerts.repository import AlertRepository
from aml.config import load_params
from aml.explain.alert_explanation import build_alert_explanation
from aml.explain.neighborhood import neighborhood_for_tx, normalize_lookback, transactions_path
from aml.explain.network_intelligence import build_network_intelligence
from aml.explain.report import build_report, render_report_html
from aml.paths import ROOT
from aml.privacy.masking import mask_account, public_account_summary, public_list_alert
from aml.serving.auth import (
    Principal,
    actor_name,
    can_view_all_cases,
    ensure_role,
    identity_store,
    require_console_access,
)
from aml.serving.model_store import ModelStore, directory_for_version, served_version
from aml.serving.settings import db_path, model_dir, ranking_mode

router = APIRouter(prefix="/v1/console", dependencies=[Depends(require_console_access)])
CurrentUser = Annotated[Principal, Depends(require_console_access)]

INVESTIGATION_ROLES = ("analyst", "supervisor")
CASE_WRITE_ROLES = ("analyst", "supervisor")


class DecisionIn(BaseModel):
    analyst_id: str | None = Field(default=None, min_length=1, max_length=64)
    decision: Literal["accepted", "rejected", "needs_investigation"]
    comment: str | None = Field(default=None, max_length=2000)


class CaseIn(BaseModel):
    analyst_id: str | None = Field(default=None, min_length=1, max_length=64)
    alert_id: int
    title: str | None = Field(default=None, max_length=200)
    priority: Literal["low", "medium", "high"] | None = None


class CaseEventIn(BaseModel):
    analyst_id: str | None = Field(default=None, min_length=1, max_length=64)
    action: Literal["assign", "start", "escalate", "close", "note"]
    detail: str | None = Field(default=None, max_length=2000)


def _repository() -> AlertRepository:
    path = db_path()
    if not path.exists():
        raise HTTPException(
            status_code=503,
            detail="Base absente. Lancez python scripts/init_db.py puis le scoring quotidien.",
        )
    return AlertRepository(path)


def _audit(principal: Principal, action: str, result: str, resource_type: str, resource_id: str | None) -> None:
    identity_store().write_audit(principal.username, principal.role, action, result, resource_type, resource_id)


def _public_alert(row: dict) -> dict:
    item = dict(row)
    raw = item.pop("reasons_json", "[]")
    try:
        item["reasons"] = json.loads(raw) if isinstance(raw, str) else raw
    except json.JSONDecodeError:
        item["reasons"] = []
    method = ranking_mode()
    item.setdefault("ranking_method", method)
    item.setdefault("ranking_label", ranking_label(method))
    if item.get("ranking_score") is None and item.get("risk_score") is not None:
        raw_score = item.get("raw_score")
        if method == "raw_score" and raw_score is not None:
            item["ranking_score"] = float(raw_score)
        else:
            item["ranking_score"] = float(item["risk_score"])
    return item


def _listed_version(repo: AlertRepository) -> str | None:
    """Limite les listes au modèle servi. Sans alerte de cette version, rien n'est filtré."""
    version = served_version()
    if version is None or repo.count_alerts(model_version=version) == 0:
        return None
    return version


def _metrics() -> dict:
    """Mesures du modèle servi : celles de son export, sinon le dernier rapport."""
    info_path = model_dir() / "model_info.json"
    if info_path.exists():
        exported = json.loads(info_path.read_text(encoding="utf-8")).get("metrics") or {}
        if "recall_at_k" in exported:
            return exported
    path = ROOT / "reports" / "metrics.json"
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def _require_investigation(principal: Principal) -> Principal:
    return ensure_role(principal, *INVESTIGATION_ROLES)


def _can_access_case(principal: Principal, case: dict) -> bool:
    if can_view_all_cases(principal):
        return True
    return str(case.get("analyst_id") or "") == principal.username


def _visible_case(principal: Principal, case: dict | None) -> dict | None:
    if case is None:
        return None
    if _can_access_case(principal, case):
        return case
    return None


@router.get("/overview")
def overview(principal: CurrentUser) -> dict:
    _require_investigation(principal)
    repo = _repository()
    alerts = repo.list_alerts(model_version=_listed_version(repo))
    counts = {"open": 0, "in_investigation": 0, "closed": 0}
    for alert in alerts:
        status = str(alert.get("status"))
        if status in counts:
            counts[status] += 1
    days = sorted({str(alert["scoring_date"]) for alert in alerts})
    drift = repo.latest_drift_reports(limit=1)
    return {
        "n_alerts": len(alerts),
        "counts": counts,
        "days": days,
        "daily_runs": repo.list_daily_runs(),
        "latest_drift": drift[0] if drift else None,
        "metrics": _metrics(),
        "ranking_method": ranking_mode(),
        "ranking_label": ranking_label(ranking_mode()),
    }


@router.get("/alerts")
def list_alerts(
    principal: CurrentUser,
    day: str | None = None,
    status: str | None = None,
    min_score: float = Query(default=0.0, ge=0.0, le=1.0),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> dict:
    _require_investigation(principal)
    repo = _repository()
    method = ranking_mode()
    version = _listed_version(repo)
    rows = repo.list_alerts(
        scoring_date=day,
        status=status,
        min_score=min_score,
        limit=limit,
        offset=offset,
        ranking_method=method,
        model_version=version,
    )
    return {
        "total": repo.count_alerts(
            scoring_date=day,
            status=status,
            min_score=min_score,
            model_version=version,
        ),
        "ranking_method": method,
        "ranking_label": ranking_label(method),
        "items": [public_list_alert(_public_alert(row)) for row in rows],
    }


@router.get("/alerts/{alert_id}/explanation")
def alert_explanation(alert_id: int, principal: CurrentUser) -> dict:
    """Explication d'enquête. Le rôle est vérifié avant toute lecture de l'alerte."""
    _require_investigation(principal)
    repo = _repository()
    alert = repo.get_alert(alert_id)
    if alert is None:
        _audit(principal, "view_explanation", "failure", "alert", str(alert_id))
        raise HTTPException(status_code=404, detail="Alerte introuvable.")
    payload = build_alert_explanation(_public_alert(alert))
    _audit(principal, "view_explanation", "success", "alert", str(alert_id))
    return payload


@router.get("/alerts/{alert_id}")
def get_alert(alert_id: int, principal: CurrentUser) -> dict:
    _require_investigation(principal)
    repo = _repository()
    alert = repo.get_alert(alert_id)
    if alert is None:
        _audit(principal, "view_alert", "failure", "alert", str(alert_id))
        raise HTTPException(status_code=404, detail="Alerte introuvable.")
    payload = _public_alert(alert)
    payload["history"] = [
        public_list_alert(_public_alert(row))
        for row in repo.get_account_history(str(alert["account_id"]), ranking_method=ranking_mode())
    ]
    payload["decisions"] = repo.list_decisions(alert_id)
    payload["case"] = _visible_case(principal, repo.get_case_for_alert(alert_id))
    _audit(principal, "view_alert", "success", "alert", str(alert_id))
    return payload


def _lookback_or_422(lookback: str | None) -> str:
    try:
        return normalize_lookback(lookback)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


def _graph_for_alert(alert: dict, lookback: str | None = None) -> dict:
    path = transactions_path()
    if not path.exists():
        raise HTTPException(status_code=503, detail="Jeu de virements introuvable pour l'analyse de graphe.")
    try:
        return neighborhood_for_tx(int(alert["tx_id"]), path, lookback)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("/alerts/{alert_id}/graph")
def alert_graph(alert_id: int, principal: CurrentUser, lookback: str | None = None) -> dict:
    """Voisinage d'enquête. Le rôle est vérifié avant toute lecture de l'alerte."""
    _require_investigation(principal)
    window = _lookback_or_422(lookback)
    repo = _repository()
    alert = repo.get_alert(alert_id)
    if alert is None:
        _audit(principal, "view_graph", "failure", "alert", str(alert_id))
        raise HTTPException(status_code=404, detail="Alerte introuvable.")
    payload = _graph_for_alert(alert, window)
    _audit(principal, "view_graph", "success", "alert", str(alert_id))
    return payload


@router.get("/alerts/{alert_id}/network")
def alert_network(alert_id: int, principal: CurrentUser, lookback: str | None = None) -> dict:
    """Analyse réseau locale. T vient de l'alerte ; le client ne peut pas le dépasser."""
    _require_investigation(principal)
    window = _lookback_or_422(lookback)
    repo = _repository()
    alert = repo.get_alert(alert_id)
    if alert is None:
        _audit(principal, "view_network", "failure", "alert", str(alert_id))
        raise HTTPException(status_code=404, detail="Alerte introuvable.")
    path = transactions_path()
    if not path.exists():
        raise HTTPException(status_code=503, detail="Jeu de virements introuvable pour l'analyse de graphe.")
    try:
        payload = build_network_intelligence(int(alert["tx_id"]), window, path)
    except KeyError as exc:
        _audit(principal, "view_network", "failure", "alert", str(alert_id))
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    payload["alert_id"] = int(alert_id)
    payload["lookback"] = window
    _audit(principal, "view_network", "success", "alert", str(alert_id))
    return payload


def _report_payload(alert_id: int) -> dict:
    repo = _repository()
    alert = repo.get_alert(alert_id)
    if alert is None:
        raise HTTPException(status_code=404, detail="Alerte introuvable.")
    public = _public_alert(alert)
    graph = None
    graph_error = None
    try:
        graph = _graph_for_alert(alert)
    except HTTPException as exc:
        graph_error = str(exc.detail)
    explanation = build_alert_explanation(public)
    return build_report(public, repo.list_decisions(alert_id), graph, graph_error, explanation)


@router.get("/alerts/{alert_id}/report")
def alert_report(alert_id: int, principal: CurrentUser) -> dict:
    _require_investigation(principal)
    payload = _report_payload(alert_id)
    _audit(principal, "view_report", "success", "alert", str(alert_id))
    return payload


@router.get("/alerts/{alert_id}/report.html")
def alert_report_html(alert_id: int, principal: CurrentUser) -> HTMLResponse:
    _require_investigation(principal)
    html = render_report_html(_report_payload(alert_id))
    _audit(principal, "view_report", "success", "alert", str(alert_id))
    return HTMLResponse(html)


@router.post("/alerts/{alert_id}/rescore")
def rescore_alert(alert_id: int, principal: CurrentUser) -> dict:
    _require_investigation(principal)
    repo = _repository()
    alert = repo.get_alert(alert_id)
    if alert is None:
        raise HTTPException(status_code=404, detail="Alerte introuvable.")
    path = ROOT / "data" / "processed" / "test.parquet"
    if not path.exists():
        raise HTTPException(status_code=503, detail="Jeu de test introuvable pour le re-score.")
    frame = pd.read_parquet(path)
    match = frame.loc[frame["tx_id"] == int(alert["tx_id"])]
    if match.empty:
        raise HTTPException(status_code=404, detail="Transaction introuvable dans le jeu de test.")
    store = ModelStore(directory_for_version(str(alert["model_version"])))
    store.load()
    if not store.ready:
        raise HTTPException(status_code=503, detail="Modèle introuvable.")
    _audit(principal, "rescore_alert", "success", "alert", str(alert_id))
    return store.score_frame(match)[0]


@router.post("/alerts/{alert_id}/decisions")
def add_decision(
    alert_id: int,
    payload: DecisionIn,
    principal: CurrentUser,
) -> dict:
    ensure_role(principal, "analyst", "supervisor")
    repo = _repository()
    alert = repo.get_alert(alert_id)
    if alert is None:
        raise HTTPException(status_code=404, detail="Alerte introuvable.")
    analyst = actor_name(principal, payload.analyst_id)
    repo.add_decision(
        alert_id,
        analyst,
        payload.decision,
        payload.comment or "",
        str(alert["model_version"]),
    )
    _audit(principal, "analyst_decision", "success", "alert", str(alert_id))
    updated = repo.get_alert(alert_id)
    return {
        "alert": _public_alert(updated or alert),
        "decisions": repo.list_decisions(alert_id),
    }


@router.get("/accounts")
def list_accounts(principal: CurrentUser) -> dict:
    _require_investigation(principal)
    repo = _repository()
    summary = repo.account_summary(model_version=_listed_version(repo))
    return {"items": [public_account_summary(item) for item in summary]}


@router.get("/accounts/{account_id}")
def get_account(account_id: str, principal: CurrentUser) -> dict:
    _require_investigation(principal)
    if len(account_id) > 64:
        raise HTTPException(status_code=422, detail="Identifiant de compte invalide.")
    repo = _repository()
    history = [public_list_alert(_public_alert(row)) for row in repo.get_account_history(account_id)]
    if not history:
        raise HTTPException(status_code=404, detail="Compte introuvable dans les alertes.")
    _audit(principal, "view_account", "success", "account", mask_account(account_id))
    return {"account_id": account_id, "account_masked": mask_account(account_id), "items": history}


@router.get("/drift")
def drift(principal: CurrentUser) -> dict:
    _require_investigation(principal)
    reports = _repository().latest_drift_reports(limit=30)
    return {"items": reports}


@router.get("/cases")
def list_cases(principal: CurrentUser) -> dict:
    ensure_role(principal, "analyst", "supervisor")
    repo = _repository()
    if can_view_all_cases(principal):
        items = repo.list_cases()
    else:
        items = repo.list_cases(analyst_id=principal.username)
    return {"items": items}


@router.post("/cases")
def create_case(payload: CaseIn, principal: CurrentUser) -> dict:
    ensure_role(principal, *CASE_WRITE_ROLES)
    repo = _repository()
    alert = repo.get_alert(payload.alert_id)
    if alert is None:
        raise HTTPException(status_code=404, detail="Alerte introuvable.")
    analyst = actor_name(principal, payload.analyst_id)
    priority = payload.priority or str(load_params()["investigation"]["default_priority"])
    masked = mask_account(str(alert["account_id"]))
    title = (payload.title or "").strip() or f"Alerte #{alert['alert_id']} · compte {masked}"
    created = repo.create_case(payload.alert_id, analyst, title, priority)
    _audit(principal, "open_case", "success", "case", str(created["case_id"]))
    return created


@router.get("/cases/{case_id}")
def get_case(case_id: int, principal: CurrentUser) -> dict:
    ensure_role(principal, "analyst", "supervisor")
    item = _repository().get_case(case_id)
    if item is None:
        _audit(principal, "view_case", "failure", "case", str(case_id))
        raise HTTPException(status_code=404, detail="Dossier introuvable.")
    if not _can_access_case(principal, item):
        _audit(principal, "view_case", "denied", "case", str(case_id))
        raise HTTPException(status_code=403, detail="Dossier non autorisé.")
    _audit(principal, "view_case", "success", "case", str(case_id))
    return item


@router.post("/cases/{case_id}/events")
def add_case_event(
    case_id: int,
    payload: CaseEventIn,
    principal: CurrentUser,
) -> dict:
    ensure_role(principal, *CASE_WRITE_ROLES)
    repo = _repository()
    current = repo.get_case(case_id)
    if current is None:
        raise HTTPException(status_code=404, detail="Dossier introuvable.")
    if not _can_access_case(principal, current) and not can_view_all_cases(principal):
        _audit(principal, "update_case", "denied", "case", str(case_id))
        raise HTTPException(status_code=403, detail="Dossier non autorisé.")
    analyst = actor_name(principal, payload.analyst_id)
    try:
        updated = repo.add_case_event(case_id, analyst, payload.action, payload.detail or "")
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    action = "case_status" if payload.action != "note" else "case_note"
    _audit(principal, action, "success", "case", str(case_id))
    return updated


@router.get("/model")
def model_console(principal: CurrentUser) -> dict:
    _require_investigation(principal)
    store = ModelStore()
    store.load()
    info = store.info if store.ready else {}
    return {
        "ready": store.ready,
        "model_version": info.get("model_version"),
        "model_type": info.get("model_type"),
        "threshold": store.threshold if store.ready else None,
        "git_commit": info.get("git_commit"),
        "data_hash": info.get("data_hash"),
        "metrics": _metrics(),
        "model_card": "MODEL_CARD.md",
        "ranking_method": ranking_mode(),
        "ranking_label": ranking_label(ranking_mode()),
    }
