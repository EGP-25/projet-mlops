"""Voisinage d'une alerte sur les virements déjà connus au moment du score."""

from __future__ import annotations

import json
import os
from functools import lru_cache
from pathlib import Path

import networkx as nx
import pandas as pd
import pyarrow.dataset as ds

from aml.config import load_params
from aml.paths import ROOT

TRANSFER_COLUMNS = ["tx_id", "ts", "src_account", "dst_account", "amount_paid"]
ALLOWED_LOOKBACKS = ("6h", "24h", "72h")


def transactions_path() -> Path:
    """Chemin du jeu de virements. L'environnement peut le remplacer pour les tests."""
    override = os.environ.get("AML_TRANSACTIONS_PATH", "").strip()
    if override:
        return Path(override)
    relative = load_params()["investigation"]["transactions_path"]
    return ROOT / relative


def _investigation_params() -> dict:
    params = load_params()
    investigation = params["investigation"]
    return {
        "lookback": params["features"]["graph_window"],
        "hop_limit": int(investigation["hop_limit"]),
        "max_nodes": int(investigation["max_nodes"]),
        "max_edges": int(investigation["max_edges"]),
        "max_cycles": int(investigation["max_cycles"]),
        "cycle_max_len": int(params["features"]["cycle_max_len"]),
    }


def normalize_lookback(value: str | None) -> str:
    """N'accepte qu'une fenêtre d'enquête connue. La borne haute reste T."""
    default = str(load_params()["features"]["graph_window"])
    if value is None or str(value).strip() == "":
        return default
    lookback = str(value).strip()
    if lookback not in ALLOWED_LOOKBACKS:
        raise ValueError("Fenêtre d'enquête invalide. Valeurs acceptées : 6h, 24h, 72h.")
    return lookback


def prepare_transfers(frame: pd.DataFrame) -> pd.DataFrame:
    """Nettoie les virements avant construction du graphe, sans lire de label."""
    if frame is None or frame.empty:
        return pd.DataFrame(columns=TRANSFER_COLUMNS)
    window = frame.copy()
    for column in TRANSFER_COLUMNS:
        if column not in window.columns:
            window[column] = pd.NA
    window["ts"] = pd.to_datetime(window["ts"], errors="coerce")
    window["src_account"] = window["src_account"].astype("string")
    window["dst_account"] = window["dst_account"].astype("string")
    window["amount_paid"] = pd.to_numeric(window["amount_paid"], errors="coerce")
    window["tx_id"] = pd.to_numeric(window["tx_id"], errors="coerce")
    window = window.dropna(subset=["ts", "src_account", "dst_account", "amount_paid", "tx_id"])
    window = window.loc[window["amount_paid"] >= 0]
    window = window.sort_values(["ts", "tx_id"], kind="mergesort")
    window = window.drop_duplicates(subset=["tx_id"], keep="first")
    window["tx_id"] = window["tx_id"].astype("int64")
    return window.reset_index(drop=True)


def load_transfer(path: Path, tx_id: int) -> dict | None:
    """Lit le virement scoré, ou None s'il est absent."""
    dataset = ds.dataset(path, format="parquet")
    table = dataset.to_table(columns=TRANSFER_COLUMNS, filter=ds.field("tx_id") == int(tx_id))
    frame = prepare_transfers(table.to_pandas())
    if frame.empty:
        return None
    row = frame.iloc[0]
    if pd.isna(row["ts"]):
        return None
    return {
        "tx_id": int(row["tx_id"]),
        "ts": pd.Timestamp(row["ts"]),
        "src_account": str(row["src_account"]),
        "dst_account": str(row["dst_account"]),
        "amount_paid": float(row["amount_paid"]),
    }


@lru_cache(maxsize=4)
def _window_frame(path: str, start_iso: str, end_iso: str) -> pd.DataFrame:
    """Charge la fenêtre utile. Le cache évite de relire le parquet à chaque alerte du même jour."""
    dataset = ds.dataset(path, format="parquet")
    start = pd.Timestamp(start_iso).to_pydatetime()
    end = pd.Timestamp(end_iso).to_pydatetime()
    table = dataset.to_table(
        columns=TRANSFER_COLUMNS,
        filter=(ds.field("ts") >= start) & (ds.field("ts") <= end),
    )
    frame = table.to_pandas()
    frame["ts"] = pd.to_datetime(frame["ts"])
    frame["src_account"] = frame["src_account"].astype("string")
    frame["dst_account"] = frame["dst_account"].astype("string")
    return frame


def load_window(path: Path, start: pd.Timestamp, end: pd.Timestamp) -> pd.DataFrame:
    """Renvoie les virements de [start, end], bornes incluses, après nettoyage."""
    frame = _window_frame(str(path), pd.Timestamp(start).isoformat(), pd.Timestamp(end).isoformat()).copy()
    cleaned = prepare_transfers(frame)
    if cleaned.empty:
        return cleaned
    bounded = cleaned.loc[(cleaned["ts"] >= pd.Timestamp(start)) & (cleaned["ts"] <= pd.Timestamp(end))]
    return bounded.reset_index(drop=True)


