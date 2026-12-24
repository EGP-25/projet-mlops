"""Prétraitement ajusté sur le train uniquement (D9)."""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd
from sklearn.impute import SimpleImputer
from sklearn.preprocessing import OrdinalEncoder, StandardScaler

from aml.features.names import categorical_features


@dataclass
class Preprocessor:
    """Encodeur ordinal, imputation et normalisation optionnelle."""

    feature_names: list[str]
    scale: bool = False
    categories_: dict[str, list[str]] = field(default_factory=dict)
    encoder_: OrdinalEncoder | None = None
    imputer_: SimpleImputer | None = None
    scaler_: StandardScaler | None = None
    numeric_names_: list[str] = field(default_factory=list)
    categorical_names_: list[str] = field(default_factory=list)

    def fit(self, frame: pd.DataFrame) -> Preprocessor:
        self.categorical_names_ = [c for c in categorical_features() if c in self.feature_names]
        self.numeric_names_ = [c for c in self.feature_names if c not in self.categorical_names_]
        if self.categorical_names_:
            self.encoder_ = OrdinalEncoder(handle_unknown="use_encoded_value", unknown_value=np.nan)
            cat = frame[self.categorical_names_].astype("string").fillna("__missing__")
            self.encoder_.fit(cat)
            self.categories_ = {
                name: [str(v) for v in values]
                for name, values in zip(self.categorical_names_, self.encoder_.categories_, strict=True)
            }
        numeric = self._numeric_matrix(frame)
        self.imputer_ = SimpleImputer(strategy="median")
        imputed = self.imputer_.fit_transform(numeric)
        if self.scale:
            self.scaler_ = StandardScaler()
            self.scaler_.fit(imputed)
        return self

    def transform(self, frame: pd.DataFrame) -> pd.DataFrame:
        numeric = self._numeric_matrix(frame)
        assert self.imputer_ is not None
        imputed = self.imputer_.transform(numeric)
        if self.scaler_ is not None:
            imputed = self.scaler_.transform(imputed)
        data = {name: imputed[:, i] for i, name in enumerate(self.numeric_names_)}
        if self.categorical_names_ and self.encoder_ is not None:
            cat = frame.loc[:, self.categorical_names_].astype("string").fillna("__missing__")
            encoded = self.encoder_.transform(cat)
            for i, name in enumerate(self.categorical_names_):
                data[name] = encoded[:, i]
        return pd.DataFrame(data, index=frame.index)[self.feature_names]

    def _numeric_matrix(self, frame: pd.DataFrame) -> pd.DataFrame:
        block = frame.reindex(columns=self.numeric_names_)
        try:
            numeric = block.to_numpy(dtype="float64", na_value=np.nan)
        except (TypeError, ValueError):
            numeric = block.apply(pd.to_numeric, errors="coerce").to_numpy(dtype="float64")
        numeric = np.array(numeric, dtype="float64", copy=True)
        numeric[~np.isfinite(numeric)] = np.nan
        return pd.DataFrame(numeric, columns=self.numeric_names_, index=frame.index)
