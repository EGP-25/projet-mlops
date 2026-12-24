"""Analyses réseau locales, cycles temporels et indicateur expérimental."""

from __future__ import annotations

from pathlib import Path

import networkx as nx
import pandas as pd
import pytest

from aml.explain.neighborhood import (
    build_neighborhood,
    clear_neighborhood_cache,
    neighborhood_for_tx,
    prepare_transfers,
    reconstruct_temporal_cycle,
)
from aml.explain.network_intelligence import (
    build_network_intelligence,
    centrality_analysis,
    clear_network_cache,
    community_analysis,
    detect_patterns,
    experimental_network_score,
    flow_analysis,
)

SETTINGS = {
    "lookback": "72h",
    "hop_limit": 2,
    "max_nodes": 24,
    "max_edges": 40,
    "max_cycles": 8,
    "cycle_max_len": 3,
}


def _frame(rows: list[tuple]) -> pd.DataFrame:
    frame = pd.DataFrame(rows, columns=["tx_id", "ts", "src_account", "dst_account", "amount_paid"])
    frame["ts"] = pd.to_datetime(frame["ts"], errors="coerce")
    return frame


def _cycle_frame() -> pd.DataFrame:
    return _frame(
        [
            (12, "2022-09-10 06:00:00", "B", "C", 80.0),
            (13, "2022-09-10 07:00:00", "C", "A", 60.0),
            (11, "2022-09-10 08:00:00", "A", "B", 100.0),
            (14, "2022-09-10 09:00:00", "D", "A", 10.0),
        ]
    )


def _transfer(tx_id: int = 11) -> dict:
    return {
        "tx_id": tx_id,
        "ts": pd.Timestamp("2022-09-10 08:00:00"),
        "src_account": "A",
        "dst_account": "B",
        "amount_paid": 100.0,
    }


def test_prepare_drops_missing_timestamps_negatives_and_duplicate_ids() -> None:
    raw = _frame(
        [
            (1, "2022-09-10 08:00:00", "A", "B", 10.0),
            (1, "2022-09-10 07:00:00", "A", "C", 99.0),
            (2, None, "A", "B", 10.0),
            (3, "2022-09-10 08:00:00", "A", "B", -4.0),
            (4, "2022-09-10 08:00:00", "A", "B", 0.0),
        ]
    )
    cleaned = prepare_transfers(raw)
    assert list(cleaned["tx_id"]) == [1, 4]
    assert float(cleaned.loc[cleaned["tx_id"] == 1, "amount_paid"].iloc[0]) == 99.0
    assert 0.0 in set(cleaned["amount_paid"])


def test_neighborhood_keeps_direction_and_hides_future_transfer() -> None:
    graph = build_neighborhood(_cycle_frame(), _transfer(), **SETTINGS)
    accounts = {node["account_id"] for node in graph["nodes"]}
    assert {"A", "B", "C"} <= accounts
    assert "D" not in accounts
    alert_edge = next(edge for edge in graph["edges"] if edge["alert_edge"])
    assert alert_edge["src_account"] == "A"
    assert alert_edge["dst_account"] == "B"
    assert alert_edge["transfers"]
    assert graph["window_end"] == pd.Timestamp("2022-09-10 08:00:00").isoformat()
    assert graph["temporal_bound"]["future_excluded"] is True


def test_temporal_cycle_tries_rotations_and_returns_transactions() -> None:
    local = prepare_transfers(_cycle_frame())
    reconstructed = reconstruct_temporal_cycle(["A", "B", "C"], local)
    assert reconstructed is not None
    assert reconstructed["accounts"][0] == reconstructed["accounts"][-1]
    assert [item["tx_id"] for item in reconstructed["transactions"]] == [12, 13, 11]
    assert reconstructed["amount_initial"] == 80.0
    assert reconstructed["amount_returned"] == 100.0
    graph = build_neighborhood(_cycle_frame(), _transfer(), **SETTINGS)
    assert any(cycle[0] == cycle[-1] and {"A", "B", "C"} <= set(cycle) for cycle in graph["cycles"])


