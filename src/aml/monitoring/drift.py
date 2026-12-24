"""Mesure de dérive avec l'API Evidently installée, et repli local."""

from __future__ import annotations

import pandas as pd


def _evidently_share(reference: pd.DataFrame, current: pd.DataFrame, columns: list[str]) -> float | None:
    """Lit la part de colonnes dérivées selon la version installée d'Evidently."""
    try:
        from evidently import Report
        from evidently.presets import DataDriftPreset

        report = Report([DataDriftPreset()])
        snapshot = report.run(current[columns], reference[columns])
        payload = snapshot.dict() if hasattr(snapshot, "dict") else {}
        for metric in payload.get("metrics", []) if isinstance(payload, dict) else []:
            value = metric.get("value", {}) if isinstance(metric, dict) else {}
            if isinstance(value, dict) and "share" in value:
                return float(value["share"])
    except Exception:
        pass
    try:
        from evidently.metric_preset import DataDriftPreset
        from evidently.report import Report

        report = Report(metrics=[DataDriftPreset()])
        report.run(reference_data=reference[columns], current_data=current[columns])
        payload = report.as_dict()
        metrics = payload.get("metrics", [])
        if metrics:
            result = metrics[0].get("result", {})
            if "share_of_drifted_columns" in result:
                return float(result["share_of_drifted_columns"])
    except Exception:
        return None
    return None


def drift_share(reference: pd.DataFrame, current: pd.DataFrame, columns: list[str]) -> tuple[float, dict]:
    """Part de colonnes dérivées. Evidently est utilisé s'il répond, sinon un écart de moyennes."""
    details = {}
    drifted = 0
    usable = [c for c in columns if c in reference.columns and c in current.columns]
    for col in usable:
        ref = pd.to_numeric(reference[col], errors="coerce")
        cur = pd.to_numeric(current[col], errors="coerce")
        if int(ref.notna().sum()) == 0 or int(cur.notna().sum()) == 0:
            ref_freq = reference[col].astype("string").value_counts(normalize=True)
            cur_freq = current[col].astype("string").value_counts(normalize=True)
            keys = set(ref_freq.index.astype(str)) | set(cur_freq.index.astype(str))
            rel = 0.5 * sum(
                abs(float(ref_freq.get(key, 0.0)) - float(cur_freq.get(key, 0.0))) for key in keys
            )
            details[col] = {"kind": "categorical", "rel_shift": rel}
        else:
            ref_mean = float(ref.mean())
            cur_mean = float(cur.mean())
            denom = abs(ref_mean) if abs(ref_mean) > 1e-9 else 1.0
            rel = abs(cur_mean - ref_mean) / denom
            details[col] = {"kind": "numeric", "ref_mean": ref_mean, "cur_mean": cur_mean, "rel_shift": rel}
        if rel >= 0.3:
            drifted += 1
    share = drifted / max(len(usable), 1)
    evidently_share = _evidently_share(reference, current, usable) if usable else None
    if evidently_share is not None:
        share = evidently_share
    return share, details
