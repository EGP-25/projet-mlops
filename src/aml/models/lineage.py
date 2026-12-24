"""Tags de traçabilité Git / DVC / paramètres."""

from __future__ import annotations

import hashlib
import subprocess

import yaml

from aml.paths import ROOT


def _git(args: list[str]) -> str:
    try:
        result = subprocess.run(
            ["git", *args],
            cwd=ROOT,
            check=False,
            capture_output=True,
            text=True,
        )
    except OSError:
        return ""
    return result.stdout.strip()


def git_commit() -> str:
    commit = _git(["rev-parse", "--verify", "HEAD"])
    if not commit or commit == "HEAD":
        return "uncommitted"
    return commit


def git_dirty() -> bool:
    status = _git(["status", "--porcelain"])
    return bool(status)


def params_hash() -> str:
    payload = (ROOT / "params.yaml").read_bytes()
    return hashlib.sha256(payload).hexdigest()[:16]


def dvc_md5(path_key: str) -> str:
    lock_path = ROOT / "dvc.lock"
    if not lock_path.exists():
        return ""
    lock = yaml.safe_load(lock_path.read_text(encoding="utf-8")) or {}
    stages = lock.get("stages", {})
    for stage in stages.values():
        for item in stage.get("outs", []) + stage.get("deps", []):
            if item.get("path") == path_key:
                return str(item.get("md5") or item.get("hash") or "")
    return ""


def lineage_tags() -> dict[str, str]:
    return {
        "git_commit": git_commit(),
        "git_dirty": str(git_dirty()).lower(),
        "dvc_train_md5": dvc_md5("data/processed/train.parquet"),
        "dvc_test_md5": dvc_md5("data/processed/test.parquet"),
        "params_hash": params_hash(),
    }
