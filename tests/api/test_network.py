"""Permissions, audit et contrat de l'analyse réseau d'alerte."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from aml.alerts.db import init_db
from aml.alerts.repository import AlertRepository
from aml.explain.network_intelligence import clear_network_cache
from aml.serving.identity_store import IdentityStore


@pytest.fixture
def network_client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    db_file = tmp_path / "network.db"
    init_db(db_file)
    repo = AlertRepository(db_file)
    repo.insert_alerts(
        [
            {
                "tx_id": 11,
                "account_id": "ACC-998877",
                "scoring_date": "2022-09-10",
                "risk_score": 0.91,
                "raw_score": 12.5,
                "reasons": [{"feature": "payment_format", "text": "Format de paiement à vérifier"}],
                "model_version": "1",
                "threshold": 0.8,
            }
        ]
    )
    frame = pd.DataFrame(
        {
            "tx_id": [12, 13, 11, 14],
            "ts": pd.to_datetime(
                ["2022-09-10 06:00:00", "2022-09-10 07:00:00", "2022-09-10 08:00:00", "2022-09-10 09:00:00"]
            ),
            "src_account": ["ACC-2", "ACC-3", "ACC-1", "ACC-9"],
            "dst_account": ["ACC-3", "ACC-1", "ACC-2", "ACC-1"],
            "amount_paid": [80.0, 60.0, 100.0, 10.0],
            "label": [1, 1, 1, 0],
        }
    )
    path = tmp_path / "transactions.parquet"
    frame.to_parquet(path, index=False)
    store = IdentityStore(db_file)
    store.create_user("analyste-a", "password-a", "analyst")
    store.create_user("superviseur", "password-s", "supervisor")
    store.create_user("administe", "password-d", "admin")
    monkeypatch.setenv("AML_DB_PATH", str(db_file))
    monkeypatch.setenv("AML_API_KEYS", "test-key")
    monkeypatch.setenv("AML_MODEL_DIR", str(tmp_path / "absent"))
    monkeypatch.setenv("AML_TRANSACTIONS_PATH", str(path))
    monkeypatch.setenv("AML_DEMO_USERS", "0")
    from aml.serving import app as app_module

    app_module.STORE.directory = tmp_path / "absent"
    app_module.STORE.load()
    clear_network_cache()
    return TestClient(app_module.app)


def _login(client: TestClient, username: str, password: str) -> None:
    response = client.post("/v1/auth/login", json={"username": username, "password": password})
    assert response.status_code == 200


def _alert_id(client: TestClient) -> int:
    listing = client.get("/v1/console/alerts", headers={"X-API-Key": "test-key"})
    return int(listing.json()["items"][0]["alert_id"])


def test_network_requires_authentication(network_client: TestClient) -> None:
    alert_id = _alert_id(network_client)
    assert network_client.get(f"/v1/console/alerts/{alert_id}/network").status_code == 401
    assert network_client.get(f"/v1/console/alerts/{alert_id}/graph").status_code == 401


def test_admin_cannot_read_network_or_graph(network_client: TestClient) -> None:
    alert_id = _alert_id(network_client)
    _login(network_client, "administe", "password-d")
    assert network_client.get(f"/v1/console/alerts/{alert_id}/network").status_code == 403
    assert network_client.get(f"/v1/console/alerts/{alert_id}/graph").status_code == 403


def test_analyst_and_supervisor_read_network(network_client: TestClient) -> None:
    alert_id = _alert_id(network_client)
    _login(network_client, "analyste-a", "password-a")
    analyst = network_client.get(f"/v1/console/alerts/{alert_id}/network?lookback=72h")
    assert analyst.status_code == 200
    payload = analyst.json()
    assert payload["alert_id"] == alert_id
    assert payload["graph"]["src_account"] == "ACC-1"
    assert payload["cycles"]
    assert payload["cycles"][0]["transactions"]
    assert payload["network_score_experimental"]["modifies_official_ranking"] is False
    assert "label" not in payload
    assert "label" not in payload["graph"]
    assert all("label" not in edge for edge in payload["graph"]["edges"])
    future = [
        item
        for item in payload["graph"]["edges"]
        if item["dst_account"] == "ACC-1" and item["src_account"] == "ACC-9"
    ]
    assert future == []
    network_client.post("/v1/auth/logout")

    _login(network_client, "superviseur", "password-s")
    supervisor = network_client.get(f"/v1/console/alerts/{alert_id}/network?lookback=6h")
    assert supervisor.status_code == 200
    assert supervisor.json()["lookback"] == "6h"


def test_invalid_lookback_is_rejected(network_client: TestClient) -> None:
    alert_id = _alert_id(network_client)
    _login(network_client, "analyste-a", "password-a")
    response = network_client.get(f"/v1/console/alerts/{alert_id}/network?lookback=96h")
    assert response.status_code == 422


def test_graph_contract_is_preserved(network_client: TestClient) -> None:
    alert_id = _alert_id(network_client)
    _login(network_client, "analyste-a", "password-a")
    graph = network_client.get(f"/v1/console/alerts/{alert_id}/graph")
    assert graph.status_code == 200
    payload = graph.json()
    assert payload["src_account"] == "ACC-1"
    assert payload["cycles"]
    assert payload["lookback"] == "72h"


def test_network_and_graph_consultations_are_audited(network_client: TestClient) -> None:
    alert_id = _alert_id(network_client)
    _login(network_client, "analyste-a", "password-a")
    assert network_client.get(f"/v1/console/alerts/{alert_id}/graph").status_code == 200
    assert network_client.get(f"/v1/console/alerts/{alert_id}/network").status_code == 200
    network_client.post("/v1/auth/logout")

    from aml.serving.settings import db_path as current_db

    conn = sqlite3.connect(str(current_db()))
    rows = conn.execute("SELECT action, result FROM audit_log").fetchall()
    actions = {(row[0], row[1]) for row in rows}
    conn.close()
    assert ("view_graph", "success") in actions
    assert ("view_network", "success") in actions


def test_missing_alert_does_not_load_network(network_client: TestClient) -> None:
    _login(network_client, "analyste-a", "password-a")
    assert network_client.get("/v1/console/alerts/99999/network").status_code == 404
