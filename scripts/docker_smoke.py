"""Construit l'image API, démarre le conteneur et vérifie santé, score et latence courte."""

from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
IMAGE = "aml-api:smoke"
NAME = "aml-api-smoke"
KEY = "ci-test-key"


def run(args: list[str]) -> None:
    print("+", " ".join(args))
    subprocess.run(args, cwd=ROOT, check=True)


def main() -> None:
    champion = ROOT / "artifacts" / "champion" / "model.joblib"
    if not champion.exists():
        run([sys.executable, "scripts/make_mini_champion.py"])
    run(["docker", "build", "-f", "Dockerfile.api", "-t", IMAGE, "."])
    subprocess.run(["docker", "rm", "-f", NAME], cwd=ROOT, check=False)
    run(
        [
            "docker",
            "run",
            "-d",
            "--name",
            NAME,
            "-p",
            "8000:8000",
            "-e",
            f"AML_API_KEYS={KEY}",
            IMAGE,
        ]
    )
    try:
        deadline = time.time() + 60
        healthy = False
        while time.time() < deadline:
            try:
                response = httpx.get("http://localhost:8000/health", timeout=2)
                if response.status_code == 200:
                    healthy = True
                    break
            except httpx.HTTPError:
                time.sleep(1)
        if not healthy:
            raise SystemExit("API non saine après démarrage du conteneur.")
        env = os.environ.copy()
        env["AML_API_KEYS"] = KEY
        env["AML_API_URL"] = "http://localhost:8000"
        subprocess.run(
            [sys.executable, "scripts/latency_check.py", "--short", "--ci"],
            cwd=ROOT,
            check=True,
            env=env,
        )
    finally:
        subprocess.run(["docker", "rm", "-f", NAME], cwd=ROOT, check=False)


if __name__ == "__main__":
    main()
