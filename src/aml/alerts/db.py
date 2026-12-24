"""Schéma SQLite de la base d'audit."""

from __future__ import annotations

import sqlite3
from pathlib import Path

SCHEMA = """
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS alerts (
  alert_id       INTEGER PRIMARY KEY AUTOINCREMENT,
  tx_id          INTEGER NOT NULL,
  account_id     TEXT    NOT NULL,
  scoring_date   TEXT    NOT NULL,
  risk_score     REAL    NOT NULL CHECK (risk_score BETWEEN 0 AND 1),
  reasons_json   TEXT    NOT NULL,
  model_version  TEXT    NOT NULL,
  threshold      REAL    NOT NULL,
  status         TEXT    NOT NULL DEFAULT 'open'
                 CHECK (status IN ('open','in_investigation','closed')),
  created_at     TEXT    NOT NULL,
  UNIQUE (tx_id, model_version)
);

CREATE TABLE IF NOT EXISTS decisions (
  decision_id    INTEGER PRIMARY KEY AUTOINCREMENT,
  alert_id       INTEGER NOT NULL REFERENCES alerts(alert_id),
  analyst_id     TEXT    NOT NULL,
  decision       TEXT    NOT NULL
                 CHECK (decision IN ('accepted','rejected','needs_investigation')),
  comment        TEXT,
  model_version  TEXT    NOT NULL,
  decided_at     TEXT    NOT NULL
);

CREATE TABLE IF NOT EXISTS daily_runs (
  scoring_date      TEXT PRIMARY KEY,
  model_version     TEXT NOT NULL,
  n_scored          INTEGER NOT NULL,
  n_above_threshold INTEGER NOT NULL,
  n_alerts          INTEGER NOT NULL,
  n_overflow        INTEGER NOT NULL,
  created_at        TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS drift_reports (
  report_id      INTEGER PRIMARY KEY AUTOINCREMENT,
  report_date    TEXT NOT NULL,
  drift_share    REAL NOT NULL,
  recall_at_k    REAL,
  status         TEXT NOT NULL CHECK (status IN ('ok','warning','retrain_recommended')),
  html_path      TEXT,
  created_at     TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_alerts_date_score ON alerts(scoring_date, risk_score DESC);
CREATE INDEX IF NOT EXISTS idx_decisions_alert   ON decisions(alert_id);

CREATE VIEW IF NOT EXISTS alerts_current AS
SELECT a.*, d.decision AS last_decision, d.analyst_id AS last_analyst, d.decided_at AS last_decided_at
FROM alerts a
LEFT JOIN decisions d ON d.decision_id = (
  SELECT MAX(decision_id) FROM decisions WHERE alert_id = a.alert_id
);
"""


def connect(db_path: str | Path) -> sqlite3.Connection:
    """Ouvre une connexion SQLite avec clés étrangères."""
    if str(db_path) != ":memory:":
        Path(db_path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db(db_path: str | Path) -> None:
    """Crée les tables si besoin."""
    conn = connect(db_path)
    try:
        conn.executescript(SCHEMA)
        conn.commit()
    finally:
        conn.close()
