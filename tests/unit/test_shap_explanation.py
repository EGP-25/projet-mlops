"""Cohérence des explications SHAP locales."""

from __future__ import annotations

import json
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
import pytest
from lightgbm import LGBMClassifier
from xgboost import XGBClassifier

from aml.explain.shap_explainer import ranked_contributions, shap_base_value, shap_values_with_method, warm_explainer
from aml.features.names import all_feature_names
from aml.models.preprocess import Preprocessor
from aml.serving.model_store import raw_score_vector

CHAMPION = Path("artifacts/champion")


def _tiny_model(kind: str = "xgboost") -> tuple[object, Preprocessor, pd.DataFrame]:
    rng = np.random.default_rng(7)
    frame = pd.DataFrame(
        {
            "log_amount_paid": rng.normal(3.0, 1.0, 80),
            "hour": rng.integers(0, 24, 80),
            "payment_format": ["ACH" if i % 2 == 0 else "Wire" for i in range(80)],
        }
    )
    labels = (frame["log_amount_paid"] > 3.2).astype(int)
    prep = Preprocessor(["log_amount_paid", "hour", "payment_format"])
    matrix = prep.fit(frame).transform(frame)
    if kind == "xgboost":
        model = XGBClassifier(n_estimators=12, max_depth=3, random_state=7)
    else:
        model = LGBMClassifier(n_estimators=12, max_depth=3, verbosity=-1, random_state=7)
    model.fit(matrix, labels)
    warm_explainer(model)
    return model, prep, frame


def test_ranked_contributions_keep_positive_and_negative() -> None:
    row = pd.Series({"a": 1.0, "b": 2.0, "c": 0.0})
    shap_row = np.array([0.4, -0.9, 0.1])
    ranked = ranked_contributions(["a", "b", "c"], row, shap_row)
    assert [item["feature"] for item in ranked] == ["b", "a", "c"]
    assert ranked[0]["direction"] == "negative"
    assert ranked[1]["direction"] == "positive"
    assert ranked[0]["value"] == 2.0


def test_ranked_contributions_reject_length_mismatch() -> None:
    row = pd.Series({"a": 1.0})
    with pytest.raises(ValueError):
        ranked_contributions(["a", "b"], row, np.array([0.1]))


def test_missing_feature_value_is_null() -> None:
    row = pd.Series({"a": 1.0})
    ranked = ranked_contributions(["a", "b"], row, np.array([0.2, -0.1]))
    missing = next(item for item in ranked if item["feature"] == "b")
    assert missing["value"] is None


@pytest.mark.parametrize("kind", ["xgboost", "lightgbm"])
def test_shap_base_plus_sum_matches_raw_score(kind: str) -> None:
    model, prep, frame = _tiny_model(kind)
    matrix = prep.transform(frame.iloc[[0]])
    values, method = shap_values_with_method(model, matrix)
    assert method == "shap"
    base = shap_base_value(model)
    assert base is not None
    raw = float(raw_score_vector(model, matrix)[0])
    reconstructed = float(base + values[0].sum())
    assert reconstructed == pytest.approx(raw, abs=1e-4)


def test_unknown_extra_column_is_ignored_by_preprocessor() -> None:
    model, prep, frame = _tiny_model()
    row = frame.iloc[[0]].copy()
    row["unexpected_feature"] = 99
    matrix = prep.transform(row)
    assert list(matrix.columns) == prep.feature_names
    values, method = shap_values_with_method(model, matrix)
    assert method == "shap"
    assert values.shape == (1, 3)


@pytest.mark.skipif(not (CHAMPION / "model.joblib").exists(), reason="champion absent")
def test_champion_feature_order_and_shap_additivity() -> None:
    schema = json.loads((CHAMPION / "feature_schema.json").read_text(encoding="utf-8"))
    preprocessor = joblib.load(CHAMPION / "preprocessor.joblib")
    model = joblib.load(CHAMPION / "model.joblib")
    assert schema["features"] == list(preprocessor.feature_names)
    assert schema["features"] == all_feature_names()
    assert len(schema["features"]) == 50
    test_path = Path("data/processed/test.parquet")
    if not test_path.exists():
        pytest.skip("jeu de test absent")
    frame = pd.read_parquet(test_path)
    row = frame.iloc[[0]]
    matrix = preprocessor.transform(row)
    assert list(matrix.columns) == schema["features"]
    warm_explainer(model)
    values, method = shap_values_with_method(model, matrix)
    assert method == "shap"
    assert values.shape == (1, 50)
    base = shap_base_value(model)
    raw = float(raw_score_vector(model, matrix)[0])
    assert base is not None
    assert float(base + values[0].sum()) == pytest.approx(raw, abs=1e-3)
    ranked = ranked_contributions(schema["features"], row.iloc[0], values[0])
    assert len(ranked) == 50
    assert any(item["direction"] == "positive" for item in ranked)
    assert any(item["direction"] == "negative" for item in ranked)
