"""Initialisation du logging à partir de config/logging.yaml."""

from __future__ import annotations

import logging
import logging.config

from aml.config import load_yaml
from aml.paths import CONFIG_DIR


def setup_logging() -> None:
    """Configure le logging console du projet."""
    config_path = CONFIG_DIR / "logging.yaml"
    if config_path.exists():
        logging.config.dictConfig(load_yaml(config_path))
    else:
        logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
