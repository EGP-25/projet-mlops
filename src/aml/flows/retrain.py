"""Flux de réentraînement : le champion précédent reste en place si la promotion échoue."""

from __future__ import annotations

import logging
import subprocess
import sys

from prefect import flow, task

from aml.paths import ROOT

LOGGER = logging.getLogger(__name__)


def _run(args: list[str]) -> None:
    completed = subprocess.run(args, cwd=ROOT, check=False)
    if completed.returncode != 0:
        raise RuntimeError(f"Commande en échec : {' '.join(args)}")


@task(retries=1, retry_delay_seconds=10)
def reproduce_pipeline() -> None:
    _run(["dvc", "repro"])


@task(retries=1, retry_delay_seconds=10)
def run_short_experiments() -> None:
    _run([sys.executable, "scripts/run_experiments.py", "--quick"])


@task
def promote_candidate() -> None:
    _run([sys.executable, "scripts/promote.py"])


@flow(name="aml-retrain")
def retrain_flow() -> dict:
    """Relance le pipeline, une recherche courte, puis tente la promotion."""
    reproduce_pipeline()
    run_short_experiments()
    try:
        promote_candidate()
        status = "promoted"
    except Exception as exc:
        LOGGER.warning("Promotion refusée, l'ancien champion reste en place : %s", exc)
        status = "kept_champion"
    return {"status": status}


if __name__ == "__main__":
    retrain_flow()
