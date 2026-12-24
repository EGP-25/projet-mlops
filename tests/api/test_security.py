"""Authentification, rôles, audit et non-régression de sécurité."""

from __future__ import annotations

import hashlib
import json
import sqlite3
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from aml.alerts.db import init_db
from aml.alerts.repository import AlertRepository
from aml.serving.identity_store import IdentityStore

ROOT = Path(__file__).resolve().parents[2]
CHAMPION = ROOT / "artifacts" / "champion"
METRICS = ROOT / "reports" / "metrics.json"


def _sha256(path: Path) -> str:
    payload = path.read_bytes()
    if path == METRICS:
        payload = payload.replace(b"\r\n", b"\n")
    digest = hashlib.sha256()
    digest.update(payload)
    return digest.hexdigest()


@pytest.fixture
def secure_client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    db_file = tmp_path / "secure.db"
    init_db(db_file)
    repo = AlertRepository(db_file)
    repo.insert_alerts(
        [
            {
                "tx_id": 11,
                "account_id": "ACC-998877",
                "scoring_date": "2022-09-10",
                "risk_score": 0.91,
                "reasons": [{"feature": "payment_format", "text": "Format de paiement à vérifier"}],
                "model_version": "1",
                "threshold": 0.8,
            }
        ]
    )
    store = IdentityStore(db_file)
    store.create_user("analyste-a", "password-a", "analyst")
    store.create_user("analyste-b", "password-b", "analyst")
    store.create_user("superviseur", "password-s", "supervisor")
    store.create_user("administe", "password-d", "admin")
    monkeypatch.setenv("AML_DB_PATH", str(db_file))
    monkeypatch.setenv("AML_API_KEYS", "test-key")
    monkeypatch.setenv("AML_MODEL_DIR", str(tmp_path / "absent"))
    monkeypatch.setenv("AML_DEMO_USERS", "0")
    from aml.serving import app as app_module

    app_module.STORE.directory = tmp_path / "absent"
    app_module.STORE.load()
    return TestClient(app_module.app)


def _login(client: TestClient, username: str, password: str) -> TestClient:
    response = client.post("/v1/auth/login", json={"username": username, "password": password})
    assert response.status_code == 200
    return client


def test_login_logout_and_session(secure_client: TestClient) -> None:
    denied = secure_client.post("/v1/auth/login", json={"username": "analyste-a", "password": "wrong-pass"})
    assert denied.status_code == 401
    ok = secure_client.post("/v1/auth/login", json={"username": "analyste-a", "password": "password-a"})
    assert ok.status_code == 200
    assert ok.json()["role"] == "analyst"
    assert "aml_session" in ok.cookies
    me = secure_client.get("/v1/auth/me")
    assert me.status_code == 200
    assert me.json()["username"] == "analyste-a"
    logged_out = secure_client.post("/v1/auth/logout")
    assert logged_out.status_code == 200
    assert secure_client.get("/v1/console/alerts").status_code == 401


def test_console_requires_authentication(secure_client: TestClient) -> None:
    assert secure_client.get("/v1/console/alerts").status_code == 401
    assert secure_client.get("/v1/console/alerts", headers={"X-API-Key": "wrong"}).status_code == 401


def test_role_authorization_and_forbidden_resource(secure_client: TestClient) -> None:
    _login(secure_client, "analyste-a", "password-a")
    assert secure_client.get("/v1/console/alerts").status_code == 200
    assert secure_client.get("/v1/admin/users").status_code == 403
    assert secure_client.get("/v1/admin/audit").status_code == 403
    secure_client.post("/v1/auth/logout")

    _login(secure_client, "administe", "password-d")
    assert secure_client.get("/v1/admin/users").status_code == 200
    assert secure_client.get("/v1/console/alerts").status_code == 403
    created = secure_client.post(
        "/v1/admin/users",
        json={"username": "analyste-c", "password": "password-c", "role": "analyst"},
    )
    assert created.status_code == 200
    assert "password" not in json.dumps(created.json())
    secure_client.post("/v1/auth/logout")

    _login(secure_client, "superviseur", "password-s")
    assert secure_client.get("/v1/console/cases").status_code == 200
    assert secure_client.get("/v1/admin/settings").status_code == 403


def test_list_masks_account_and_detail_keeps_identifier(secure_client: TestClient) -> None:
    _login(secure_client, "analyste-a", "password-a")
    listing = secure_client.get("/v1/console/alerts")
    item = listing.json()["items"][0]
    assert item["account_masked"] == "•••• 8877"
    assert item["account_id"] == "ACC-998877"
    detail = secure_client.get(f"/v1/console/alerts/{item['alert_id']}")
    assert detail.status_code == 200
    assert detail.json()["account_id"] == "ACC-998877"


