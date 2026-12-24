"""Le délai de labels est unique pour le découpage et la surveillance."""

import pandas as pd

from aml.config import load_params
from aml.data.split import temporal_split


def test_label_delay_matches_split_gap(transactions: pd.DataFrame) -> None:
    delay = load_params()["split"]["label_delay"]
    _, valid, test, meta = temporal_split(transactions, 0.6, 0.2, delay)
    assert meta["label_delay"] == delay
    gap = pd.Timedelta(delay)
    assert valid["ts"].min() >= pd.Timestamp(meta["c1"]) + gap
    assert test["ts"].min() >= pd.Timestamp(meta["c2"]) + gap
