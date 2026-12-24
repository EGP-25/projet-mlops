"""Schéma SQLite de la base d'audit."""

from __future__ import annotations

import sqlite3
from pathlib import Path

ALERTS_VIEW = """
CREATE VIEW IF NOT EXISTS alerts_current AS
SELECT a.*, d.decision AS last_decision, d.analyst_id AS last_analyst, d.decided_at AS last_decided_at
FROM alerts a
LEFT JOIN decisions d ON d.decision_id = (
  SELECT MAX(decision_id) FROM decisions WHERE alert_id = a.alert_id
);
"""

SCHEMA = """
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS alerts (
  alert_id       INTEGER PRIMARY KEY AUTOINCREMENT,
  tx_id          INTEGER NOT NULL,
  account_id     TEXT    NOT NULL,
  scoring_date   TEXT    NOT NULL,
  risk_score     REAL    NOT NULL CHECK (risk_score BETWEEN 0 AND 1),
  raw_score      REAL,
  ranking_score  REAL,
  ranking_method TEXT    CHECK (ranking_method IS NULL OR ranking_method IN ('official','raw_score')),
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

CREATE TABLE IF NOT EXISTS cases (
  case_id        INTEGER PRIMARY KEY AUTOINCREMENT,
  title          TEXT    NOT NULL,
  priority       TEXT    NOT NULL CHECK (priority IN ('low','medium','high')),
  status         TEXT    NOT NULL CHECK (status IN ('open','assigned','investigating','escalated','closed')),
  analyst_id     TEXT,
  created_at     TEXT    NOT NULL,
  updated_at     TEXT    NOT NULL
);

CREATE TABLE IF NOT EXISTS case_alerts (
  case_id        INTEGER NOT NULL REFERENCES cases(case_id),
  alert_id       INTEGER NOT NULL REFERENCES alerts(alert_id),
  PRIMARY KEY (case_id, alert_id),
  UNIQUE (alert_id)
);

CREATE TABLE IF NOT EXISTS case_events (
  event_id       INTEGER PRIMARY KEY AUTOINCREMENT,
  case_id        INTEGER NOT NULL REFERENCES cases(case_id),
  analyst_id     TEXT    NOT NULL,
  action         TEXT    NOT NULL,
  detail         TEXT,
  created_at     TEXT    NOT NULL
);

CREATE TABLE IF NOT EXISTS users (
  username       TEXT PRIMARY KEY,
  password_hash  TEXT NOT NULL,
  role           TEXT NOT NULL CHECK (role IN ('analyst','supervisor','admin')),
  active         INTEGER NOT NULL DEFAULT 1,
  created_at     TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS sessions (
  token_hash     TEXT PRIMARY KEY,
  username       TEXT NOT NULL REFERENCES users(username),
  expires_at     TEXT NOT NULL,
  created_at     TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS audit_log (
  event_id       INTEGER PRIMARY KEY AUTOINCREMENT,
  actor          TEXT NOT NULL,
  role           TEXT NOT NULL,
  action         TEXT NOT NULL,
  resource_type  TEXT,
  resource_id    TEXT,
  result         TEXT NOT NULL CHECK (result IN ('success','denied','failure')),
  created_at     TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS security_settings (
  key            TEXT PRIMARY KEY,
  value          TEXT NOT NULL,
  updated_at     TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_alerts_date_score ON alerts(scoring_date, risk_score DESC);
CREATE INDEX IF NOT EXISTS idx_decisions_alert   ON decisions(alert_id);
CREATE INDEX IF NOT EXISTS idx_case_events_case  ON case_events(case_id);
CREATE INDEX IF NOT EXISTS idx_audit_created     ON audit_log(created_at DESC);
""" + ALERTS_VIEW


def connect(db_path: str | Path) -> sqlite3.Connection:
    """Ouvre une connexion SQLite avec clés étrangères."""
    if str(db_path) != ":memory:":
        Path(db_path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


SECURITY_SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
  username       TEXT PRIMARY KEY,
  password_hash  TEXT NOT NULL,
  role           TEXT NOT NULL CHECK (role IN ('analyst','supervisor','admin')),
  active         INTEGER NOT NULL DEFAULT 1,
  created_at     TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS sessions (
  token_hash     TEXT PRIMARY KEY,
  username       TEXT NOT NULL REFERENCES users(username),
  expires_at     TEXT NOT NULL,
  created_at     TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS audit_log (
  event_id       INTEGER PRIMARY KEY AUTOINCREMENT,
  actor          TEXT NOT NULL,
  role           TEXT NOT NULL,
  action         TEXT NOT NULL,
  resource_type  TEXT,
  resource_id    TEXT,
  result         TEXT NOT NULL CHECK (result IN ('success','denied','failure')),
  created_at     TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS security_settings (
  key            TEXT PRIMARY KEY,
  value          TEXT NOT NULL,
  updated_at     TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_audit_created ON audit_log(created_at DESC);

CREATE TRIGGER IF NOT EXISTS audit_log_no_update
BEFORE UPDATE ON audit_log
BEGIN
  SELECT RAISE(ABORT, 'audit_log is append-only');
END;

CREATE TRIGGER IF NOT EXISTS audit_log_no_delete
BEFORE DELETE ON audit_log
BEGIN
  SELECT RAISE(ABORT, 'audit_log is append-only');
END;
"""


def migrate_security(conn: sqlite3.Connection) -> None:
    """Ajoute les tables d'identité, de session et d'audit sur une base déjà présente."""
    conn.executescript(SECURITY_SCHEMA)
    existing = conn.execute("SELECT value FROM security_settings WHERE key = 'session_hours'").fetchone()
    if existing is None:
        conn.execute(
            "INSERT INTO security_settings (key, value, updated_at) VALUES ('session_hours', '8', datetime('now'))"
        )


def migrate_alerts(conn: sqlite3.Connection) -> None:
    """Ajoute les colonnes de classement sans toucher risk_score ni les lignes existantes."""
    columns = {row[1] for row in conn.execute("PRAGMA table_info(alerts)").fetchall()}
    if not columns:
        return
    additions = {
        "raw_score": "ALTER TABLE alerts ADD COLUMN raw_score REAL",
        "ranking_score": "ALTER TABLE alerts ADD COLUMN ranking_score REAL",
        "ranking_method": "ALTER TABLE alerts ADD COLUMN ranking_method TEXT",
    }
    for name, statement in additions.items():
        if name not in columns:
            conn.execute(statement)
    conn.execute("DROP VIEW IF EXISTS alerts_current")
    conn.execute(ALERTS_VIEW)
    conn.execute("CREATE INDEX IF NOT EXISTS idx_alerts_date_raw ON alerts(scoring_date, raw_score DESC)")


def init_db(db_path: str | Path) -> None:
    """Crée les tables si besoin, puis migre une base déjà présente."""
    conn = connect(db_path)
    try:
        conn.executescript(SCHEMA)
        migrate_alerts(conn)
        migrate_security(conn)
        conn.commit()
    finally:
        conn.close()
    from aml.serving.auth import seed_demo_users

    seed_demo_users(db_path)
