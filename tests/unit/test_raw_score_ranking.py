"""Classement expérimental par score brut, sans toucher au champion ni aux métriques officielles."""

from __future__ import annotations

import hashlib
import json
import sqlite3
import sys
from pathlib import Path

import pandas as pd
import pytest

from aml.alerts.db import connect, init_db
from aml.alerts.ranking import attach_ranking, ranking_score_of
from aml.alerts.repository import AlertRepository
from aml.alerts.service import select_daily_alerts
from aml.serving.model_store import ModelStore, raw_score_vector

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
CHAMPION = ROOT / "artifacts" / "champion"
VERSION_1 = ROOT / "artifacts" / "versions" / "1"
METRICS = ROOT / "reports" / "metrics.json"


def _alert(**overrides) -> dict:
    payload = {
        "tx_id": 1,
        "account_id": "A0",
        "scoring_date": "2022-09-10",
        "risk_score": 1.0,
        "raw_score": 40.0,
        "reasons": [{"feature": "hour", "text": "Horaire"}],
        "model_version": "1",
        "threshold": 0.999,
    }
    payload.update(overrides)
    return payload


def test_raw_score_is_extracted_from_model(tmp_path: Path) -> None:
    from make_mini_champion import write_champion

    target = write_champion(tmp_path / "mini")
    store = ModelStore(target)
    store.load()
    frame = pd.read_parquet(target / "demo_features.parquet").head(8)
    results = store.score_frame(frame, explain=False)
    matrix = store.preprocessor.transform(frame)
    expected = raw_score_vector(store.model, matrix)
    proba = store.model.predict_proba(matrix)[:, 1]
    assert len(results) == len(frame)
    for index, item in enumerate(results):
        assert item["raw_score"] == pytest.approx(float(expected[index]))
        assert item["risk_score"] == pytest.approx(float(proba[index]))
        assert 0.0 <= item["risk_score"] <= 1.0


def test_raw_score_is_persisted_outside_unit_interval() -> None:
    repo = AlertRepository(":memory:")
    assert repo.insert_alerts([_alert(raw_score=879.94, risk_score=1.0)]) == 1
    stored = repo.list_alerts(ranking_method="official")[0]
    assert stored["risk_score"] == pytest.approx(1.0)
    assert stored["raw_score"] == pytest.approx(879.94)
    with pytest.raises(sqlite3.IntegrityError):
        repo.conn.execute(
            """
            INSERT INTO alerts (
              tx_id, account_id, scoring_date, risk_score, reasons_json,
              model_version, threshold, status, created_at
            ) VALUES (99, 'A0', '2022-09-10', 879.94, '[]', '1', 0.5, 'open', 'now')
            """
        )


def test_sqlite_migration_keeps_legacy_alerts(tmp_path: Path) -> None:
    db_file = tmp_path / "legacy.db"
    conn = sqlite3.connect(db_file)
    conn.executescript(
        """
        CREATE TABLE alerts (
          alert_id INTEGER PRIMARY KEY AUTOINCREMENT,
          tx_id INTEGER NOT NULL,
          account_id TEXT NOT NULL,
          scoring_date TEXT NOT NULL,
          risk_score REAL NOT NULL CHECK (risk_score BETWEEN 0 AND 1),
          reasons_json TEXT NOT NULL,
          model_version TEXT NOT NULL,
          threshold REAL NOT NULL,
          status TEXT NOT NULL DEFAULT 'open',
          created_at TEXT NOT NULL,
          UNIQUE (tx_id, model_version)
        );
        CREATE TABLE decisions (
          decision_id INTEGER PRIMARY KEY AUTOINCREMENT,
          alert_id INTEGER NOT NULL,
          analyst_id TEXT NOT NULL,
          decision TEXT NOT NULL,
          comment TEXT,
          model_version TEXT NOT NULL,
          decided_at TEXT NOT NULL
        );
        INSERT INTO alerts (
          tx_id, account_id, scoring_date, risk_score, reasons_json,
          model_version, threshold, status, created_at
        ) VALUES (11, 'ACC-1', '2022-09-10', 1.0, '[]', '1', 0.99, 'open', 'now');
        """
    )
    conn.commit()
    conn.close()

    init_db(db_file)
    migrated = connect(db_file)
    columns = {row[1] for row in migrated.execute("PRAGMA table_info(alerts)").fetchall()}
    assert {"raw_score", "ranking_score", "ranking_method"} <= columns
    row = dict(migrated.execute("SELECT * FROM alerts_current WHERE tx_id = 11").fetchone())
    migrated.close()
    assert row["risk_score"] == pytest.approx(1.0)
    assert row["raw_score"] is None

    repo = AlertRepository(db_file)
    official = repo.list_alerts(ranking_method="official")
    assert len(official) == 1
    assert official[0]["ranking_method"] == "official"
    assert official[0]["ranking_score"] == pytest.approx(1.0)
    experimental = repo.list_alerts(ranking_method="raw_score")
    assert experimental[0]["tx_id"] == 11
    assert repo.fill_missing_raw_score(11, "1", 42.5)
    filled = repo.list_alerts(ranking_method="raw_score")[0]
    assert filled["raw_score"] == pytest.approx(42.5)
    assert filled["risk_score"] == pytest.approx(1.0)


