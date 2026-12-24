"""Replace l'alias champion sur une version antérieure."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from aml.models.registry import set_alias  # noqa: E402


def main() -> None:
    if len(sys.argv) != 2:
        raise SystemExit("Usage : python scripts/rollback.py <version>")
    set_alias(sys.argv[1], "champion")
    print(f"champion repositionné sur la version {sys.argv[1]}")


if __name__ == "__main__":
    main()
