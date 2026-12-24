"""Contrat des routes de la console analyste."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from aml.alerts.repository import AlertRepository
from aml.explain.neighborhood import clear_neighborhood_cache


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
    monkeypatch.setenv("AML_TRANSACTIONS_PATH", str(tmp_path / "missing.parquet"))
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
    payload = listing.json()
    assert payload["ranking_method"] == "official"
    assert payload["ranking_label"] == "Classement officiel"
    assert payload["items"][0]["ranking_score"] == payload["items"][0]["risk_score"]
    alert_id = payload["items"][0]["alert_id"]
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
    assert overview.json()["ranking_method"] == "official"


def test_console_experimental_ranking_orders_saturated_scores(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db_file = tmp_path / "rank.db"
    repo = AlertRepository(db_file)
    repo.insert_alerts(
        [
            {
                "tx_id": 201,
                "account_id": "ACC-1",
                "scoring_date": "2022-09-10",
                "risk_score": 1.0,
                "raw_score": 41.0,
                "reasons": [],
                "model_version": "1",
                "threshold": 0.99,
            },
            {
                "tx_id": 202,
                "account_id": "ACC-2",
                "scoring_date": "2022-09-10",
                "risk_score": 1.0,
                "raw_score": 88.0,
                "reasons": [],
                "model_version": "1",
                "threshold": 0.99,
            },
            {
                "tx_id": 203,
                "account_id": "ACC-3",
                "scoring_date": "2022-09-10",
                "risk_score": 1.0,
                "raw_score": 55.0,
                "reasons": [],
                "model_version": "1",
                "threshold": 0.99,
            },
        ]
    )
    monkeypatch.setenv("AML_DB_PATH", str(db_file))
    monkeypatch.setenv("AML_API_KEYS", "test-key")
    monkeypatch.setenv("AML_RANKING_MODE", "raw_score")
    from aml.serving import app as app_module

    client = TestClient(app_module.app)
    headers = {"X-API-Key": "test-key"}
    listing = client.get("/v1/console/alerts", headers=headers)
    assert listing.status_code == 200
    payload = listing.json()
    assert payload["ranking_method"] == "raw_score"
    assert payload["ranking_label"] == "Classement expérimental"
    assert [item["tx_id"] for item in payload["items"]] == [202, 203, 201]
    assert [item["ranking_score"] for item in payload["items"]] == [88.0, 55.0, 41.0]
    assert all(item["risk_score"] == 1.0 for item in payload["items"])
    overview = client.get("/v1/console/overview", headers=headers)
    assert overview.json()["ranking_label"] == "Classement expérimental"


def test_console_graph_requires_transactions(console_client: TestClient) -> None:
    headers = {"X-API-Key": "test-key"}
    alert_id = console_client.get("/v1/console/alerts", headers=headers).json()["items"][0]["alert_id"]
    response = console_client.get(f"/v1/console/alerts/{alert_id}/graph", headers=headers)
    assert response.status_code == 503


def test_console_graph_report_and_case(
    console_client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    frame = pd.DataFrame(
        {
            "tx_id": [11, 12, 13],
            "ts": pd.to_datetime(["2022-09-10 08:00:00", "2022-09-10 06:00:00", "2022-09-10 07:00:00"]),
            "src_account": ["ACC-1", "ACC-2", "ACC-3"],
            "dst_account": ["ACC-2", "ACC-3", "ACC-1"],
            "amount_paid": [100.0, 80.0, 60.0],
        }
    )
    path = tmp_path / "transactions.parquet"
    frame.to_parquet(path, index=False)
    monkeypatch.setenv("AML_TRANSACTIONS_PATH", str(path))
    clear_neighborhood_cache()
    headers = {"X-API-Key": "test-key"}
    alert_id = console_client.get("/v1/console/alerts", headers=headers).json()["items"][0]["alert_id"]
    graph = console_client.get(f"/v1/console/alerts/{alert_id}/graph", headers=headers)
    assert graph.status_code == 200
    assert graph.json()["src_account"] == "ACC-1"
    assert graph.json()["cycles"]
    report = console_client.get(f"/v1/console/alerts/{alert_id}/report", headers=headers)
    assert report.status_code == 200
    assert report.json()["alert"]["alert_id"] == alert_id
    html = console_client.get(f"/v1/console/alerts/{alert_id}/report.html", headers=headers)
    assert html.status_code == 200
    assert "Rapport d'investigation" in html.text
    created = console_client.post(
        "/v1/console/cases",
        headers=headers,
        json={"analyst_id": "analyste-1", "alert_id": alert_id},
    )
    assert created.status_code == 200
    case_id = created.json()["case_id"]
    started = console_client.post(
        f"/v1/console/cases/{case_id}/events",
        headers=headers,
        json={"analyst_id": "analyste-1", "action": "start", "detail": "ouvrir le voisinage"},
    )
    assert started.status_code == 200
    assert started.json()["status"] == "investigating"
    detail = console_client.get(f"/v1/console/alerts/{alert_id}", headers=headers)
    assert detail.json()["case"]["case_id"] == case_id
