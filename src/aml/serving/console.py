"""Routes de la console analyste. L'interface React ne lit jamais SQLite directement."""

from __future__ import annotations

import json
from typing import Literal

import pandas as pd
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from aml.alerts.repository import AlertRepository
from aml.paths import ROOT
from aml.serving.model_store import ModelStore
from aml.serving.security import require_api_key
from aml.serving.settings import db_path

router = APIRouter(prefix="/v1/console", dependencies=[Depends(require_api_key)])


class DecisionIn(BaseModel):
    analyst_id: str = Field(min_length=1)
    decision: Literal["accepted", "rejected", "needs_investigation"]
    comment: str | None = None


def _repository() -> AlertRepository:
    path = db_path()
    if not path.exists():
        raise HTTPException(
            status_code=503,
            detail="Base absente. Lancez python scripts/init_db.py puis le scoring quotidien.",
        )
    return AlertRepository(path)


def _public_alert(row: dict) -> dict:
    item = dict(row)
    raw = item.pop("reasons_json", "[]")
    try:
        item["reasons"] = json.loads(raw) if isinstance(raw, str) else raw
    except json.JSONDecodeError:
        item["reasons"] = []
    return item


def _metrics() -> dict:
    path = ROOT / "reports" / "metrics.json"
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


@router.get("/overview")
def overview() -> dict:
    repo = _repository()
    alerts = repo.list_alerts()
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
    }


@router.get("/alerts")
def list_alerts(
    day: str | None = None,
    status: str | None = None,
    min_score: float = Query(default=0.0, ge=0.0, le=1.0),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> dict:
    repo = _repository()
    rows = repo.list_alerts(scoring_date=day, status=status, min_score=min_score, limit=limit, offset=offset)
    return {
        "total": repo.count_alerts(scoring_date=day, status=status, min_score=min_score),
        "items": [_public_alert(row) for row in rows],
    }


@router.get("/alerts/{alert_id}")
def get_alert(alert_id: int) -> dict:
    repo = _repository()
    alert = repo.get_alert(alert_id)
    if alert is None:
        raise HTTPException(status_code=404, detail="Alerte introuvable.")
    payload = _public_alert(alert)
    payload["history"] = [_public_alert(row) for row in repo.get_account_history(str(alert["account_id"]))]
    payload["decisions"] = repo.list_decisions(alert_id)
    return payload


@router.post("/alerts/{alert_id}/rescore")
def rescore_alert(alert_id: int) -> dict:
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
    store = ModelStore()
    store.load()
    if not store.ready:
        raise HTTPException(status_code=503, detail="Modèle introuvable.")
    return store.score_frame(match)[0]


@router.post("/alerts/{alert_id}/decisions")
def add_decision(alert_id: int, payload: DecisionIn) -> dict:
    repo = _repository()
    alert = repo.get_alert(alert_id)
    if alert is None:
        raise HTTPException(status_code=404, detail="Alerte introuvable.")
    repo.add_decision(
        alert_id,
        payload.analyst_id.strip(),
        payload.decision,
        payload.comment or "",
        str(alert["model_version"]),
    )
    updated = repo.get_alert(alert_id)
    return {
        "alert": _public_alert(updated or alert),
        "decisions": repo.list_decisions(alert_id),
    }


@router.get("/accounts")
def list_accounts() -> dict:
    return {"items": _repository().account_summary()}


@router.get("/accounts/{account_id}")
def get_account(account_id: str) -> dict:
    repo = _repository()
    history = [_public_alert(row) for row in repo.get_account_history(account_id)]
    if not history:
        raise HTTPException(status_code=404, detail="Compte introuvable dans les alertes.")
    return {"account_id": account_id, "items": history}


@router.get("/drift")
def drift() -> dict:
    reports = _repository().latest_drift_reports(limit=30)
    return {"items": reports}


@router.get("/model")
def model_console() -> dict:
    store = ModelStore()
    store.load()
    info = store.info if store.ready else {}
    return {
        "ready": store.ready,
        "model_version": info.get("model_version"),
        "threshold": store.threshold if store.ready else None,
        "git_commit": info.get("git_commit"),
        "data_hash": info.get("data_hash"),
        "metrics": _metrics(),
        "model_card": "MODEL_CARD.md",
    }