def test_case_protection_between_analysts(secure_client: TestClient) -> None:
    _login(secure_client, "analyste-a", "password-a")
    alert_id = secure_client.get("/v1/console/alerts").json()["items"][0]["alert_id"]
    created = secure_client.post("/v1/console/cases", json={"alert_id": alert_id})
    assert created.status_code == 200
    case_id = created.json()["case_id"]
    assert "ACC-998877" not in created.json()["title"]
    secure_client.post("/v1/auth/logout")

    _login(secure_client, "analyste-b", "password-b")
    listing = secure_client.get("/v1/console/cases")
    assert listing.status_code == 200
    assert listing.json()["items"] == []
    forbidden = secure_client.get(f"/v1/console/cases/{case_id}")
    assert forbidden.status_code == 403
    secure_client.post("/v1/auth/logout")

    _login(secure_client, "superviseur", "password-s")
    visible = secure_client.get(f"/v1/console/cases/{case_id}")
    assert visible.status_code == 200
    assert visible.json()["case_id"] == case_id


def test_audit_trail_without_secrets(secure_client: TestClient) -> None:
    _login(secure_client, "analyste-a", "password-a")
    alert_id = secure_client.get("/v1/console/alerts").json()["items"][0]["alert_id"]
    secure_client.get(f"/v1/console/alerts/{alert_id}")
    secure_client.post(
        f"/v1/console/alerts/{alert_id}/decisions",
        json={"decision": "needs_investigation", "comment": "revue"},
    )
    created = secure_client.post("/v1/console/cases", json={"alert_id": alert_id})
    case_id = created.json()["case_id"]
    secure_client.post(f"/v1/console/cases/{case_id}/events", json={"action": "note", "detail": "observation"})
    secure_client.post("/v1/auth/logout")

    from aml.serving.settings import db_path as current_db

    conn = sqlite3.connect(str(current_db()))
    rows = conn.execute("SELECT actor, action, result, resource_id FROM audit_log").fetchall()
    blob = " ".join(" ".join(str(value) for value in row) for row in rows)
    actions = {row[1] for row in rows}
    assert "login" in actions
    assert "logout" in actions
    assert "view_alert" in actions
    assert "analyst_decision" in actions
    assert "open_case" in actions
    assert "case_note" in actions
    assert "password-a" not in blob
    assert "ACC-998877" not in blob
    with pytest.raises(sqlite3.DatabaseError):
        conn.execute("UPDATE audit_log SET result = 'failure'")
        conn.commit()
    conn.close()

    secure_client.post("/v1/auth/login", json={"username": "administe", "password": "password-d"})
    audit = secure_client.get("/v1/admin/audit")
    assert audit.status_code == 200
    payload = json.dumps(audit.json())
    assert "password-a" not in payload
    assert "aml_session" not in payload


def test_api_input_validation(secure_client: TestClient) -> None:
    short = secure_client.post("/v1/auth/login", json={"username": "ab", "password": "short"})
    assert short.status_code == 422
    _login(secure_client, "analyste-a", "password-a")
    alert_id = secure_client.get("/v1/console/alerts").json()["items"][0]["alert_id"]
    bad = secure_client.post(
        f"/v1/console/alerts/{alert_id}/decisions",
        json={"decision": "maybe", "comment": "x"},
    )
    assert bad.status_code == 422
    too_long = secure_client.post(
        f"/v1/console/alerts/{alert_id}/decisions",
        json={"decision": "accepted", "comment": "x" * 2001},
    )
    assert too_long.status_code == 422


def test_service_key_keeps_aml_console_contract(secure_client: TestClient) -> None:
    headers = {"X-API-Key": "test-key"}
    listing = secure_client.get("/v1/console/alerts", headers=headers)
    assert listing.status_code == 200
    assert listing.json()["ranking_method"] == "official"
    alert_id = listing.json()["items"][0]["alert_id"]
    saved = secure_client.post(
        f"/v1/console/alerts/{alert_id}/decisions",
        headers=headers,
        json={"analyst_id": "analyste-1", "decision": "needs_investigation", "comment": "à revoir"},
    )
    assert saved.status_code == 200
    created = secure_client.post(
        "/v1/console/cases",
        headers=headers,
        json={"analyst_id": "analyste-1", "alert_id": alert_id},
    )
    assert created.status_code == 200


def test_champion_and_official_metrics_unchanged() -> None:
    metrics = json.loads(METRICS.read_text(encoding="utf-8"))
    assert metrics["k"] == 300
    assert metrics["threshold"] == 0.9999999999994671
    assert metrics["roc_auc"] == 0.9148402970666824
    assert metrics["recall_at_k"] == 0.11990950226244344
    assert _sha256(METRICS) == "709d068fa1ad016947ffe9bcf37fe81d5d11ad3591bbcd0177ad59085a899657"
    from aml.serving.settings import ranking_mode

    assert ranking_mode() == "official"
    if not (CHAMPION / "model.joblib").exists():
        pytest.skip("champion absent")
    expected = {
        CHAMPION / "model.joblib": "72028d0d32817ce90042ba2268775287bafbbc82e0fed83d58f43b040707dc7f",
        CHAMPION / "preprocessor.joblib": "19ef245eb52c07e2cf7fd268cda15dc7970628d1806817eea1170b33a22b9557",
        CHAMPION / "threshold.json": "6c0a683eea426bafbf968752769b2221be430985d07a6756538fb58075552888",
        CHAMPION / "feature_schema.json": "4ae73e73db344a732343ea12e9d643a95abd7c713ce5454effc2f376e1f1b254",
    }
    for path, digest in expected.items():
        assert _sha256(path) == digest
