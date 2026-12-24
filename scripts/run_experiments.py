"""Lance des runs MLflow comparables : logreg, LightGBM, XGBoost, FLAML."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import mlflow
import pandas as pd
from lightgbm import LGBMClassifier
from sklearn.linear_model import LogisticRegression
from xgboost import XGBClassifier

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from aml.config import load_params, require_budget  # noqa: E402
from aml.features.names import all_feature_names  # noqa: E402
from aml.models.automl import fit_automl  # noqa: E402
from aml.models.lineage import lineage_tags  # noqa: E402
from aml.models.metrics import max_recall_at_k, pr_auc, precision_at_k_per_day, recall_at_k_per_day  # noqa: E402
from aml.models.preprocess import Preprocessor  # noqa: E402


def _score_metrics(valid: pd.DataFrame, scores) -> dict:
    k = require_budget()
    scored = valid[["tx_id", "ts", "label"]].copy()
    scored["risk_score"] = scores
    return {
        "valid_recall_at_k": recall_at_k_per_day(scored, "risk_score", k),
        "valid_precision_at_k": precision_at_k_per_day(scored, "risk_score", k),
        "valid_max_recall_at_k": max_recall_at_k(scored, k),
        "valid_pr_auc": pr_auc(valid["label"].to_numpy(), scores),
    }


def _log_run(name: str, params: dict, metrics: dict) -> None:
    with mlflow.start_run(run_name=name):
        mlflow.log_params(params)
        mlflow.log_metrics(metrics)
        mlflow.set_tags(lineage_tags())


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--quick", action="store_true")
    args = parser.parse_args()
    cfg = load_params()
    mlflow.set_tracking_uri(cfg["mlflow"]["tracking_uri"])
    mlflow.set_experiment(cfg["mlflow"]["experiment"])
    train = pd.read_parquet(ROOT / "data" / "processed" / "train.parquet")
    valid = pd.read_parquet(ROOT / "data" / "processed" / "valid.parquet")
    features = all_feature_names()
    preprocessor = Preprocessor(features, scale=True).fit(train)
    x_train = preprocessor.transform(train)
    x_valid = preprocessor.transform(valid)
    seed = int(cfg["model"]["seed"])

    logreg_grid = [0.1, 1.0, 10.0] if not args.quick else [1.0]
    for c_value in logreg_grid:
        model = LogisticRegression(C=c_value, max_iter=1000, class_weight="balanced", random_state=seed)
        model.fit(x_train, train["label"].to_numpy())
        scores = model.predict_proba(x_valid)[:, 1]
        _log_run(f"logreg-C{c_value}", {"model": "logreg", "C": c_value}, _score_metrics(valid, scores))

    lgbm_grid = [
        {"num_leaves": 31, "learning_rate": 0.05, "n_estimators": 200},
        {"num_leaves": 63, "learning_rate": 0.05, "n_estimators": 400},
        {"num_leaves": 63, "learning_rate": 0.1, "n_estimators": 200},
        {"num_leaves": 127, "learning_rate": 0.05, "n_estimators": 300},
        {"num_leaves": 31, "learning_rate": 0.1, "n_estimators": 400},
        {"num_leaves": 63, "learning_rate": 0.03, "n_estimators": 500},
    ]
    if args.quick:
        lgbm_grid = lgbm_grid[:2]
    tree_prep = Preprocessor(features, scale=False).fit(train)
    xt_train = tree_prep.transform(train)
    xt_valid = tree_prep.transform(valid)
    for weighting in ("none", "auto"):
        for item in lgbm_grid:
            params = dict(item)
            if weighting == "auto":
                positives = max(int(train["label"].sum()), 1)
                params["scale_pos_weight"] = (len(train) - positives) / positives
            model = LGBMClassifier(random_state=seed, verbosity=-1, **params)
            model.fit(xt_train, train["label"].to_numpy())
            scores = model.predict_proba(xt_valid)[:, 1]
            logged = {"model": "lightgbm", "weighting": weighting, **item}
            run_name = f"lgbm-{weighting}-{item['num_leaves']}-{item['learning_rate']}"
            _log_run(run_name, logged, _score_metrics(valid, scores))

    xgb_grid = [
        {"max_depth": 4, "learning_rate": 0.05, "n_estimators": 200},
        {"max_depth": 6, "learning_rate": 0.05, "n_estimators": 400},
        {"max_depth": 6, "learning_rate": 0.1, "n_estimators": 200},
        {"max_depth": 8, "learning_rate": 0.05, "n_estimators": 300},
    ]
    if args.quick:
        xgb_grid = xgb_grid[:1]
    for item in xgb_grid:
        model = XGBClassifier(
            random_state=seed,
            n_estimators=item["n_estimators"],
            learning_rate=item["learning_rate"],
            max_depth=item["max_depth"],
            subsample=0.8,
            colsample_bytree=0.8,
            eval_metric="aucpr",
        )
        model.fit(xt_train, train["label"].to_numpy())
        scores = model.predict_proba(xt_valid)[:, 1]
        run_name = f"xgb-{item['max_depth']}-{item['learning_rate']}"
        _log_run(run_name, {"model": "xgboost", **item}, _score_metrics(valid, scores))

    automl, auto_prep = fit_automl(train, valid)
    auto_scores = automl.predict_proba(auto_prep.transform(valid))[:, 1]
    _log_run("flaml", {"model": "flaml", "best": str(automl.best_estimator)}, _score_metrics(valid, auto_scores))
    print("Runs MLflow terminés.")


if __name__ == "__main__":
    main()
