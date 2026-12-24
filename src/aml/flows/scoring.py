"""Logique de scoring quotidien, indépendante de l'orchestrateur."""

from __future__ import annotations

import json
import logging
from datetime import date
from pathlib import Path

import pandas as pd

from aml.alerts.ranking import ranking_score_of
from aml.alerts.repository import AlertRepository
from aml.alerts.service import select_daily_alerts
from aml.config import load_params, require_budget
from aml.features.names import all_feature_names
from aml.monitoring.drift import drift_share
from aml.monitoring.policy import decide_status
from aml.paths import ROOT
from aml.serving.model_store import ModelStore
from aml.serving.settings import db_path, model_dir, ranking_mode

LOGGER = logging.getLogger(__name__)


def load_day(day: date, test_path: Path | None = None) -> pd.DataFrame:
    """Lit les transactions du jour simulé dans le jeu de test."""
    path = test_path or (ROOT / "data" / "processed" / "test.parquet")
    frame = pd.read_parquet(path)
    ts = pd.to_datetime(frame["ts"])
    selected = frame.loc[ts.dt.date == day].copy()
    return selected


def check_input(frame: pd.DataFrame) -> pd.DataFrame:
    """Échoue si le jour est vide ou si une feature attendue manque."""
    if frame.empty:
        raise RuntimeError("Jour vide : aucune transaction à scorer.")
    missing = [name for name in all_feature_names() if name not in frame.columns]
    if missing:
        raise RuntimeError(f"Features manquantes : {missing[:5]}")
    if frame["tx_id"].duplicated().any():
        raise RuntimeError("tx_id dupliqué dans le jour.")
    return frame


def score_day(frame: pd.DataFrame, store: ModelStore | None = None) -> tuple[pd.DataFrame, list[dict]]:
    """Score le jour avec le modèle exporté, sans HTTP."""
    model_store = store or ModelStore(model_dir())
    if not model_store.ready:
        model_store.load()
    if not model_store.ready:
        raise RuntimeError("Modèle exporté introuvable.")
    results = model_store.score_frame(frame, explain=False)
    scored = frame[["tx_id", "ts", "src_account", "label"]].copy()
    scored["risk_score"] = [item["risk_score"] for item in results]
    scored["raw_score"] = [item["raw_score"] for item in results]
    scored["reasons"] = [[] for _ in results]
    scored["model_version"] = results[0]["model_version"] if results else "unknown"
    scored["threshold"] = model_store.threshold
    return scored, results


def write_alerts(day: date, scored: pd.DataFrame, repo: AlertRepository, k: int) -> dict:
    """Applique la règle D4 et écrit alertes et daily_runs."""
    threshold = float(scored["threshold"].iloc[0])
    method = ranking_mode()
    selected, summary = select_daily_alerts(scored, threshold, k, ranking_method=method)
    rows = []
    for record in selected.to_dict(orient="records"):
        raw_score = None if record.get("raw_score") is None else float(record["raw_score"])
        rows.append(
            {
                "tx_id": record["tx_id"],
                "account_id": record["src_account"],
                "scoring_date": day.isoformat(),
                "risk_score": record["risk_score"],
                "raw_score": raw_score,
                "ranking_score": ranking_score_of(float(record["risk_score"]), raw_score, method),
                "ranking_method": method,
                "reasons": record["reasons"],
                "model_version": record["model_version"],
                "threshold": record["threshold"],
            }
        )
    repo.insert_alerts(rows)
    payload = {
        "scoring_date": day.isoformat(),
        "model_version": str(scored["model_version"].iloc[0]),
        **summary,
    }
    repo.record_daily_run(payload)
    return payload


