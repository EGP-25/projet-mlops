"""Contrat de la route d'explication et repli des anciennes alertes."""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from aml.alerts.db import init_db
from aml.alerts.repository import AlertRepository
from aml.explain.alert_explanation import clear_explanation_cache
from aml.serving.identity_store import IdentityStore

CHAMPION = Path("artifacts/champion")
TEST_PARQUET = Path("data/processed/test.parquet")
TRANSACTIONS = Path("data/interim/transactions.parquet")


@pytest.fixture
def explanation_client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    db_file = tmp_path / "explain.db"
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
    store = IdentityStore(db_file)
    store.create_user("analyste-a", "password-a", "analyst")
    store.create_user("superviseur", "password-s", "supervisor")
    store.create_user("administe", "password-d", "admin")
    monkeypatch.setenv("AML_DB_PATH", str(db_file))
    monkeypatch.setenv("AML_API_KEYS", "test-key")
    monkeypatch.setenv("AML_MODEL_DIR", str(tmp_path / "absent"))
    monkeypatch.setenv("AML_TRANSACTIONS_PATH", str(tmp_path / "missing.parquet"))
    monkeypatch.setenv("AML_TEST_PATH", str(tmp_path / "missing-test.parquet"))
    monkeypatch.setenv("AML_DEMO_USERS", "0")
    from aml.serving import app as app_module

    app_module.STORE.directory = tmp_path / "absent"
    app_module.STORE.load()
    clear_explanation_cache()
    return TestClient(app_module.app)


def _login(client: TestClient, username: str, password: str) -> None:
    response = client.post("/v1/auth/login", json={"username": username, "password": password})
    assert response.status_code == 200


def test_explanation_requires_authentication(explanation_client: TestClient) -> None:
    listing = explanation_client.get("/v1/console/alerts", headers={"X-API-Key": "test-key"})
    alert_id = listing.json()["items"][0]["alert_id"]
    assert explanation_client.get(f"/v1/console/alerts/{alert_id}/explanation").status_code == 401


def test_admin_cannot_read_explanation_or_alert(explanation_client: TestClient) -> None:
    listing = explanation_client.get("/v1/console/alerts", headers={"X-API-Key": "test-key"})
    alert_id = listing.json()["items"][0]["alert_id"]
    _login(explanation_client, "administe", "password-d")
    assert explanation_client.get("/v1/console/alerts").status_code == 403
    assert explanation_client.get(f"/v1/console/alerts/{alert_id}").status_code == 403
    assert explanation_client.get(f"/v1/console/alerts/{alert_id}/explanation").status_code == 403


def test_old_alert_falls_back_to_stored_reasons(explanation_client: TestClient) -> None:
    _login(explanation_client, "analyste-a", "password-a")
    alert_id = explanation_client.get("/v1/console/alerts").json()["items"][0]["alert_id"]
    response = explanation_client.get(f"/v1/console/alerts/{alert_id}/explanation")
    assert response.status_code == 200
    payload = response.json()
    assert payload["scores"]["risk_score"] == 0.91
    assert payload["scores"]["raw_score"] == 12.5
    assert payload["model"]["available"] is False
    assert "secours" in payload["model"]["fallback_message"]
    assert payload["fallback_reasons"][0]["text"] == "Format de paiement à vérifier"
    assert payload["history"]["available"] is False
    assert payload["history"]["strictly_before"] is True
    detail = explanation_client.get(f"/v1/console/alerts/{alert_id}")
    assert detail.json()["reasons"][0]["text"] == "Format de paiement à vérifier"
    assert explanation_client.get("/v1/console/overview").json()["ranking_method"] == "official"


def test_supervisor_can_read_explanation(explanation_client: TestClient) -> None:
    _login(explanation_client, "superviseur", "password-s")
    alert_id = explanation_client.get("/v1/console/alerts").json()["items"][0]["alert_id"]
    response = explanation_client.get(f"/v1/console/alerts/{alert_id}/explanation")
    assert response.status_code == 200
    assert response.json()["alert_id"] == alert_id


def test_unknown_alert_is_404_after_authorization(explanation_client: TestClient) -> None:
    _login(explanation_client, "analyste-a", "password-a")
    assert explanation_client.get("/v1/console/alerts/999/explanation").status_code == 404


@pytest.mark.skipif(
    not (CHAMPION / "model.joblib").exists() or not TEST_PARQUET.exists() or not TRANSACTIONS.exists(),
    reason="champion ou jeux locaux absents",
)
def test_live_explanation_reconstructs_raw_score_and_uses_cache(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    frame = pd.read_parquet(TEST_PARQUET, columns=["tx_id", "src_account"])
    tx_id = int(frame.iloc[0]["tx_id"])
    account = str(frame.iloc[0]["src_account"])
    db_file = tmp_path / "live.db"
    init_db(db_file)
    repo = AlertRepository(db_file)
    repo.insert_alerts(
        [
            {
                "tx_id": tx_id,
                "account_id": account,
                "scoring_date": "2022-09-10",
                "risk_score": 1.0,
                "raw_score": 0.0,
                "reasons": [
                    {
                        "feature": "payment_format",
                        "value": "ACH",
                        "shap": 1.0,
                        "text": "Format de paiement à vérifier",
                    }
                ],
                "model_version": "1",
                "threshold": 0.99,
            }
        ]
    )
    monkeypatch.setenv("AML_DB_PATH", str(db_file))
    monkeypatch.setenv("AML_API_KEYS", "test-key")
    monkeypatch.setenv("AML_MODEL_DIR", str(CHAMPION.resolve()))
    monkeypatch.delenv("AML_TRANSACTIONS_PATH", raising=False)
    monkeypatch.delenv("AML_TEST_PATH", raising=False)
    from aml.serving import app as app_module

    app_module.STORE.directory = CHAMPION
    app_module.STORE.load()
    clear_explanation_cache()
    client = TestClient(app_module.app)
    headers = {"X-API-Key": "test-key"}
    alert_id = client.get("/v1/console/alerts", headers=headers).json()["items"][0]["alert_id"]
    first = client.get(f"/v1/console/alerts/{alert_id}/explanation", headers=headers)
    assert first.status_code == 200
    payload = first.json()
    assert payload["cached"] is False
    assert payload["model"]["available"] is True
    assert payload["model"]["method"] == "shap"
    assert len(payload["model"]["contributions"]) == 50
    schema = json.loads((CHAMPION / "feature_schema.json").read_text(encoding="utf-8"))
    assert payload["model"]["feature_order"] == schema["features"]
    reconstructed = payload["model"]["reconstructed_raw_score"]
    raw = payload["model"]["model_raw_score"]
    assert reconstructed == pytest.approx(raw, abs=1e-3)
    assert payload["model"]["n_positive"] + payload["model"]["n_negative"] <= 50
    assert payload["history"]["strictly_before"] is True
    if payload["history"]["available"]:
        assert payload["history"]["cutoff"] == payload["facts"]["timestamp"]
    second = client.get(f"/v1/console/alerts/{alert_id}/explanation", headers=headers)
    assert second.status_code == 200
    assert second.json()["cached"] is True
    assert second.json()["model"]["shap_ms"] == payload["model"]["shap_ms"]
    listing = client.get("/v1/console/alerts", headers=headers).json()
    assert listing["ranking_method"] == "official"
    detail = client.get(f"/v1/console/alerts/{alert_id}", headers=headers).json()
    assert detail["reasons"][0]["feature"] == "payment_format"
