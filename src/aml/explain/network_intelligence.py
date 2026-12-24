"""Analyses réseau locales d'une alerte, bornées à l'instant T et au voisinage plafonné."""

from __future__ import annotations

import json
import time
from collections import OrderedDict
from threading import Lock

import networkx as nx
import pandas as pd

from aml.config import load_params
from aml.explain.neighborhood import (
    clear_neighborhood_cache,
    load_transfer,
    load_window,
    neighborhood_for_tx,
    normalize_lookback,
    prepare_transfers,
    reconstruct_temporal_cycle,
    transactions_path,
)

DISCLAIMER = (
    "Ces structures décrivent le voisinage observé jusqu'à l'instant de l'alerte. "
    "Elles ne constituent pas une preuve de blanchiment. "
    "network_score_experimental est distinct de risk_score et de raw_score, "
    "n'est pas une probabilité, et ne modifie pas le classement officiel."
)

_CACHE: OrderedDict[tuple[str, int, str, str, str], dict] = OrderedDict()
_CACHE_LOCK = Lock()
_CACHE_SIZE = 64


def _pattern_params() -> dict:
    investigation = load_params()["investigation"]
    return {
        "fan_min": int(investigation.get("fan_min_counterparties", 3)),
        "rapid_hours": float(investigation.get("rapid_movement_hours", 24)),
        "rapid_ratio": float(investigation.get("rapid_movement_ratio", 0.5)),
        "community_seed": int(investigation.get("community_seed", 42)),
        "max_cycles": int(investigation.get("max_cycles", 8)),
        "cycle_max_len": int(load_params()["features"]["cycle_max_len"]),
    }


def _cache_get(key: tuple[str, int, str, str, str]) -> dict | None:
    with _CACHE_LOCK:
        payload = _CACHE.get(key)
        if payload is None:
            return None
        _CACHE.move_to_end(key)
        cloned = json.loads(json.dumps(payload))
        cloned["cached"] = True
        return cloned


def _cache_put(key: tuple[str, int, str, str, str], payload: dict) -> None:
    with _CACHE_LOCK:
        _CACHE[key] = json.loads(json.dumps(payload))
        _CACHE.move_to_end(key)
        while len(_CACHE) > _CACHE_SIZE:
            _CACHE.popitem(last=False)


def clear_network_cache() -> None:
    """Vide le cache d'analyse réseau et le cache de voisinage."""
    with _CACHE_LOCK:
        _CACHE.clear()
    clear_neighborhood_cache()


def _tx_payload(row: pd.Series) -> dict:
    return {
        "tx_id": int(row["tx_id"]),
        "ts": pd.Timestamp(row["ts"]).isoformat(),
        "src_account": str(row["src_account"]),
        "dst_account": str(row["dst_account"]),
        "amount_paid": float(row["amount_paid"]),
    }


def _local_frame(window: pd.DataFrame, accounts: set[str], moment: pd.Timestamp) -> pd.DataFrame:
    local = prepare_transfers(window)
    local = local.loc[local["ts"] <= moment]
    if local.empty:
        return local
    return local.loc[
        local["src_account"].astype(str).isin(accounts) & local["dst_account"].astype(str).isin(accounts)
    ].copy()


def _digraph(graph_payload: dict) -> nx.DiGraph:
    graph = nx.DiGraph()
    for node in graph_payload.get("nodes", []):
        graph.add_node(str(node["account_id"]))
    for edge in graph_payload.get("edges", []):
        source = str(edge["src_account"])
        target = str(edge["dst_account"])
        if source == target:
            continue
        graph.add_edge(source, target, amount=float(edge.get("amount_paid") or 0.0))
    return graph


