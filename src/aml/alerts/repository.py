"""Accès à la base d'audit. L'interface ne fait jamais de SQL directement."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

from aml.alerts.db import SCHEMA, connect, init_db


def _now() -> str:
    return datetime.now(UTC).isoformat()


class AlertRepository:
    """Dépôt d'alertes et de décisions en ajout seul."""

    def __init__(self, db_path: str | Path):
        self.db_path = str(db_path)
        if self.db_path != ":memory:":
            init_db(self.db_path)
        self.conn = connect(self.db_path)
        if self.db_path == ":memory:":
            self.conn.executescript(SCHEMA)

    def insert_alerts(self, rows: list[dict]) -> int:
        inserted = 0
        for row in rows:
            try:
                self.conn.execute(
                    """
                    INSERT INTO alerts (
                      tx_id, account_id, scoring_date, risk_score, reasons_json,
                      model_version, threshold, status, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, 'open', ?)
                    """,
                    (
                        int(row["tx_id"]),
                        str(row["account_id"]),
                        str(row["scoring_date"]),
                        float(row["risk_score"]),
                        json.dumps(row["reasons"], ensure_ascii=False),
                        str(row["model_version"]),
                        float(row["threshold"]),
                        _now(),
                    ),
                )
                inserted += 1
            except Exception as exc:
                if "UNIQUE" not in str(exc).upper():
                    raise
        self.conn.commit()
        return inserted

    def record_daily_run(self, payload: dict) -> None:
        self.conn.execute(
            """
            INSERT OR REPLACE INTO daily_runs (
              scoring_date, model_version, n_scored, n_above_threshold, n_alerts, n_overflow, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                payload["scoring_date"],
                payload["model_version"],
                int(payload["n_scored"]),
                int(payload["n_above_threshold"]),
                int(payload["n_alerts"]),
                int(payload["n_overflow"]),
                _now(),
            ),
        )
        self.conn.commit()

    def insert_drift_report(self, payload: dict) -> None:
        self.conn.execute(
            """
            INSERT INTO drift_reports (report_date, drift_share, recall_at_k, status, html_path, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                payload["report_date"],
                float(payload["drift_share"]),
                payload.get("recall_at_k"),
                payload["status"],
                payload.get("html_path"),
                _now(),
            ),
        )
        self.conn.commit()

    def latest_drift_reports(self, limit: int = 30) -> list[dict]:
        rows = self.conn.execute(
            "SELECT * FROM drift_reports ORDER BY report_id DESC LIMIT ?",
            (limit,),
        ).fetchall()
        return [dict(row) for row in rows]

    def list_alerts(
        self,
        scoring_date: str | None = None,
        status: str | None = None,
        min_score: float = 0.0,
        limit: int | None = None,
        offset: int = 0,
    ) -> list[dict]:
        query = "SELECT * FROM alerts_current WHERE risk_score >= ?"
        args: list = [min_score]
        if scoring_date:
            query += " AND scoring_date = ?"
            args.append(scoring_date)
        if status:
            query += " AND status = ?"
            args.append(status)
        query += " ORDER BY risk_score DESC, tx_id ASC"
        if limit is not None:
            query += " LIMIT ? OFFSET ?"
            args.extend([int(limit), int(offset)])
        return [dict(row) for row in self.conn.execute(query, args).fetchall()]

    def count_alerts(
        self,
        scoring_date: str | None = None,
        status: str | None = None,
        min_score: float = 0.0,
    ) -> int:
        query = "SELECT COUNT(*) FROM alerts_current WHERE risk_score >= ?"
        args: list = [min_score]
        if scoring_date:
            query += " AND scoring_date = ?"
            args.append(scoring_date)
        if status:
            query += " AND status = ?"
            args.append(status)
        return int(self.conn.execute(query, args).fetchone()[0])

    def list_daily_runs(self) -> list[dict]:
        rows = self.conn.execute("SELECT * FROM daily_runs ORDER BY scoring_date DESC").fetchall()
        return [dict(row) for row in rows]

    def get_alert(self, alert_id: int) -> dict | None:
        row = self.conn.execute("SELECT * FROM alerts_current WHERE alert_id = ?", (alert_id,)).fetchone()
        return dict(row) if row else None

    def add_decision(self, alert_id: int, analyst_id: str, decision: str, comment: str, model_version: str) -> None:
        status = "in_investigation" if decision == "needs_investigation" else "closed"
        with self.conn:
            self.conn.execute(
                """
                INSERT INTO decisions (alert_id, analyst_id, decision, comment, model_version, decided_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (alert_id, analyst_id, decision, comment, model_version, _now()),
            )
            self.conn.execute("UPDATE alerts SET status = ? WHERE alert_id = ?", (status, alert_id))

    def list_decisions(self, alert_id: int) -> list[dict]:
        rows = self.conn.execute(
            "SELECT * FROM decisions WHERE alert_id = ? ORDER BY decision_id ASC",
            (alert_id,),
        ).fetchall()
        return [dict(row) for row in rows]

    def get_account_history(self, account_id: str, limit: int = 20) -> list[dict]:
        rows = self.conn.execute(
            """
            SELECT * FROM alerts_current
            WHERE account_id = ?
            ORDER BY scoring_date DESC, risk_score DESC
            LIMIT ?
            """,
            (account_id, limit),
        ).fetchall()
        return [dict(row) for row in rows]

    def account_summary(self, days: int | None = None) -> list[dict]:
        query = """
            SELECT account_id,
                   MAX(risk_score) AS max_score,
                   COUNT(*) AS n_alerts,
                   MAX(scoring_date) AS last_date
            FROM alerts_current
        """
        args: list = []
        if days is not None:
            query += " WHERE scoring_date >= date('now', ?)"
            args.append(f"-{int(days)} day")
        query += " GROUP BY account_id ORDER BY max_score DESC"
        rows = self.conn.execute(query, args).fetchall()
        summary = []
        for row in rows:
            item = dict(row)
            last = self.conn.execute(
                """
                SELECT status FROM alerts_current
                WHERE account_id = ?
                ORDER BY scoring_date DESC, risk_score DESC
                LIMIT 1
                """,
                (item["account_id"],),
            ).fetchone()
            item["last_status"] = last["status"] if last else None
            summary.append(item)
        return summary
