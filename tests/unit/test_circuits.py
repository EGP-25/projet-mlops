"""Analyse des motifs et comptage des circuits coupés."""

from pathlib import Path

import pandas as pd

from aml.data.circuits import link_circuits, parse_patterns
from aml.data.split import count_split_circuits


def test_parse_and_link_patterns(tmp_path: Path) -> None:
    text = """BEGIN LAUNDERING ATTEMPT - CYCLE:  Max 3 hops
2022/09/01 00:10,10,A0,10,A1,100.0,US Dollar,100.0,US Dollar,ACH,1
2022/09/01 00:25,10,A1,10,A2,100.0,US Dollar,100.0,US Dollar,ACH,1
END LAUNDERING ATTEMPT - CYCLE
"""
    path = tmp_path / "patterns.txt"
    path.write_text(text, encoding="utf-8")
    patterns = parse_patterns(path)
    assert len(patterns) == 2
    assert patterns["circuit_id"].nunique() == 1
    transactions = pd.DataFrame(
        {
            "tx_id": [1, 2],
            "ts": pd.to_datetime(["2022-09-01 00:10", "2022-09-01 00:25"]),
            "src_account": ["A0", "A1"],
            "dst_account": ["A1", "A2"],
            "amount_paid": [100.0, 100.0],
        }
    )
    linked = link_circuits(transactions, patterns)
    assert linked["tx_id"].notna().all()


def test_crossing_circuits_are_counted() -> None:
    circuits = pd.DataFrame({"circuit_id": [7, 7], "tx_id": [1, 2]})
    train = pd.DataFrame({"tx_id": [1]})
    valid = pd.DataFrame({"tx_id": [2]})
    test = pd.DataFrame({"tx_id": [3]})
    assert count_split_circuits(circuits, train, valid, test) == 1