def build_neighborhood(
    transactions: pd.DataFrame,
    transfer: dict,
    *,
    lookback: str,
    hop_limit: int,
    max_nodes: int,
    max_edges: int,
    max_cycles: int,
    cycle_max_len: int,
) -> dict:
    """Construit le voisinage causal autour du virement scoré."""
    moment = pd.Timestamp(transfer["ts"])
    start = moment - pd.Timedelta(lookback)
    window = prepare_transfers(transactions)
    window = window.loc[(window["ts"] >= start) & (window["ts"] <= moment)]

    src = str(transfer["src_account"])
    dst = str(transfer["dst_account"])
    seeds = {src, dst}
    visited = set(seeds)
    frontier = set(seeds)
    for _ in range(int(hop_limit)):
        if not frontier or window.empty:
            break
        touched = window.loc[window["src_account"].isin(frontier) | window["dst_account"].isin(frontier)]
        nxt = set(touched["src_account"].astype(str)) | set(touched["dst_account"].astype(str))
        nxt -= visited
        visited.update(nxt)
        frontier = nxt

    truncated = False
    if len(visited) > int(max_nodes):
        truncated = True
        touch = window.loc[
            (window["src_account"].isin(seeds) & window["dst_account"].isin(visited))
            | (window["dst_account"].isin(seeds) & window["src_account"].isin(visited))
        ]
        scores: dict[str, float] = {account: 0.0 for account in visited - seeds}
        for row in touch.itertuples(index=False):
            source = str(row.src_account)
            target = str(row.dst_account)
            amount = float(row.amount_paid)
            if source in scores and target in seeds:
                scores[source] += amount
            if target in scores and source in seeds:
                scores[target] += amount
        ranked = sorted(scores, key=lambda node: (-scores[node], node))
        visited = set(seeds) | set(ranked[: max(0, int(max_nodes) - len(seeds))])

    local = window.loc[window["src_account"].isin(visited) & window["dst_account"].isin(visited)].sort_values(
        ["src_account", "dst_account", "ts", "tx_id"]
    )
    graph = nx.DiGraph()
    graph.add_nodes_from(visited)
    edges = []
    if not local.empty:
        grouped = local.groupby(["src_account", "dst_account"], sort=False)
        samples = grouped.head(3).groupby(["src_account", "dst_account"], sort=False)["tx_id"].apply(
            lambda values: [int(item) for item in values]
        )
        for (source, target), part in grouped:
            source_id = str(source)
            target_id = str(target)
            graph.add_edge(source_id, target_id, amount=float(part["amount_paid"].sum()))
            dated = [
                {
                    "tx_id": int(row.tx_id),
                    "ts": pd.Timestamp(row.ts).isoformat(),
                    "amount_paid": float(row.amount_paid),
                }
                for row in part.head(8).itertuples(index=False)
            ]
            edges.append(
                {
                    "src_account": source_id,
                    "dst_account": target_id,
                    "n_transfers": int(len(part)),
                    "amount_paid": float(part["amount_paid"].sum()),
                    "tx_ids": list(samples.loc[(source, target)]),
                    "transfers": dated,
                    "first_ts": pd.Timestamp(part["ts"].iloc[0]).isoformat(),
                    "last_ts": pd.Timestamp(part["ts"].iloc[-1]).isoformat(),
                    "alert_edge": source_id == src and target_id == dst,
                    "self_transfer": source_id == target_id,
                }
            )
    edges.sort(
        key=lambda item: (not item["alert_edge"], -item["amount_paid"], item["src_account"], item["dst_account"])
    )
    if len(edges) > int(max_edges):
        truncated = True
        alert_edges = [item for item in edges if item["alert_edge"]]
        other_edges = [item for item in edges if not item["alert_edge"]]
        room = max(0, int(max_edges) - len(alert_edges))
        edges = alert_edges + other_edges[:room]

    cycle_graph = nx.DiGraph()
    cycle_graph.add_nodes_from(visited)
    cycle_graph.add_edges_from((source, target) for source, target in graph.edges() if source != target)
    cycles: list[list[str]] = []
    try:
        found = nx.simple_cycles(cycle_graph, length_bound=int(cycle_max_len))
    except TypeError:
        found = (cycle for cycle in nx.simple_cycles(cycle_graph) if len(cycle) <= int(cycle_max_len))
    for cycle in found:
        if len(cycle) < 2:
            continue
        if src not in cycle and dst not in cycle:
            continue
        reconstructed = reconstruct_temporal_cycle(cycle, local)
        if reconstructed is None:
            continue
        cycles.append(list(reconstructed["accounts"]))
        if len(cycles) >= int(max_cycles):
            truncated = True
            break
    cycle_members = {node for cycle in cycles for node in cycle}

    nodes = []
    for account in sorted(visited):
        if account == src and account == dst:
            role = "src"
        elif account == src:
            role = "src"
        elif account == dst:
            role = "dst"
        else:
            role = "peer"
        nodes.append({"account_id": account, "role": role, "in_cycle": account in cycle_members})

    return {
        "tx_id": int(transfer["tx_id"]),
        "src_account": src,
        "dst_account": dst,
        "amount_paid": float(transfer["amount_paid"]),
        "ts": moment.isoformat(),
        "window_start": start.isoformat(),
        "window_end": moment.isoformat(),
        "lookback": str(lookback),
        "hop_limit": int(hop_limit),
        "nodes": nodes,
        "edges": edges,
        "cycles": cycles,
        "truncated": truncated,
        "temporal_bound": {
            "start": start.isoformat(),
            "end": moment.isoformat(),
            "end_inclusive": True,
            "future_excluded": True,
        },
    }


