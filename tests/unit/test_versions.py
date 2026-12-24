"""Le retour arrière change réellement le modèle servi, et les listes suivent la version servie."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

from aml.alerts.repository import AlertRepository
from aml.models.versions import REQUIRED_FILES, archive_version, restore_version, version_dir
from aml.serving.model_store import directory_for_version, served_version

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))


def _bundle(folder: Path, version: str) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    for name in REQUIRED_FILES:
        (folder / name).write_text(f"{name}-{version}", encoding="utf-8")
    (folder / "model_info.json").write_text(json.dumps({"model_version": version}), encoding="utf-8")
    return folder


def test_restore_replaces_the_served_model(tmp_path: Path) -> None:
    champion = tmp_path / "champion"
    versions = tmp_path / "versions"
    archive_version(_bundle(champion, "1"), "1", versions)
    archive_version(_bundle(champion, "2"), "2", versions)
    assert served_version(champion) == "2"
    restore_version("1", champion, versions)
    assert served_version(champion) == "1"
    assert (champion / "model.joblib").read_text(encoding="utf-8") == "model.joblib-1"
    restore_version("2", champion, versions)
    assert (champion / "model.joblib").read_text(encoding="utf-8") == "model.joblib-2"


def test_missing_version_keeps_the_champion(tmp_path: Path) -> None:
    champion = _bundle(tmp_path / "champion", "2")
    with pytest.raises(FileNotFoundError):
        restore_version("9", champion, tmp_path / "versions")
    assert served_version(champion) == "2"
    with pytest.raises(ValueError):
        version_dir("../champion")


def test_rollback_refuses_before_moving_the_alias(monkeypatch: pytest.MonkeyPatch) -> None:
    import rollback

    calls: list[str] = []
    monkeypatch.setattr(rollback, "set_alias", lambda version, alias: calls.append(version))
    monkeypatch.setattr(sys, "argv", ["rollback.py", "987654"])
    with pytest.raises(SystemExit, match="Retour arrière refusé"):
        rollback.main()
    assert calls == []


def test_alert_is_explained_by_its_own_version(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    champion = _bundle(tmp_path / "champion", "2")
    old = _bundle(tmp_path / "versions" / "1", "1")
    monkeypatch.setenv("AML_MODEL_DIR", str(champion))
    assert directory_for_version("2") == champion
    assert directory_for_version("1") == old
    assert directory_for_version("7") == champion
    assert directory_for_version("../versions/1") == champion


def test_lists_can_be_limited_to_one_version() -> None:
    repo = AlertRepository(":memory:")
    base = {"scoring_date": "2022-09-10", "risk_score": 0.9, "reasons": [], "threshold": 0.5}
    repo.insert_alerts(
        [
            {**base, "tx_id": 1, "account_id": "A", "model_version": "1"},
            {**base, "tx_id": 1, "account_id": "A", "model_version": "2"},
            {**base, "tx_id": 2, "account_id": "B", "model_version": "2"},
        ]
    )
    assert repo.count_alerts() == 3
    assert repo.count_alerts(model_version="2") == 2
    assert {row["model_version"] for row in repo.list_alerts(model_version="1")} == {"1"}
    assert [row["account_id"] for row in repo.account_summary(model_version="1")] == ["A"]
