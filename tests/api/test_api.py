"""Tests du contrat FastAPI."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from aml.features.names import categorical_features

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))


@pytest.fixture
def champion_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    from make_mini_champion import write_champion

    target = tmp_path / "champion"
    write_champion(target)
    monkeypatch.setenv("AML_MODEL_DIR", str(target))
    monkeypatch.setenv("AML_API_KEYS", "test-key")
    return target


@pytest.fixture
def client(champion_dir: Path) -> TestClient:
    from aml.serving import app as app_module

    app_module.STORE.directory = champion_dir
    app_module.STORE.load()
    return TestClient(app_module.app)


def _valid_payload(champion_dir: Path) -> dict:
    schema = json.loads((champion_dir / "feature_schema.json").read_text(encoding="utf-8"))
    demo = pd.read_parquet(champion_dir / "demo_features.parquet").iloc[0]
    categorical = set(schema.get("categorical", categorical_features()))
    features = {}
    for name in schema["features"]:
        value = demo[name]
        features[name] = str(value) if name in categorical else float(value)
    return {"tx_id": int(demo["tx_id"]), "features": features}


def test_health_without_key(client: TestClient) -> None:
    response = client.get("/health")
    assert response.status_code == 200
    assert "X-Process-Time-ms" in response.headers


def test_score_requires_key(client: TestClient, champion_dir: Path) -> None:
    payload = _valid_payload(champion_dir)
    assert client.post("/v1/score", json=payload).status_code == 401
    assert client.post("/v1/score", json=payload, headers={"X-API-Key": "wrong"}).status_code == 401


def test_score_valid_and_invalid(client: TestClient, champion_dir: Path) -> None:
    payload = _valid_payload(champion_dir)
    headers = {"X-API-Key": "test-key"}
    ok = client.post("/v1/score", json=payload, headers=headers)
    assert ok.status_code == 200
    body = ok.json()
    assert 0.0 <= body["risk_score"] <= 1.0
    assert "raw_score" in body
    assert isinstance(body["raw_score"], float)
    assert len(body["reasons"]) <= 3
    missing = {"tx_id": 1, "features": {}}
    assert client.post("/v1/score", json=missing, headers=headers).status_code == 422
    bad_type = _valid_payload(champion_dir)
    first_numeric = next(name for name in bad_type["features"] if name not in categorical_features())
    bad_type["features"][first_numeric] = "abc"
    assert client.post("/v1/score", json=bad_type, headers=headers).status_code == 422
    nan_payload = _valid_payload(champion_dir)
    nan_payload["features"][first_numeric] = None
    assert client.post("/v1/score", json=nan_payload, headers=headers).status_code == 422


def test_model_info_and_batch_limit(client: TestClient, champion_dir: Path) -> None:
    headers = {"X-API-Key": "test-key"}
    info = client.get("/v1/model-info", headers=headers)
    assert info.status_code == 200
    assert info.json()["model_version"]
    payload = _valid_payload(champion_dir)
    too_many = {"items": [payload] * 1001}
    assert client.post("/v1/score/batch", json=too_many, headers=headers).status_code == 422


def test_missing_model_returns_503(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AML_MODEL_DIR", str(tmp_path / "absent"))
    monkeypatch.setenv("AML_API_KEYS", "test-key")
    from aml.serving import app as app_module

    app_module.STORE.directory = tmp_path / "absent"
    app_module.STORE.load()
    client = TestClient(app_module.app)
    assert client.get("/health").status_code == 503
