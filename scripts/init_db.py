"""Initialise la base SQLite d'audit."""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from aml.alerts.db import init_db  # noqa: E402


def main() -> None:
    path = ROOT / "data" / "app" / "aml.db"
    init_db(path)
    print(f"Base initialisée : {path}")


if __name__ == "__main__":
    main()
