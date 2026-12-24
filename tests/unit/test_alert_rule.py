"""La règle d'alerte est la même pour l'API et le flux quotidien."""

import pandas as pd

from aml.alerts.service import is_alert, select_daily_alerts


def test_api_rule_and_daily_cap() -> None:
    assert is_alert(0.8, 0.8) is True
    assert is_alert(0.79, 0.8) is False
    scored = pd.DataFrame(
        {
            "tx_id": [1, 2, 3, 4],
            "risk_score": [0.9, 0.85, 0.2, 0.95],
        }
    )
    selected, summary = select_daily_alerts(scored, threshold=0.8, k=2)
    assert list(selected["tx_id"]) == [4, 1]
    assert summary["n_above_threshold"] == 3
    assert summary["n_alerts"] == 2
    assert summary["n_overflow"] == 1
