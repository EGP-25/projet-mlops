"""Attend que /health réponde, avec httpx."""

from __future__ import annotations

import sys
import time

import httpx


def main() -> None:
    deadline = time.time() + 60
    while time.time() < deadline:
        try:
            response = httpx.get("http://localhost:8000/health", timeout=2)
            if response.status_code == 200:
                print("health ok")
                return
        except httpx.HTTPError:
            time.sleep(1)
    print("health timeout")
    sys.exit(1)


if __name__ == "__main__":
    main()
