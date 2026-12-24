"""La date de fin exclut la queue du jeu."""

import pandas as pd

from aml.data.ingest import apply_end_date


def test_end_date_excludes_tail() -> None:
    frame = pd.DataFrame(
        {
            "ts": pd.to_datetime(["2022-09-10 23:00", "2022-09-11 00:01"]),
            "tx_id": [1, 2],
        }
    )
    kept, tail = apply_end_date(frame, "2022-09-10")
    assert list(kept["tx_id"]) == [1]
    assert list(tail["tx_id"]) == [2]