def _reconstruct_ordered_cycle(nodes: list[str], local: pd.DataFrame) -> dict | None:
    """Suit un ordre de comptes et retient le premier virement réel compatible dans le temps."""
    hops = list(zip(nodes, [*nodes[1:], nodes[0]], strict=True))
    chosen: list[dict] = []
    min_ts = None
    for source, target in hops:
        if source == target:
            return None
        part = local.loc[(local["src_account"].astype(str) == source) & (local["dst_account"].astype(str) == target)]
        part = part.loc[part["src_account"].astype(str) != part["dst_account"].astype(str)]
        if min_ts is not None:
            part = part.loc[part["ts"] >= min_ts]
        if part.empty:
            return None
        row = part.sort_values(["ts", "tx_id"], kind="mergesort").iloc[0]
        chosen.append(
            {
                "tx_id": int(row["tx_id"]),
                "ts": pd.Timestamp(row["ts"]).isoformat(),
                "src_account": source,
                "dst_account": target,
                "amount_paid": float(row["amount_paid"]),
            }
        )
        min_ts = pd.Timestamp(row["ts"])
    first_ts = pd.Timestamp(chosen[0]["ts"])
    last_ts = pd.Timestamp(chosen[-1]["ts"])
    return {
        "accounts": [*nodes, nodes[0]],
        "transactions": chosen,
        "started_at": first_ts.isoformat(),
        "ended_at": last_ts.isoformat(),
        "duration_seconds": float((last_ts - first_ts).total_seconds()),
        "amount_initial": float(chosen[0]["amount_paid"]),
        "amount_returned": float(chosen[-1]["amount_paid"]),
    }


def reconstruct_temporal_cycle(cycle: list[str], local: pd.DataFrame) -> dict | None:
    """Reconstruit un cycle à partir de virements réels, dans l'ordre du temps.

    NetworkX ne garantit pas que le premier compte renvoyé soit le début temporel.
    Toutes les rotations sont donc essayées. Les self-transfers sont exclus.
    """
    nodes = [str(item) for item in cycle]
    if nodes and nodes[0] == nodes[-1]:
        nodes = nodes[:-1]
    if len(nodes) < 2 or len(set(nodes)) != len(nodes):
        return None
    if any(nodes[index] == nodes[(index + 1) % len(nodes)] for index in range(len(nodes))):
        return None
    for index in range(len(nodes)):
        rotated = nodes[index:] + nodes[:index]
        found = _reconstruct_ordered_cycle(rotated, local)
        if found is not None:
            return found
    return None


@lru_cache(maxsize=32)
def _neighborhood_cached(path: str, tx_id: int, lookback: str) -> dict:
    source = Path(path)
    transfer = load_transfer(source, tx_id)
    if transfer is None:
        raise KeyError("Transaction introuvable dans le jeu de virements.")
    settings = _investigation_params()
    settings["lookback"] = lookback
    start = pd.Timestamp(transfer["ts"]) - pd.Timedelta(lookback)
    window = load_window(source, start, pd.Timestamp(transfer["ts"]))
    return build_neighborhood(window, transfer, **settings)


def neighborhood_for_tx(tx_id: int, path: Path | None = None, lookback: str | None = None) -> dict:
    """Charge le virement puis son voisinage depuis le parquet de transactions."""
    source = path or transactions_path()
    if not source.exists():
        raise FileNotFoundError("Jeu de virements introuvable pour l'analyse de graphe.")
    payload = _neighborhood_cached(str(source), int(tx_id), normalize_lookback(lookback))
    return json_clone(payload)


def json_clone(payload: dict) -> dict:
    """Copie le résultat mis en cache pour éviter une mutation croisée."""
    return json.loads(json.dumps(payload))


def clear_neighborhood_cache() -> None:
    """Vide les caches de voisinage et de fenêtre. Utile pour les tests."""
    _neighborhood_cached.cache_clear()
    _window_frame.cache_clear()
