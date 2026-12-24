"""Simule un mois dégradé et vérifie que la politique recommande un réentraînement."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from aml.alerts.repository import AlertRepository  # noqa: E402
from aml.config import load_params  # noqa: E402
from aml.features.names import all_feature_names  # noqa: E402
from aml.monitoring.drift import drift_share  # noqa: E402
from aml.monitoring.policy import decide_status  # noqa: E402


def degrade(frame: pd.DataFrame) -> pd.DataFrame:
    """Mauvais mois reproductible : montants, activité des comptes et formats décalés."""
    out = frame.copy()
    if "log_amount_paid" in out.columns:
        out["log_amount_paid"] = out["log_amount_paid"] + 1.1
    if "amount_ratio" in out.columns:
        out["amount_ratio"] = out["amount_ratio"] * 3
    if "payment_format" in out.columns:
        out["payment_format"] = "Wire"
    if "currency_paid" in out.columns:
        out["currency_paid"] = "US Dollar"
    for col in out.columns:
        if col in {"log_amount_paid", "amount_ratio", "payment_format", "currency_paid", "label", "tx_id"}:
            continue
        if pd.api.types.is_numeric_dtype(out[col]):
            out[col] = pd.to_numeric(out[col], errors="coerce") * 3
    return out


def main() -> None:
    params = load_params()
    source = ROOT / "data" / "processed" / "train.parquet"
    if not source.exists():
        source = ROOT / "artifacts" / "champion" / "demo_features.parquet"
    if not source.exists():
        raise SystemExit("Aucune donnée de référence pour simuler la dérive.")
    reference = pd.read_parquet(source)
    sample_n = min(int(params["monitoring"]["reference_sample"]), len(reference))
    reference = reference.sample(n=sample_n, random_state=int(params["model"]["seed"]))
    current = degrade(reference)
    columns = [name for name in all_feature_names() if name in reference.columns]
    share, details = drift_share(reference, current, columns)
    status = decide_status(
        share,
        float(params["monitoring"]["drift_share_threshold"]),
        consecutive_high_days=int(params["monitoring"]["consecutive_days"]),
        consecutive_required=int(params["monitoring"]["consecutive_days"]),
        recall_drop_rel=None,
        recall_drop_limit=float(params["monitoring"]["recall_drop_rel"]),
    )
    report = {"drift_share": share, "status": status, "details": details}
    out = ROOT / "reports" / "drift" / "simulated.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2, default=str), encoding="utf-8")
    db = ROOT / "data" / "app" / "aml.db"
    repo = AlertRepository(db)
    repo.insert_drift_report(
        {
            "report_date": "simulated",
            "drift_share": share,
            "recall_at_k": None,
            "status": status,
            "html_path": str(out),
        }
    )
    print(json.dumps({"drift_share": share, "status": status}, indent=2))
    if status != "retrain_recommended":
        raise SystemExit("La dérive simulée n'a pas déclenché retrain_recommended.")


if __name__ == "__main__":
    main()
