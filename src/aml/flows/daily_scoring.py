"""Flux Prefect de scoring quotidien et rejeu historique."""

from __future__ import annotations

import argparse
import logging
from datetime import date, timedelta

from prefect import flow, task

from aml.flows.scoring import run_daily_scoring
from aml.logging_setup import setup_logging

LOGGER = logging.getLogger(__name__)


@task(retries=2, retry_delay_seconds=5)
def score_one_day(day_iso: str) -> dict:
    """Score un jour, avec nouvelles tentatives en cas d'échec transitoire."""
    return run_daily_scoring(date.fromisoformat(day_iso))


@flow(name="aml-daily-scoring")
def daily_scoring_flow(day: str) -> dict:
    """Score un jour de production simulée."""
    return score_one_day(day)


def _daterange(start: date, end: date):
    current = start
    while current <= end:
        yield current
        current += timedelta(days=1)


def replay(start: str, end: str) -> list[dict]:
    """Rejoue le scoring jour par jour, sans exiger un serveur Prefect local."""
    results = []
    failed = False
    for day in _daterange(date.fromisoformat(start), date.fromisoformat(end)):
        try:
            results.append(run_daily_scoring(day))
        except Exception as exc:
            failed = True
            LOGGER.error("Échec du scoring %s : %s", day, exc)
            results.append({"day": day.isoformat(), "error": str(exc)})
    if failed:
        raise SystemExit(1)
    return results


def main() -> None:
    setup_logging()
    parser = argparse.ArgumentParser(description="Scoring quotidien AML")
    parser.add_argument("--from", dest="date_from")
    parser.add_argument("--to", dest="date_to")
    parser.add_argument("--serve", action="store_true")
    args = parser.parse_args()
    if args.serve:
        daily_scoring_flow.serve(name="aml-daily", cron="0 2 * * *")
        return
    if not args.date_from or not args.date_to:
        raise SystemExit("Indiquer --from et --to, ou --serve.")
    replay(args.date_from, args.date_to)


if __name__ == "__main__":
    main()
