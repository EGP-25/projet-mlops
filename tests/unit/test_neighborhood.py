"""Voisinage causal autour d'un virement signalé."""

import pandas as pd

from aml.explain.neighborhood import build_neighborhood


def _frame() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "tx_id": [1, 2, 3, 4, 5],
            "ts": pd.to_datetime(
                [
                    "2022-09-09 10:00:00",
                    "2022-09-10 08:00:00",
                    "2022-09-10 09:00:00",
                    "2022-09-10 11:00:00",
                    "2022-09-10 12:00:00",
                ]
            ),
            "src_account": ["A", "B", "C", "A", "D"],
            "dst_account": ["B", "C", "A", "B", "A"],
            "amount_paid": [10.0, 20.0, 30.0, 40.0, 50.0],
        }
    )


def test_neighborhood_keeps_cycle_and_hides_future_transfer() -> None:
    transfer = {
        "tx_id": 4,
        "ts": pd.Timestamp("2022-09-10 11:00:00"),
        "src_account": "A",
        "dst_account": "B",
        "amount_paid": 40.0,
    }
    graph = build_neighborhood(
        _frame(),
        transfer,
        lookback="72h",
        hop_limit=2,
        max_nodes=24,
        max_edges=40,
        max_cycles=8,
        cycle_max_len=3,
    )
    accounts = {node["account_id"] for node in graph["nodes"]}
    assert accounts == {"A", "B", "C"}
    assert "D" not in accounts
    assert any(edge["alert_edge"] for edge in graph["edges"])
    assert any(cycle[0] == cycle[-1] and "A" in cycle and "B" in cycle and "C" in cycle for cycle in graph["cycles"])
    assert graph["window_end"] == pd.Timestamp("2022-09-10 11:00:00").isoformat()