def test_experimental_ranking_is_descending_and_deterministic() -> None:
    scored = pd.DataFrame(
        {
            "tx_id": [30, 10, 20, 40],
            "risk_score": [1.0, 1.0, 1.0, 0.2],
            "raw_score": [50.0, 80.0, 80.0, 90.0],
        }
    )
    selected, summary = select_daily_alerts(scored, threshold=0.9, k=3, ranking_method="raw_score")
    assert list(selected["tx_id"]) == [10, 20, 30]
    assert summary["n_above_threshold"] == 3
    official, _ = select_daily_alerts(scored, threshold=0.9, k=3, ranking_method="official")
    assert list(official["tx_id"]) == [10, 20, 30]


def test_saturated_probabilities_are_ordered_by_raw_score() -> None:
    scored = pd.DataFrame(
        {
            "tx_id": [101, 102, 103, 104],
            "risk_score": [1.0, 1.0, 1.0, 1.0],
            "raw_score": [41.2, 120.5, 37.0, 88.1],
        }
    )
    official, _ = select_daily_alerts(scored, threshold=0.999, k=4, ranking_method="official")
    experimental, _ = select_daily_alerts(scored, threshold=0.999, k=4, ranking_method="raw_score")
    assert list(official["tx_id"]) == [101, 102, 103, 104]
    assert list(experimental["tx_id"]) == [102, 104, 101, 103]
    assert set(official["tx_id"]) == set(experimental["tx_id"])

    repo = AlertRepository(":memory:")
    repo.insert_alerts(
        [
            _alert(tx_id=101, raw_score=41.2),
            _alert(tx_id=102, raw_score=120.5),
            _alert(tx_id=103, raw_score=37.0),
            _alert(tx_id=104, raw_score=88.1),
        ]
    )
    official_rows = repo.list_alerts(ranking_method="official")
    experimental_rows = repo.list_alerts(ranking_method="raw_score")
    assert [row["tx_id"] for row in official_rows] == [101, 102, 103, 104]
    assert [row["tx_id"] for row in experimental_rows] == [102, 104, 101, 103]
    assert [row["ranking_score"] for row in experimental_rows] == [120.5, 88.1, 41.2, 37.0]
    assert all(row["risk_score"] == pytest.approx(1.0) for row in experimental_rows)


def test_official_ranking_default_is_unchanged() -> None:
    scored = pd.DataFrame({"tx_id": [1, 2, 3, 4], "risk_score": [0.9, 0.85, 0.2, 0.95]})
    selected, summary = select_daily_alerts(scored, threshold=0.8, k=2)
    assert list(selected["tx_id"]) == [4, 1]
    assert summary["n_alerts"] == 2
    repo = AlertRepository(":memory:")
    repo.insert_alerts(
        [
            _alert(tx_id=1, risk_score=0.91, raw_score=10.0),
            _alert(tx_id=2, risk_score=0.97, raw_score=9.0),
        ]
    )
    listed = repo.list_alerts()
    assert [row["tx_id"] for row in listed] == [2, 1]
    assert listed[0]["ranking_method"] == "official"
    assert listed[0]["ranking_score"] == pytest.approx(0.97)


