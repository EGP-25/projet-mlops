"""Contrat des routes de la console analyste."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from aml.alerts.repository import AlertRepository


@pytest.fixture
def console_client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    db_file = tmp_path / "aml.db"
    repo = AlertRepository(db_file)
    repo.insert_alerts(
        [
            {
                "tx_id": 11,
                "account_id": "ACC-1",
                "scoring_date": "2022-09-10",
                "risk_score": 0.91,
                "reasons": [{"feature": "payment_format", "text": "Format de paiement à vérifier"}],
                "model_version": "1",
                "threshold": 0.8,
            }
        ]
    )
    repo.insert_drift_report(
        {
            "report_date": "2022-09-10",
            "drift_share": 0.4,
            "recall_at_k": None,
            "status": "warning",
            "html_path": "reports/drift/2022-09-10.json",
        }
    )
    monkeypatch.setenv("AML_DB_PATH", str(db_file))
    monkeypatch.setenv("AML_API_KEYS", "test-key")
    monkeypatch.setenv("AML_MODEL_DIR", str(tmp_path / "absent"))
    from aml.serving import app as app_module

    app_module.STORE.directory = tmp_path / "absent"
    app_module.STORE.load()
    return TestClient(app_module.app)


def test_console_requires_key(console_client: TestClient) -> None:
    assert console_client.get("/v1/console/alerts").status_code == 401


def test_console_alert_and_decision(console_client: TestClient) -> None:
    headers = {"X-API-Key": "test-key"}
    listing = console_client.get("/v1/console/alerts", headers=headers)
    assert listing.status_code == 200
    alert_id = listing.json()["items"][0]["alert_id"]
    detail = console_client.get(f"/v1/console/alerts/{alert_id}", headers=headers)
    assert detail.status_code == 200
    assert detail.json()["reasons"][0]["text"]
    saved = console_client.post(
        f"/v1/console/alerts/{alert_id}/decisions",
        headers=headers,
        json={"analyst_id": "analyste-1", "decision": "needs_investigation", "comment": "à revoir"},
    )
    assert saved.status_code == 200
    assert saved.json()["alert"]["status"] == "in_investigation"
    assert len(saved.json()["decisions"]) == 1
    overview = console_client.get("/v1/console/overview", headers=headers)
    assert overview.json()["counts"]["in_investigation"] == 1
