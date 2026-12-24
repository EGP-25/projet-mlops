"""Features de niveau transaction et fenêtres causales par compte."""

from __future__ import annotations

import bisect
from collections import defaultdict

import numpy as np
import pandas as pd

from aml.config import load_params


def tx_level_features(frame: pd.DataFrame) -> pd.DataFrame:
    """Calcule les features de niveau transaction, sans historique."""
    out = frame
    amount_paid = out["amount_paid"].astype("float64")
    amount_received = out["amount_received"].astype("float64")
    out["log_amount_paid"] = np.log1p(amount_paid.clip(lower=0))
    ratio = np.ones(len(out), dtype="float64")
    nonzero = amount_received.to_numpy() != 0
    ratio[nonzero] = amount_paid.to_numpy()[nonzero] / amount_received.to_numpy()[nonzero]
    out["amount_ratio"] = ratio
    out["is_cross_currency"] = (
        out["currency_paid"].astype("string") != out["currency_received"].astype("string")
    ).astype("int8")
    out["is_same_bank"] = (out["src_bank"].astype("string") == out["dst_bank"].astype("string")).astype("int8")
    out["is_self_transfer"] = (
        out["src_account"].astype("string") == out["dst_account"].astype("string")
    ).astype("int8")
    ts = pd.to_datetime(out["ts"])
    out["hour"] = ts.dt.hour.astype("int16")
    out["dayofweek"] = ts.dt.dayofweek.astype("int16")
    out["payment_format"] = out["payment_format"].astype("string")
    out["currency_paid"] = out["currency_paid"].astype("string")
    return out


class _AccountHistory:
    """Historique d'un compte, avec sommes préfixées pour des fenêtres en O(log n)."""

    def __init__(self) -> None:
        self.out_ts: list[int] = []
        self.out_prefix: list[float] = [0.0]
        self.in_ts: list[int] = []
        self.in_prefix: list[float] = [0.0]
        self.last_in: int | None = None

    def add_out(self, ts_ns: int, amount: float) -> None:
        self.out_ts.append(ts_ns)
        self.out_prefix.append(self.out_prefix[-1] + amount)

    def add_in(self, ts_ns: int, amount: float) -> None:
        self.in_ts.append(ts_ns)
        self.in_prefix.append(self.in_prefix[-1] + amount)
        self.last_in = ts_ns

    def stats(self, start_ns: int, ts_ns: int, direction: str) -> tuple[float, float]:
        """Compte et somme des événements dans [start, ts[, strictement avant ts."""
        if direction == "out":
            times, prefix = self.out_ts, self.out_prefix
        else:
            times, prefix = self.in_ts, self.in_prefix
        left = bisect.bisect_left(times, start_ns)
        right = bisect.bisect_left(times, ts_ns)
        return float(right - left), float(prefix[right] - prefix[left])


def add_window_features(frame: pd.DataFrame, windows: list[str] | None = None) -> pd.DataFrame:
    """Ajoute les agrégats causaux : uniquement les événements d'instant strictement antérieur."""
    params = load_params()
    wins = windows if windows is not None else list(params["features"]["windows"])
    eps = float(params["features"]["eps"])
    out = frame.sort_values(["ts", "tx_id"], kind="mergesort").reset_index(drop=True)
    n = len(out)
    window_ns = {window: int(pd.Timedelta(window).value) for window in wins}

    stats = {}
    for window in wins:
        for side in ("src", "dst"):
            for name in ("n_out", "sum_out", "n_in", "sum_in"):
                stats[f"{side}_{name}_{window}"] = np.zeros(n, dtype="float64")
        stats[f"src_pass_through_{window}"] = np.zeros(n, dtype="float64")
    secs = np.full(n, np.nan)

    histories: dict[str, _AccountHistory] = defaultdict(_AccountHistory)
    ts_ns = pd.to_datetime(out["ts"]).to_numpy(dtype="datetime64[ns]").astype("int64")
    src = out["src_account"].astype("string").to_numpy()
    dst = out["dst_account"].astype("string").to_numpy()
    paid = out["amount_paid"].astype("float64").to_numpy()
    received = out["amount_received"].astype("float64").to_numpy()

    index = 0
    while index < n:
        current = int(ts_ns[index])
        end = index + 1
        while end < n and int(ts_ns[end]) == current:
            end += 1
        # Toutes les lignes de l'instant t voient le même historique strictement antérieur.
        for row in range(index, end):
            src_acc = str(src[row])
            dst_acc = str(dst[row])
            src_hist = histories[src_acc]
            dst_hist = histories[dst_acc]
            if src_hist.last_in is not None and src_hist.last_in < current:
                secs[row] = (current - src_hist.last_in) / 1e9
            for window, width in window_ns.items():
                start = current - width
                src_n_out, src_sum_out = src_hist.stats(start, current, "out")
                src_n_in, src_sum_in = src_hist.stats(start, current, "in")
                dst_n_out, dst_sum_out = dst_hist.stats(start, current, "out")
                dst_n_in, dst_sum_in = dst_hist.stats(start, current, "in")
                stats[f"src_n_out_{window}"][row] = src_n_out
                stats[f"src_sum_out_{window}"][row] = src_sum_out
                stats[f"src_n_in_{window}"][row] = src_n_in
                stats[f"src_sum_in_{window}"][row] = src_sum_in
                stats[f"dst_n_out_{window}"][row] = dst_n_out
                stats[f"dst_sum_out_{window}"][row] = dst_sum_out
                stats[f"dst_n_in_{window}"][row] = dst_n_in
                stats[f"dst_sum_in_{window}"][row] = dst_sum_in
                denom = max(src_sum_in, src_sum_out, eps)
                stats[f"src_pass_through_{window}"][row] = min(src_sum_in, src_sum_out) / denom
        for row in range(index, end):
            histories[str(src[row])].add_out(current, float(paid[row]))
            histories[str(dst[row])].add_in(current, float(received[row]))
        index = end

    for key, values in stats.items():
        out[key] = values
    out["src_secs_since_last_in"] = secs
    return out