def detailed_cycles(graph_payload: dict, local: pd.DataFrame) -> list[dict]:
    """Reconstruit les cycles du voisinage à partir des transactions réelles."""
    settings = _pattern_params()
    graph = nx.DiGraph()
    graph.add_nodes_from(str(node["account_id"]) for node in graph_payload.get("nodes", []))
    graph.add_edges_from(
        (str(edge["src_account"]), str(edge["dst_account"]))
        for edge in graph_payload.get("edges", [])
        if str(edge["src_account"]) != str(edge["dst_account"])
    )
    src = str(graph_payload.get("src_account"))
    dst = str(graph_payload.get("dst_account"))
    details = []
    try:
        found = nx.simple_cycles(graph, length_bound=int(settings["cycle_max_len"]))
    except TypeError:
        found = (cycle for cycle in nx.simple_cycles(graph) if len(cycle) <= int(settings["cycle_max_len"]))
    for cycle in found:
        if len(cycle) < 2:
            continue
        if src not in cycle and dst not in cycle:
            continue
        reconstructed = reconstruct_temporal_cycle(cycle, local)
        if reconstructed is None:
            continue
        details.append(reconstructed)
        if len(details) >= int(settings["max_cycles"]):
            break
    return details


def community_analysis(graph: nx.DiGraph) -> list[dict]:
    """Communautés Louvain sur le voisinage local uniquement."""
    if graph.number_of_nodes() == 0:
        return []
    undirected = nx.Graph()
    undirected.add_nodes_from(graph.nodes())
    for source, target, data in graph.edges(data=True):
        amount = float(data.get("amount") or 0.0)
        if undirected.has_edge(source, target):
            undirected[source][target]["weight"] += amount
        else:
            undirected.add_edge(source, target, weight=amount)
    seed = _pattern_params()["community_seed"]
    if undirected.number_of_edges() == 0:
        groups = [{node} for node in sorted(undirected.nodes())]
    else:
        groups = nx.community.louvain_communities(undirected, weight="weight", seed=seed)
    communities = []
    for index, members in enumerate(groups, start=1):
        accounts = sorted(str(item) for item in members)
        internal = [
            (source, target, data)
            for source, target, data in graph.edges(data=True)
            if source in members and target in members
        ]
        weighted = {
            account: float(
                sum(data.get("amount") or 0.0 for _, _, data in graph.in_edges(account, data=True))
                + sum(data.get("amount") or 0.0 for _, _, data in graph.out_edges(account, data=True))
            )
            for account in accounts
        }
        central = sorted(accounts, key=lambda account: (-weighted[account], account))[:3]
        communities.append(
            {
                "community_id": index,
                "size": len(accounts),
                "accounts": accounts,
                "n_transactions_internal_edges": len(internal),
                "volume": float(sum(float(data.get("amount") or 0.0) for _, _, data in internal)),
                "central_accounts": central,
            }
        )
    communities.sort(key=lambda item: (-item["size"], item["community_id"]))
    return communities


def centrality_analysis(graph: nx.DiGraph) -> dict:
    """Centralités calculées uniquement sur le voisinage plafonné."""
    if graph.number_of_nodes() == 0:
        return {"degree": {}, "betweenness": {}, "pagerank": {}}
    degree = {str(node): float(value) for node, value in nx.degree_centrality(graph).items()}
    betweenness = {str(node): float(value) for node, value in nx.betweenness_centrality(graph).items()}
    try:
        pagerank = {str(node): float(value) for node, value in nx.pagerank(graph).items()}
    except Exception:
        pagerank = {str(node): 0.0 for node in graph.nodes()}
    return {"degree": degree, "betweenness": betweenness, "pagerank": pagerank}


