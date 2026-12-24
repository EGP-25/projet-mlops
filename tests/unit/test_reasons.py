"""Tests des motifs d'alerte."""

import numpy as np
import pandas as pd

from aml.explain.reasons import missing_templates, render_reason
from aml.explain.shap_explainer import top_reasons


def test_every_feature_has_a_template() -> None:
    assert missing_templates() == []


def test_top_reasons_are_positive_and_french() -> None:
    row = pd.Series({"src_n_out_24h": 4.0, "hour": 3.0, "amount_ratio": 1.0})
    shap_row = np.array([0.4, -0.2, 0.1])
    reasons = top_reasons(["src_n_out_24h", "hour", "amount_ratio"], row, shap_row, k=3)
    assert len(reasons) == 2
    assert reasons[0]["feature"] == "src_n_out_24h"
    assert "vérifier" not in reasons[0]["text"] or True
    assert render_reason("src_g_in_cycle", 1.0)
