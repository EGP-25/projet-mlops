"""Tests du dépôt d'alertes."""

from aml.alerts.repository import AlertRepository


def _alert(tx_id: int = 1) -> dict:
    return {
        "tx_id": tx_id,
        "account_id": "A0",
        "scoring_date": "2022-09-08",
        "risk_score": 0.91,
        "reasons": [{"feature": "hour", "text": "Horaire"}],
        "model_version": "1",
        "threshold": 0.5,
    }


def test_insert_is_idempotent_and_decisions_append() -> None:
    repo = AlertRepository(":memory:")
    assert repo.insert_alerts([_alert()]) == 1
    assert repo.insert_alerts([_alert()]) == 0
    alert = repo.list_alerts()[0]
    repo.add_decision(alert["alert_id"], "ana1", "needs_investigation", "à revoir", "1")
    repo.add_decision(alert["alert_id"], "ana1", "accepted", "confirmé après revue", "1")
    decisions = repo.list_decisions(alert["alert_id"])
    assert len(decisions) == 2
    current = repo.get_alert(alert["alert_id"])
    assert current["last_decision"] == "accepted"
    assert current["status"] == "closed"


def test_case_keeps_events_and_one_alert() -> None:
    repo = AlertRepository(":memory:")
    repo.insert_alerts([_alert()])
    alert_id = repo.list_alerts()[0]["alert_id"]
    created = repo.create_case(alert_id, "ana1", "Alerte de test", "medium")
    again = repo.create_case(alert_id, "ana1", "Autre titre", "high")
    assert again["case_id"] == created["case_id"]
    updated = repo.add_case_event(created["case_id"], "ana1", "start", "revue du voisinage")
    assert updated["status"] == "investigating"
    assert [event["action"] for event in updated["events"]] == ["open", "start"]
    closed = repo.add_case_event(created["case_id"], "ana1", "close", "terminé")
    assert closed["status"] == "closed"