def test_reverse_timestamps_are_not_a_temporal_cycle() -> None:
    raw = _frame(
        [
            (1, "2022-09-10 08:00:00", "A", "B", 10.0),
            (2, "2022-09-10 07:00:00", "B", "C", 10.0),
            (3, "2022-09-10 06:00:00", "C", "A", 10.0),
        ]
    )
    assert reconstruct_temporal_cycle(["A", "B", "C"], prepare_transfers(raw)) is None
    graph = build_neighborhood(
        raw,
        {
            "tx_id": 1,
            "ts": pd.Timestamp("2022-09-10 08:00:00"),
            "src_account": "A",
            "dst_account": "B",
            "amount_paid": 10.0,
        },
        **SETTINGS,
    )
    assert graph["cycles"] == []


def test_self_transfer_is_not_a_cycle() -> None:
    raw = _frame(
        [
            (1, "2022-09-10 08:00:00", "A", "A", 50.0),
            (2, "2022-09-10 07:00:00", "A", "B", 20.0),
        ]
    )
    graph = build_neighborhood(
        raw,
        {
            "tx_id": 1,
            "ts": pd.Timestamp("2022-09-10 08:00:00"),
            "src_account": "A",
            "dst_account": "A",
            "amount_paid": 50.0,
        },
        **SETTINGS,
    )
    assert any(edge["self_transfer"] for edge in graph["edges"])
    assert graph["cycles"] == []
    assert reconstruct_temporal_cycle(["A"], prepare_transfers(raw)) is None


def test_empty_and_isolated_neighborhood() -> None:
    empty_frame = pd.DataFrame(columns=["tx_id", "ts", "src_account", "dst_account", "amount_paid"])
    empty = build_neighborhood(empty_frame, _transfer(), **SETTINGS)
    assert {node["account_id"] for node in empty["nodes"]} == {"A", "B"}
    assert empty["edges"] == []
    isolated = build_neighborhood(_frame([(11, "2022-09-10 08:00:00", "A", "B", 100.0)]), _transfer(), **SETTINGS)
    assert {node["account_id"] for node in isolated["nodes"]} == {"A", "B"}
    assert len(isolated["edges"]) == 1


def test_communities_and_centralities_stay_on_local_graph() -> None:
    graph = nx.DiGraph()
    graph.add_edge("A", "B", amount=10.0)
    graph.add_edge("B", "C", amount=10.0)
    graph.add_edge("C", "A", amount=10.0)
    graph.add_edge("D", "E", amount=1.0)
    communities = community_analysis(graph)
    assert communities
    assert sum(item["size"] for item in communities) == 5
    assert all("accounts" in item and item["central_accounts"] for item in communities)
    centrality = centrality_analysis(graph)
    assert set(centrality["degree"]) == {"A", "B", "C", "D", "E"}
    assert centrality["betweenness"]["B"] >= centrality["betweenness"]["D"]
    assert abs(sum(centrality["pagerank"].values()) - 1.0) < 1e-6
    assert community_analysis(nx.DiGraph()) == []
    assert centrality_analysis(nx.DiGraph())["degree"] == {}


def test_flows_concentration_and_redistribution_delay() -> None:
    local = prepare_transfers(
        _frame(
            [
                (1, "2022-09-10 08:00:00", "X", "A", 40.0),
                (2, "2022-09-10 08:30:00", "Y", "A", 60.0),
                (3, "2022-09-10 09:00:00", "A", "B", 50.0),
            ]
        )
    )
    flows = {item["account_id"]: item for item in flow_analysis(local, ["A", "B"])}
    assert flows["A"]["in_amount"] == 100.0
    assert flows["A"]["out_amount"] == 50.0
    assert flows["A"]["n_sources"] == 2
    assert flows["A"]["top_source_share"] == pytest.approx(0.6)
    assert flows["A"]["median_redistribution_seconds"] == 2700.0
    assert flows["B"]["in_amount"] == 50.0


