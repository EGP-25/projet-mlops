"""Mesure de latence de /v1/score, sans Locust (D6)."""

from __future__ import annotations

import argparse
import json
import os
import platform
import statistics
import threading
import time
from datetime import UTC, datetime
from pathlib import Path

import httpx
import pandas as pd
import yaml

ROOT = Path(__file__).resolve().parents[1]


def _payload() -> dict:
    demo = ROOT / "artifacts" / "champion" / "demo_features.parquet"
    schema = json.loads((ROOT / "artifacts" / "champion" / "feature_schema.json").read_text(encoding="utf-8"))
    frame = pd.read_parquet(demo)
    row = frame.iloc[0]
    features = {}
    categorical = set(schema.get("categorical", []))
    for name in schema["features"]:
        value = row[name]
        features[name] = str(value) if name in categorical else float(value)
    return {"tx_id": int(row["tx_id"]) if "tx_id" in frame.columns else 0, "features": features}


def _percentile(values: list[float], q: float) -> float:
    ordered = sorted(values)
    if not ordered:
        return float("nan")
    index = min(len(ordered) - 1, max(0, int(round((q / 100) * (len(ordered) - 1)))))
    return ordered[index]


def measure(url: str, key: str, sequential: int, workers: int, per_worker: int, warmup: int) -> dict:
    payload = _payload()
    headers = {"X-API-Key": key}
    latencies: list[float] = []
    errors = 0

    def one_call(client: httpx.Client) -> None:
        nonlocal errors
        started = time.perf_counter()
        response = client.post(f"{url}/v1/score", json=payload, headers=headers, timeout=10)
        elapsed = (time.perf_counter() - started) * 1000
        if response.status_code != 200:
            errors += 1
        else:
            latencies.append(elapsed)

    with httpx.Client() as client:
        for _ in range(warmup):
            client.post(f"{url}/v1/score", json=payload, headers=headers, timeout=10)
        started = time.perf_counter()
        for _ in range(sequential):
            one_call(client)
        sequential_s = time.perf_counter() - started

        def worker() -> None:
            with httpx.Client() as local:
                for _ in range(per_worker):
                    one_call(local)

        threads = [threading.Thread(target=worker) for _ in range(workers)]
        started = time.perf_counter()
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        concurrent_s = time.perf_counter() - started

    total = sequential + workers * per_worker
    return {
        "p50_ms": _percentile(latencies, 50),
        "p95_ms": _percentile(latencies, 95),
        "p99_ms": _percentile(latencies, 99),
        "mean_ms": statistics.fmean(latencies) if latencies else float("nan"),
        "throughput_rps": total / max(sequential_s + concurrent_s, 1e-9),
        "error_rate": errors / max(total, 1),
        "n_ok": len(latencies),
        "n_errors": errors,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default=os.environ.get("AML_API_URL", "http://localhost:8000"))
    parser.add_argument("--short", action="store_true")
    parser.add_argument("--ci", action="store_true")
    args = parser.parse_args()
    key = os.environ.get("AML_API_KEYS", "change-me-key-1").split(",")[0]
    if args.short:
        result = measure(args.url, key, sequential=30, workers=4, per_worker=10, warmup=5)
    else:
        result = measure(args.url, key, sequential=500, workers=20, per_worker=50, warmup=50)
    params = yaml.safe_load((ROOT / "params.yaml").read_text(encoding="utf-8"))
    target = params["serving"]["latency_p95_ms_ci"] if args.ci else params["serving"]["latency_p95_ms_target"]
    result.update(
        {
            "machine": platform.platform(),
            "measured_at": datetime.now(UTC).isoformat(),
            "target_p95_ms": target,
            "target_met": result["p95_ms"] <= float(target),
        }
    )
    out = ROOT / "reports" / "latency.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps(result, indent=2))
    if not result["target_met"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