def complete_missing_raw_scores(day: date, repo: AlertRepository | None = None) -> int:
    """Complète le score brut des alertes déjà stockées, sans changer risk_score."""
    repository = repo or AlertRepository(db_path())
    missing = [
        row
        for row in repository.list_alerts(scoring_date=day.isoformat(), ranking_method="official")
        if row.get("raw_score") is None
    ]
    if not missing:
        return 0
    frame = check_input(load_day(day))
    store = ModelStore(model_dir())
    if not store.ready:
        store.load()
    if not store.ready:
        raise RuntimeError("Modèle exporté introuvable.")
    wanted = {int(row["tx_id"]) for row in missing}
    subset = frame.loc[frame["tx_id"].isin(wanted)].copy()
    scored = {int(item["tx_id"]): item for item in store.score_frame(subset, explain=False)}
    updated = 0
    for row in missing:
        item = scored.get(int(row["tx_id"]))
        if item is None:
            continue
        if repository.fill_missing_raw_score(
            int(row["tx_id"]),
            str(row["model_version"]),
            float(item["raw_score"]),
        ):
            updated += 1
    return updated


def drift_check(day: date, current: pd.DataFrame, repo: AlertRepository) -> dict:
    """Compare le jour à un échantillon de référence et écrit le rapport."""
    params = load_params()
    train_path = ROOT / "data" / "processed" / "train.parquet"
    reference = pd.read_parquet(train_path)
    sample_n = min(int(params["monitoring"]["reference_sample"]), len(reference))
    reference = reference.sample(n=sample_n, random_state=int(params["model"]["seed"]))
    columns = [name for name in all_feature_names() if name in current.columns]
    share, details = drift_share(reference, current, columns)
    history = repo.latest_drift_reports(limit=int(params["monitoring"]["consecutive_days"]))
    consecutive = 1 if share >= float(params["monitoring"]["drift_share_threshold"]) else 0
    if consecutive:
        for item in history:
            if float(item["drift_share"]) >= float(params["monitoring"]["drift_share_threshold"]):
                consecutive += 1
            else:
                break
    status = decide_status(
        share,
        float(params["monitoring"]["drift_share_threshold"]),
        consecutive,
        int(params["monitoring"]["consecutive_days"]),
        recall_drop_rel=None,
        recall_drop_limit=float(params["monitoring"]["recall_drop_rel"]),
    )
    report_dir = ROOT / "reports" / "drift"
    report_dir.mkdir(parents=True, exist_ok=True)
    report_path = report_dir / f"{day.isoformat()}.json"
    payload = {
        "report_date": day.isoformat(),
        "drift_share": share,
        "status": status,
        "details": details,
        "html_path": str(report_path),
    }
    report_path.write_text(json.dumps(payload, indent=2, default=str), encoding="utf-8")
    repo.insert_drift_report(
        {
            "report_date": day.isoformat(),
            "drift_share": share,
            "recall_at_k": None,
            "status": status,
            "html_path": str(report_path),
        }
    )
    return payload


def run_daily_scoring(day: date, repo: AlertRepository | None = None) -> dict:
    """Enchaîne chargement, scoring, écriture et dérive pour un jour."""
    repository = repo or AlertRepository(db_path())
    frame = check_input(load_day(day))
    scored, _ = score_day(frame)
    threshold = float(scored["threshold"].iloc[0])
    selected, _ = select_daily_alerts(scored, threshold, require_budget(), ranking_method=ranking_mode())
    if not selected.empty:
        store = ModelStore(model_dir())
        store.load()
        alert_rows = frame.loc[frame["tx_id"].isin(selected["tx_id"])].copy()
        explained = store.score_frame(alert_rows, detailed_reasons=True)
        reasons = {item["tx_id"]: item["reasons"] for item in explained}
        scored["reasons"] = scored["tx_id"].map(lambda tx_id: reasons.get(int(tx_id), []))
    summary = write_alerts(day, scored, repository, require_budget())
    drift = drift_check(day, frame, repository)
    recommendation = None
    if drift["status"] == "retrain_recommended":
        recommendation = "retrain_recommended"
        LOGGER.warning("Réentraînement recommandé pour %s, sans lancement automatique.", day)
    return {"day": day.isoformat(), "alerts": summary, "drift": drift, "recommendation": recommendation}
