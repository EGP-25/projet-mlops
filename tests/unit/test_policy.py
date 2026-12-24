"""Tests de la politique de dérive."""

from aml.monitoring.policy import decide_status


def test_policy_states() -> None:
    assert decide_status(0.1, 0.3, 0, 3) == "ok"
    assert decide_status(0.4, 0.3, 1, 3) == "warning"
    assert decide_status(0.4, 0.3, 3, 3) == "retrain_recommended"
    assert decide_status(0.1, 0.3, 0, 3, recall_drop_rel=0.25, recall_drop_limit=0.2) == "retrain_recommended"
