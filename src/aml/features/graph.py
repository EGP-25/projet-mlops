"""Features de graphe sur instantanés journaliers, sans fuite intra-journalière."""

from __future__ import annotations

from collections import defaultdict

import networkx as nx
import numpy as np
import pandas as pd

from aml.config import load_params

GRAPH_COLUMNS = (
    "src_g_out_deg",
    "src_g_in_deg",
    "src_g_out_flow",
    "src_g_in_flow",
    "src_g_in_cycle",
    "src_g_n_cycles",
    "dst_g_out_deg",
    "dst_g_in_deg",
    "dst_g_out_flow",
    "dst_g_in_flow",
    "dst_g_in_cycle",
    "dst_g_n_cycles",
    "pair_seen_before",
)


def _cycle_stats_networkx(graph: nx.DiGraph, max_len: int) -> tuple[set[str], dict[str, int]]:
    members: set[str] = set()
    counts: dict[str, int] = defaultdict(int)
    try:
        cycles = nx.simple_cycles(graph, length_bound=max_len)
    except TypeError:
        cycles = (cycle for cycle in nx.simple_cycles(graph) if len(cycle) <= max_len)
    for cycle in cycles:
        if len(cycle) < 2:
            continue
        for node in cycle:
            members.add(str(node))
            counts[str(node)] += 1
    return members, counts


def _cycle_stats_adjacency(edges: set[tuple[str, str]], max_len: int) -> tuple[set[str], dict[str, int]]:
    succ: dict[str, set[str]] = defaultdict(set)
    for src, dst in edges:
        if src != dst:
            succ[src].add(dst)
    members: set[str] = set()
    counts: dict[str, int] = defaultdict(int)
    seen_pairs: set[tuple[str, str]] = set()
    for src, targets in succ.items():
        for dst in targets:
            if src < dst and src in succ.get(dst, set()):
                pair = (src, dst)
                if pair in seen_pairs:
                    continue
                seen_pairs.add(pair)
                members.add(src)
                members.add(dst)
                counts[src] += 1
                counts[dst] += 1
    if max_len >= 3:
        seen_triples: set[tuple[str, str, str]] = set()
        for start, targets in succ.items():
            if len(targets) == 0:
                continue
            for mid in targets:
                for end in succ.get(mid, set()):
                    if end == start or start not in succ.get(end, set()):
                        continue
                    triple = tuple(sorted((start, mid, end)))
                    if triple in seen_triples:
                        continue
                    seen_triples.add(triple)
                    for node in (start, mid, end):
                        members.add(node)
                        counts[node] += 1
    return members, counts


def add_graph_features(frame: pd.DataFrame, graph_mode: str | None = None) -> pd.DataFrame:
    """Attache les features de graphe du jour D, calculées sur [D - fenêtre, D[."""
    params = load_params()["features"]
    window = pd.Timedelta(params["graph_window"])
    max_len = int(params["cycle_max_len"])
    mode = graph_mode or params.get("graph_mode", "adjacency")
    out = frame.copy()
    ts = pd.to_datetime(out["ts"])
    days = ts.dt.floor("D")
    for col in GRAPH_COLUMNS:
        out[col] = 0.0

    src_acc = out["src_account"].astype("string")
    dst_acc = out["dst_account"].astype("string")
    unique_days = sorted(days.unique())

    for day in unique_days:
        start = day - window
        mask_hist = (ts >= start) & (ts < day)
        day_mask = days == day
        if not bool(mask_hist.any()) or not bool(day_mask.any()):
            continue
        hist = out.loc[mask_hist, ["src_account", "dst_account", "amount_paid"]]
        edges: set[tuple[str, str]] = set()
        out_deg: dict[str, set[str]] = defaultdict(set)
        in_deg: dict[str, set[str]] = defaultdict(set)
        out_flow: dict[str, float] = defaultdict(float)
        in_flow: dict[str, float] = defaultdict(float)
        for src, dst, amount in hist.itertuples(index=False):
            source = str(src)
            target = str(dst)
            edges.add((source, target))
            out_deg[source].add(target)
            in_deg[target].add(source)
            out_flow[source] += float(amount)
            in_flow[target] += float(amount)
        if mode == "networkx":
            graph = nx.DiGraph()
            graph.add_edges_from(edges)
            members, counts = _cycle_stats_networkx(graph, max_len)
        else:
            members, counts = _cycle_stats_adjacency(edges, max_len)

        out_deg_n = {key: float(len(val)) for key, val in out_deg.items()}
        in_deg_n = {key: float(len(val)) for key, val in in_deg.items()}
        cycle_flag = {key: 1.0 for key in members}
        cycle_n = {key: float(val) for key, val in counts.items()}
        day_src = src_acc.loc[day_mask].astype(str)
        day_dst = dst_acc.loc[day_mask].astype(str)
        out.loc[day_mask, "src_g_out_deg"] = day_src.map(out_deg_n).fillna(0.0).to_numpy()
        out.loc[day_mask, "src_g_in_deg"] = day_src.map(in_deg_n).fillna(0.0).to_numpy()
        out.loc[day_mask, "src_g_out_flow"] = day_src.map(out_flow).fillna(0.0).to_numpy()
        out.loc[day_mask, "src_g_in_flow"] = day_src.map(in_flow).fillna(0.0).to_numpy()
        out.loc[day_mask, "src_g_in_cycle"] = day_src.map(cycle_flag).fillna(0.0).to_numpy()
        out.loc[day_mask, "src_g_n_cycles"] = day_src.map(cycle_n).fillna(0.0).to_numpy()
        out.loc[day_mask, "dst_g_out_deg"] = day_dst.map(out_deg_n).fillna(0.0).to_numpy()
        out.loc[day_mask, "dst_g_in_deg"] = day_dst.map(in_deg_n).fillna(0.0).to_numpy()
        out.loc[day_mask, "dst_g_out_flow"] = day_dst.map(out_flow).fillna(0.0).to_numpy()
        out.loc[day_mask, "dst_g_in_flow"] = day_dst.map(in_flow).fillna(0.0).to_numpy()
        out.loc[day_mask, "dst_g_in_cycle"] = day_dst.map(cycle_flag).fillna(0.0).to_numpy()
        out.loc[day_mask, "dst_g_n_cycles"] = day_dst.map(cycle_n).fillna(0.0).to_numpy()
        pairs = list(zip(day_src.tolist(), day_dst.tolist(), strict=True))
        out.loc[day_mask, "pair_seen_before"] = np.array(
            [1.0 if pair in edges else 0.0 for pair in pairs],
            dtype="float64",
        )
    return out