def test_legacy_insert_without_raw_score_still_works() -> None:
    repo = AlertRepository(":memory:")
    inserted = repo.insert_alerts(
        [
            {
                "tx_id": 7,
                "account_id": "A0",
                "scoring_date": "2022-09-08",
                "risk_score": 0.91,
                "reasons": [],
                "model_version": "1",
                "threshold": 0.5,
            }
        ]
    )
    assert inserted == 1
    row = repo.list_alerts()[0]
    assert row["risk_score"] == pytest.approx(0.91)
    assert row["raw_score"] is None
    assert row["ranking_score"] == pytest.approx(0.91)


def test_ranking_score_is_not_a_probability() -> None:
    assert ranking_score_of(1.0, 120.5, "raw_score") == pytest.approx(120.5)
    payload = attach_ranking({"risk_score": 1.0, "raw_score": 120.5}, "raw_score")
    assert payload["ranking_label"] == "Classement expérimental"
    assert payload["ranking_score"] > 1.0


@pytest.mark.skipif(not (VERSION_1 / "model.joblib").exists(), reason="version 1 absente")
def test_version_1_raw_score_separates_saturated_probabilities() -> None:
    store = ModelStore(VERSION_1)
    store.load()
    test_path = ROOT / "data" / "processed" / "test.parquet"
    if not test_path.exists():
        pytest.skip("test.parquet absent")
    frame = pd.read_parquet(test_path)
    sample = frame.head(5000)
    scored = store.score_frame(sample, explain=False)
    saturated = [item for item in scored if item["risk_score"] == 1.0]
    if len(saturated) < 2:
        full = store.score_frame(frame, explain=False)
        saturated = [item for item in full if item["risk_score"] == 1.0]
    assert len(saturated) >= 2
    raw_values = [item["raw_score"] for item in saturated]
    assert len(set(raw_values)) >= 2
    ordered = sorted(saturated, key=lambda item: (-item["raw_score"], item["tx_id"]))
    assert ordered[0]["raw_score"] >= ordered[-1]["raw_score"]
    assert all(item["risk_score"] == 1.0 for item in ordered)


def test_version_1_archive_is_unchanged() -> None:
    """Le retour arrière doit remettre exactement l'ancien champion LightGBM."""
    path = VERSION_1 / "model.joblib"
    if not path.exists():
        pytest.skip("version 1 absente")
    digest = "72028d0d32817ce90042ba2268775287bafbbc82e0fed83d58f43b040707dc7f"
    assert hashlib.sha256(path.read_bytes()).hexdigest() == digest


def test_champion_and_official_metrics_are_unchanged() -> None:
    expected = {
        CHAMPION / "model.joblib": "72186cdf4696fb5005f54f2166fd82b93271a4f53224b8f22e9068f610c59477",
        CHAMPION / "preprocessor.joblib": "47d3283277da2b88419092ba29f34abcc03f2d13d1d91a97c66f44f4410077e3",
        CHAMPION / "threshold.json": "9ff1cfbd810cfa3c5aa3ad5e5d44522a8f511208580456d64f3d00ec85c859ba",
        METRICS: "331c3f71d0785b043acd60c4be6c296e186865453fad9f1a65ee5be4e502cc72",
    }
    for path, digest in expected.items():
        if not path.exists():
            pytest.skip(f"{path.name} absent")
        payload = path.read_bytes()
        if path == METRICS:
            payload = payload.replace(b"\r\n", b"\n")
        assert hashlib.sha256(payload).hexdigest() == digest
    metrics = json.loads(METRICS.read_text(encoding="utf-8"))
    assert metrics["k"] == 300
    assert metrics["roc_auc"] == 0.983755100409661
    assert metrics["recall_at_k"] == 0.4434389140271493
