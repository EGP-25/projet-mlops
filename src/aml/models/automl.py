"""Recherche AutoML FLAML sur le jeu valid chronologique."""

from __future__ import annotations

import logging

import pandas as pd

from aml.config import load_params
from aml.features.names import all_feature_names
from aml.models.preprocess import Preprocessor

LOGGER = logging.getLogger(__name__)


def fit_automl(train: pd.DataFrame, valid: pd.DataFrame):
    """Entraîne FLAML avec holdout sur valid, sans validation croisée aléatoire."""
    import numpy as np

    # FLAML installé peut importer pyspark, qui référence encore np.NaN retiré de NumPy 2.
    if not hasattr(np, "NaN"):
        np.NaN = np.nan  # noqa: NPY201
    from flaml import AutoML

    params = load_params()
    features = all_feature_names()
    preprocessor = Preprocessor(features, scale=False).fit(train)
    x_train = preprocessor.transform(train)
    x_valid = preprocessor.transform(valid)
    automl = AutoML()
    automl.fit(
        X_train=x_train,
        y_train=train["label"].to_numpy(),
        X_val=x_valid,
        y_val=valid["label"].to_numpy(),
        task="classification",
        metric=params["automl"]["metric"],
        estimator_list=list(params["automl"]["estimator_list"]),
        time_budget=int(params["automl"]["time_budget_s"]),
        eval_method="holdout",
        seed=int(params["model"]["seed"]),
    )
    LOGGER.info("FLAML meilleur estimateur : %s", automl.best_estimator)
    return automl, preprocessor