def test_patterns_return_justifying_transactions(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    raw = _frame(
        [
            (21, "2022-09-10 05:00:00", "S1", "A", 10.0),
            (22, "2022-09-10 05:10:00", "S2", "A", 10.0),
            (23, "2022-09-10 05:20:00", "S3", "A", 10.0),
            (24, "2022-09-10 06:00:00", "A", "T1", 8.0),
            (25, "2022-09-10 06:10:00", "A", "T2", 8.0),
            (26, "2022-09-10 06:20:00", "A", "T3", 8.0),
            (27, "2022-09-10 06:30:00", "T1", "U", 7.0),
            (11, "2022-09-10 08:00:00", "A", "B", 100.0),
        ]
    )
    path = tmp_path / "transactions.parquet"
    raw.to_parquet(path, index=False)
    monkeypatch.setenv("AML_TRANSACTIONS_PATH", str(path))
    clear_network_cache()
    payload = build_network_intelligence(11, "72h", path)
    kinds = {item["pattern"] for item in payload["patterns"]}
    assert "fan-in" in kinds
    assert "fan-out" in kinds
    assert "layering" in kinds
    assert "rapid-movement" in kinds
    for item in payload["patterns"]:
        assert item["accounts"]
        assert item["transactions"]
        assert all("tx_id" in tx and "ts" in tx and "amount_paid" in tx for tx in item["transactions"])
    assert payload["network_score_experimental"]["name"] == "network_score_experimental"
    assert payload["network_score_experimental"]["modifies_official_ranking"] is False
    assert "risk_score" not in payload
    assert "label" not in payload
    assert payload["temporal_bound"]["end"] == pd.Timestamp("2022-09-10 08:00:00").isoformat()


def test_circular_flow_and_experimental_score_breakdown() -> None:
    graph = build_neighborhood(_cycle_frame().loc[lambda frame: frame["tx_id"] != 14], _transfer(), **SETTINGS)
    local = prepare_transfers(_cycle_frame().loc[lambda frame: frame["tx_id"] != 14])
    from aml.explain.network_intelligence import _digraph, detailed_cycles

    cycles = detailed_cycles(graph, local)
    assert cycles
    assert cycles[0]["transactions"]
    patterns = detect_patterns(graph, _digraph(graph), local, cycles)
    assert any(item["pattern"] == "circular-flow" for item in patterns)
    score = experimental_network_score(graph, cycles, [], {"betweenness": {"A": 1.0, "B": 0.0}}, patterns)
    assert score["value"] >= 25
    assert any(item["criterion"] == "cycle_temporel" and item["points"] == 25 for item in score["criteria"])
    assert score["method"]


def test_lookback_and_future_bound_on_real_loader(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    raw = _frame(
        [
            (1, "2022-09-09 20:00:00", "C", "A", 10.0),
            (11, "2022-09-10 08:00:00", "A", "B", 100.0),
            (12, "2022-09-10 09:00:00", "B", "Z", 90.0),
        ]
    )
    path = tmp_path / "transactions.parquet"
    raw.to_parquet(path, index=False)
    monkeypatch.setenv("AML_TRANSACTIONS_PATH", str(path))
    clear_neighborhood_cache()
    short = neighborhood_for_tx(11, path, "6h")
    wide = neighborhood_for_tx(11, path, "72h")
    assert "C" not in {node["account_id"] for node in short["nodes"]}
    assert "C" in {node["account_id"] for node in wide["nodes"]}
    assert "Z" not in {node["account_id"] for node in wide["nodes"]}
    assert short["lookback"] == "6h"
    with pytest.raises(ValueError):
        neighborhood_for_tx(11, path, "96h")


def test_network_cache_is_isolated_by_lookback(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    raw = _frame(
        [
            (1, "2022-09-09 20:00:00", "C", "A", 10.0),
            (11, "2022-09-10 08:00:00", "A", "B", 100.0),
        ]
    )
    path = tmp_path / "transactions.parquet"
    raw.to_parquet(path, index=False)
    monkeypatch.setenv("AML_TRANSACTIONS_PATH", str(path))
    clear_network_cache()
    first = build_network_intelligence(11, "72h", path)
    second = build_network_intelligence(11, "72h", path)
    other = build_network_intelligence(11, "6h", path)
    assert first["cached"] is False
    assert second["cached"] is True
    assert other["cached"] is False
    assert other["lookback"] == "6h"
    assert first["graph"]["lookback"] == "72h"