def flow_analysis(local: pd.DataFrame, accounts: list[str]) -> list[dict]:
    """Flux, concentration et délai de redistribution, bornés à la fenêtre locale."""
    rows = []
    for account in accounts:
        incoming = local.loc[local["dst_account"].astype(str) == account] if not local.empty else local
        outgoing = local.loc[local["src_account"].astype(str) == account] if not local.empty else local
        in_amount = float(incoming["amount_paid"].sum()) if not incoming.empty else 0.0
        out_amount = float(outgoing["amount_paid"].sum()) if not outgoing.empty else 0.0
        sources = incoming["src_account"].astype(str) if not incoming.empty else pd.Series(dtype="string")
        targets = outgoing["dst_account"].astype(str) if not outgoing.empty else pd.Series(dtype="string")
        top_in_share = None
        if in_amount > 0 and not incoming.empty:
            top_in_share = float(incoming.groupby("src_account")["amount_paid"].sum().max() / in_amount)
        top_out_share = None
        if out_amount > 0 and not outgoing.empty:
            top_out_share = float(outgoing.groupby("dst_account")["amount_paid"].sum().max() / out_amount)
        delays = []
        if not incoming.empty and not outgoing.empty:
            out_sorted = outgoing.sort_values(["ts", "tx_id"], kind="mergesort")
            for received in incoming.itertuples(index=False):
                later = out_sorted.loc[out_sorted["ts"] >= received.ts]
                if later.empty:
                    continue
                delay = (pd.Timestamp(later.iloc[0]["ts"]) - pd.Timestamp(received.ts)).total_seconds()
                delays.append(float(delay))
        rows.append(
            {
                "account_id": account,
                "in_amount": in_amount,
                "out_amount": out_amount,
                "in_minus_out": in_amount - out_amount,
                "n_in": int(len(incoming)),
                "n_out": int(len(outgoing)),
                "n_sources": int(sources.nunique()) if not incoming.empty else 0,
                "n_destinations": int(targets.nunique()) if not outgoing.empty else 0,
                "top_source_share": top_in_share,
                "top_destination_share": top_out_share,
                "median_redistribution_seconds": None if not delays else float(pd.Series(delays).median()),
            }
        )
    return rows


def _fan_patterns(local: pd.DataFrame, account: str, fan_min: int) -> list[dict]:
    patterns = []
    incoming = local.loc[
        (local["dst_account"].astype(str) == account) & (local["src_account"].astype(str) != account)
    ]
    sources = sorted(incoming["src_account"].astype(str).unique()) if not incoming.empty else []
    if len(sources) >= fan_min:
        patterns.append(
            {
                "pattern": "fan-in",
                "accounts": [account, *sources],
                "transactions": [_tx_payload(row) for _, row in incoming.iterrows()],
            }
        )
    outgoing = local.loc[
        (local["src_account"].astype(str) == account) & (local["dst_account"].astype(str) != account)
    ]
    targets = sorted(outgoing["dst_account"].astype(str).unique()) if not outgoing.empty else []
    if len(targets) >= fan_min:
        patterns.append(
            {
                "pattern": "fan-out",
                "accounts": [account, *targets],
                "transactions": [_tx_payload(row) for _, row in outgoing.iterrows()],
            }
        )
    return patterns


def _layering_patterns(graph: nx.DiGraph, local: pd.DataFrame, seeds: set[str]) -> list[dict]:
    patterns = []
    simple = nx.DiGraph()
    simple.add_nodes_from(graph.nodes())
    simple.add_edges_from((source, target) for source, target in graph.edges() if source != target)
    seen: set[tuple[str, ...]] = set()
    for start in simple.nodes():
        for end in simple.nodes():
            if start == end:
                continue
            try:
                paths = nx.all_simple_paths(simple, start, end, cutoff=3)
            except (nx.NetworkXNoPath, nx.NodeNotFound):
                continue
            for path in paths:
                if len(path) < 3:
                    continue
                if seeds.isdisjoint(path):
                    continue
                key = tuple(path)
                if key in seen:
                    continue
                reconstructed = reconstruct_temporal_cycle(path, local) if path[0] == path[-1] else None
                hops = []
                min_ts = None
                valid = True
                for source, target in zip(path[:-1], path[1:], strict=True):
                    part = local.loc[
                        (local["src_account"].astype(str) == source) & (local["dst_account"].astype(str) == target)
                    ]
                    if min_ts is not None:
                        part = part.loc[part["ts"] >= min_ts]
                    if part.empty:
                        valid = False
                        break
                    row = part.sort_values(["ts", "tx_id"], kind="mergesort").iloc[0]
                    hops.append(_tx_payload(row))
                    min_ts = pd.Timestamp(row["ts"])
                if not valid or reconstructed is not None:
                    continue
                seen.add(key)
                patterns.append({"pattern": "layering", "accounts": list(path), "transactions": hops})
                if len(patterns) >= 8:
                    return patterns
    return patterns


def _rapid_patterns(local: pd.DataFrame, account: str, hours: float, ratio: float) -> list[dict]:
    patterns = []
    incoming = local.loc[local["dst_account"].astype(str) == account].sort_values(["ts", "tx_id"], kind="mergesort")
    incoming = incoming.loc[incoming["src_account"].astype(str) != account]
    outgoing = local.loc[
        (local["src_account"].astype(str) == account) & (local["dst_account"].astype(str) != account)
    ].sort_values(["ts", "tx_id"], kind="mergesort")
    limit = pd.Timedelta(hours=hours)
    for received in incoming.itertuples(index=False):
        later = outgoing.loc[
            (outgoing["ts"] >= received.ts)
            & (outgoing["ts"] <= pd.Timestamp(received.ts) + limit)
            & (outgoing["amount_paid"] >= float(received.amount_paid) * ratio)
        ]
        if later.empty:
            continue
        sent = later.iloc[0]
        patterns.append(
            {
                "pattern": "rapid-movement",
                "accounts": [str(received.src_account), account, str(sent["dst_account"])],
                "transactions": [
                    {
                        "tx_id": int(received.tx_id),
                        "ts": pd.Timestamp(received.ts).isoformat(),
                        "src_account": str(received.src_account),
                        "dst_account": account,
                        "amount_paid": float(received.amount_paid),
                    },
                    {
                        "tx_id": int(sent["tx_id"]),
                        "ts": pd.Timestamp(sent["ts"]).isoformat(),
                        "src_account": account,
                        "dst_account": str(sent["dst_account"]),
                        "amount_paid": float(sent["amount_paid"]),
                    },
                ],
            }
        )
        if len(patterns) >= 8:
            break
    return patterns


def detect_patterns(graph_payload: dict, graph: nx.DiGraph, local: pd.DataFrame, cycles: list[dict]) -> list[dict]:
    settings = _pattern_params()
    src = str(graph_payload.get("src_account"))
    dst = str(graph_payload.get("dst_account"))
    patterns: list[dict] = []
    for account in (src, dst):
        patterns.extend(_fan_patterns(local, account, settings["fan_min"]))
        patterns.extend(_rapid_patterns(local, account, settings["rapid_hours"], settings["rapid_ratio"]))
    patterns.extend(_layering_patterns(graph, local, {src, dst}))
    for cycle in cycles:
        patterns.append(
            {
                "pattern": "circular-flow",
                "accounts": cycle["accounts"],
                "transactions": cycle["transactions"],
            }
        )
    return patterns


def experimental_network_score(
    graph_payload: dict,
    cycles: list[dict],
    communities: list[dict],
    centrality: dict,
    patterns: list[dict],
) -> dict:
    """Indicateur expérimental, distinct des scores du modèle."""
    src = str(graph_payload.get("src_account"))
    dst = str(graph_payload.get("dst_account"))
    seeds = {src, dst}
    cycle_hit = any(seeds.intersection(cycle["accounts"]) for cycle in cycles)
    fan_hit = any(
        item["pattern"] in {"fan-in", "fan-out"} and seeds.intersection(item["accounts"]) for item in patterns
    )
    rapid_hit = any(item["pattern"] == "rapid-movement" and src in item["accounts"] for item in patterns)
    layer_hit = any(item["pattern"] == "layering" and seeds.intersection(item["accounts"]) for item in patterns)
    betweenness = centrality.get("betweenness") or {}
    median = 0.0
    if betweenness:
        median = float(pd.Series(list(betweenness.values())).median())
    between_hit = float(betweenness.get(src, 0.0)) > median
    community_hit = any(item["size"] >= 4 and src in item["accounts"] for item in communities)
    criteria = [
        {
            "criterion": "cycle_temporel",
            "label": "Cycle temporel impliquant l'émetteur ou le bénéficiaire",
            "max_points": 25,
            "points": 25 if cycle_hit else 0,
            "evidence": [cycle["transactions"] for cycle in cycles if seeds.intersection(cycle["accounts"])],
        },
        {
            "criterion": "fan",
            "label": "Fan-in ou fan-out sur l'émetteur ou le bénéficiaire",
            "max_points": 20,
            "points": 20 if fan_hit else 0,
            "evidence": [item["transactions"] for item in patterns if item["pattern"] in {"fan-in", "fan-out"}],
        },
        {
            "criterion": "rapid_movement",
            "label": "Réception puis redistribution rapide sur l'émetteur",
            "max_points": 20,
            "points": 20 if rapid_hit else 0,
            "evidence": [item["transactions"] for item in patterns if item["pattern"] == "rapid-movement"],
        },
        {
            "criterion": "layering",
            "label": "Chemin de transferts successifs impliquant l'alerte",
            "max_points": 15,
            "points": 15 if layer_hit else 0,
            "evidence": [item["transactions"] for item in patterns if item["pattern"] == "layering"],
        },
        {
            "criterion": "betweenness",
            "label": "Betweenness locale de l'émetteur au-dessus de la médiane du voisinage",
            "max_points": 10,
            "points": 10 if between_hit else 0,
            "evidence": [{"account_id": src, "betweenness": float(betweenness.get(src, 0.0)), "median": median}],
        },
        {
            "criterion": "community",
            "label": "Communauté locale d'au moins 4 comptes contenant l'émetteur",
            "max_points": 10,
            "points": 10 if community_hit else 0,
            "evidence": [item for item in communities if src in item["accounts"]],
        },
    ]
    score = min(100, sum(int(item["points"]) for item in criteria))
    return {
        "name": "network_score_experimental",
        "value": score,
        "max_value": 100,
        "method": (
            "Somme plafonnée à 100 de critères binaires calculés sur le voisinage local. "
            "Ce n'est ni risk_score, ni raw_score, ni une probabilité."
        ),
        "criteria": criteria,
        "modifies_official_ranking": False,
    }


def build_network_intelligence(tx_id: int, lookback: str | None = None, path=None) -> dict:
    """Assemble l'analyse réseau d'une transaction, avec cache par jeu, tx et fenêtre."""
    source = path or transactions_path()
    lookback_value = normalize_lookback(lookback)
    transfer = load_transfer(source, int(tx_id))
    if transfer is None:
        raise KeyError("Transaction introuvable dans le jeu de virements.")
    moment = pd.Timestamp(transfer["ts"])
    key = (str(source), int(tx_id), lookback_value, moment.isoformat(), "investigation")
    cached = _cache_get(key)
    if cached is not None:
        return cached

    started = time.perf_counter()
    graph_payload = neighborhood_for_tx(int(tx_id), source, lookback_value)
    start = moment - pd.Timedelta(lookback_value)
    window = load_window(source, start, moment)
    if not window.empty:
        future = window.loc[pd.to_datetime(window["ts"]) > moment]
        if not future.empty:
            raise RuntimeError("La fenêtre réseau contient une transaction postérieure à T.")
    accounts = {str(node["account_id"]) for node in graph_payload.get("nodes", [])}
    local = _local_frame(window, accounts, moment)
    graph = _digraph(graph_payload)
    cycles = detailed_cycles(graph_payload, local)
    communities = community_analysis(graph)
    centrality = centrality_analysis(graph)
    flows = flow_analysis(local, sorted(accounts))
    patterns = detect_patterns(graph_payload, graph, local, cycles)
    indicator = experimental_network_score(graph_payload, cycles, communities, centrality, patterns)
    elapsed_ms = (time.perf_counter() - started) * 1000.0
    payload = {
        "tx_id": int(tx_id),
        "cached": False,
        "lookback": lookback_value,
        "temporal_bound": graph_payload.get("temporal_bound"),
        "graph": graph_payload,
        "cycles": cycles,
        "communities": communities,
        "centrality": centrality,
        "flows": flows,
        "patterns": patterns,
        "network_score_experimental": indicator,
        "disclaimer": DISCLAIMER,
        "compute_ms": round(elapsed_ms, 3),
        "n_local_transactions": int(len(local)),
    }
    _cache_put(key, payload)
    return payload
