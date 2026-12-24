"""Accès à la base d'audit. L'interface ne fait jamais de SQL directement."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

from aml.alerts.db import SCHEMA, connect, init_db, migrate_alerts, migrate_security
from aml.alerts.ranking import (
    OFFICIAL_RANKING,
    RAW_SCORE_RANKING,
    attach_ranking,
    ranking_score_of,
    require_ranking_method,
)


def _now() -> str:
    return datetime.now(UTC).isoformat()


def _order_clause(method: str) -> str:
    if method == RAW_SCORE_RANKING:
        return (
            "ORDER BY CASE WHEN raw_score IS NULL THEN 1 ELSE 0 END ASC, "
            "raw_score DESC, risk_score DESC, tx_id ASC"
        )
    return "ORDER BY risk_score DESC, tx_id ASC"


class AlertRepository:
    """Dépôt d'alertes et de décisions en ajout seul."""

    def __init__(self, db_path: str | Path):
        self.db_path = str(db_path)
        if self.db_path != ":memory:":
            init_db(self.db_path)
        self.conn = connect(self.db_path)
        if self.db_path == ":memory:":
            self.conn.executescript(SCHEMA)
            migrate_alerts(self.conn)
            migrate_security(self.conn)

    def _active_method(self, ranking_method: str | None) -> str:
        if ranking_method is not None:
            return require_ranking_method(ranking_method)
        from aml.serving.settings import ranking_mode

        return ranking_mode()

    def insert_alerts(self, rows: list[dict]) -> int:
        inserted = 0
        for row in rows:
            raw_score = row.get("raw_score")
            raw_value = None if raw_score is None else float(raw_score)
            method = require_ranking_method(row.get("ranking_method", OFFICIAL_RANKING))
            ranking_score = row.get("ranking_score")
            if ranking_score is None:
                ranking_score = ranking_score_of(float(row["risk_score"]), raw_value, method)
            try:
                self.conn.execute(
                    """
                    INSERT INTO alerts (
                      tx_id, account_id, scoring_date, risk_score, raw_score, ranking_score,
                      ranking_method, reasons_json, model_version, threshold, status, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'open', ?)
                    """,
                    (
                        int(row["tx_id"]),
                        str(row["account_id"]),
                        str(row["scoring_date"]),
                        float(row["risk_score"]),
                        raw_value,
                        float(ranking_score),
                        method,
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
                if raw_value is not None:
                    self.fill_missing_raw_score(
                        int(row["tx_id"]),
                        str(row["model_version"]),
                        raw_value,
                        float(ranking_score),
                        method,
                    )
        self.conn.commit()
        return inserted

    def fill_missing_raw_score(
        self,
        tx_id: int,
        model_version: str,
        raw_score: float,
        ranking_score: float | None = None,
        ranking_method: str | None = None,
    ) -> bool:
        """Complète une alerte ancienne sans modifier risk_score ni le statut."""
        cursor = self.conn.execute(
            """
            UPDATE alerts
            SET raw_score = ?,
                ranking_score = COALESCE(ranking_score, ?),
                ranking_method = COALESCE(ranking_method, ?)
            WHERE tx_id = ? AND model_version = ? AND raw_score IS NULL
            """,
            (
                float(raw_score),
                None if ranking_score is None else float(ranking_score),
                ranking_method,
                int(tx_id),
                str(model_version),
            ),
        )
        self.conn.commit()
        return int(cursor.rowcount) > 0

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
        ranking_method: str | None = None,
        model_version: str | None = None,
    ) -> list[dict]:
        method = self._active_method(ranking_method)
        query = "SELECT * FROM alerts_current WHERE risk_score >= ?"
        args: list = [min_score]
        if scoring_date:
            query += " AND scoring_date = ?"
            args.append(scoring_date)
        if status:
            query += " AND status = ?"
            args.append(status)
        if model_version:
            query += " AND model_version = ?"
            args.append(model_version)
        query += " " + _order_clause(method)
        if limit is not None:
            query += " LIMIT ? OFFSET ?"
            args.extend([int(limit), int(offset)])
        return [attach_ranking(dict(row), method) for row in self.conn.execute(query, args).fetchall()]

    def count_alerts(
        self,
        scoring_date: str | None = None,
        status: str | None = None,
        min_score: float = 0.0,
        model_version: str | None = None,
    ) -> int:
        query = "SELECT COUNT(*) FROM alerts_current WHERE risk_score >= ?"
        args: list = [min_score]
        if scoring_date:
            query += " AND scoring_date = ?"
            args.append(scoring_date)
        if status:
            query += " AND status = ?"
            args.append(status)
        if model_version:
            query += " AND model_version = ?"
            args.append(model_version)
        return int(self.conn.execute(query, args).fetchone()[0])

    def list_daily_runs(self) -> list[dict]:
        rows = self.conn.execute("SELECT * FROM daily_runs ORDER BY scoring_date DESC").fetchall()
        return [dict(row) for row in rows]

    def get_alert(self, alert_id: int, ranking_method: str | None = None) -> dict | None:
        row = self.conn.execute("SELECT * FROM alerts_current WHERE alert_id = ?", (alert_id,)).fetchone()
        if row is None:
            return None
        return attach_ranking(dict(row), self._active_method(ranking_method))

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

    def get_account_history(
        self,
        account_id: str,
        limit: int = 20,
        ranking_method: str | None = None,
    ) -> list[dict]:
        method = self._active_method(ranking_method)
        if method == RAW_SCORE_RANKING:
            order = (
                "ORDER BY scoring_date DESC, CASE WHEN raw_score IS NULL THEN 1 ELSE 0 END ASC, "
                "raw_score DESC, risk_score DESC, tx_id ASC"
            )
        else:
            order = "ORDER BY scoring_date DESC, risk_score DESC, tx_id ASC"
        rows = self.conn.execute(
            f"""
            SELECT * FROM alerts_current
            WHERE account_id = ?
            {order}
            LIMIT ?
            """,
            (account_id, limit),
        ).fetchall()
        return [attach_ranking(dict(row), method) for row in rows]

    def account_summary(self, days: int | None = None, model_version: str | None = None) -> list[dict]:
        query = """
            SELECT account_id,
                   MAX(risk_score) AS max_score,
                   COUNT(*) AS n_alerts,
                   MAX(scoring_date) AS last_date
            FROM alerts_current
        """
        args: list = []
        conditions = []
        if days is not None:
            conditions.append("scoring_date >= date('now', ?)")
            args.append(f"-{int(days)} day")
        if model_version:
            conditions.append("model_version = ?")
            args.append(model_version)
        if conditions:
            query += " WHERE " + " AND ".join(conditions)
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

    def create_case(self, alert_id: int, analyst_id: str, title: str, priority: str) -> dict:
        existing = self.get_case_for_alert(alert_id)
        if existing is not None:
            return existing
        now = _now()
        with self.conn:
            cursor = self.conn.execute(
                """
                INSERT INTO cases (title, priority, status, analyst_id, created_at, updated_at)
                VALUES (?, ?, 'open', ?, ?, ?)
                """,
                (title, priority, analyst_id, now, now),
            )
            case_id = int(cursor.lastrowid)
            self.conn.execute(
                "INSERT INTO case_alerts (case_id, alert_id) VALUES (?, ?)",
                (case_id, alert_id),
            )
            self.conn.execute(
                """
                INSERT INTO case_events (case_id, analyst_id, action, detail, created_at)
                VALUES (?, ?, 'open', ?, ?)
                """,
                (case_id, analyst_id, title, now),
            )
        created = self.get_case(case_id)
        if created is None:
            raise RuntimeError("Le dossier n'a pas pu être relu après création.")
        return created

    def list_cases(self, analyst_id: str | None = None) -> list[dict]:
        if analyst_id is None:
            rows = self.conn.execute("SELECT * FROM cases ORDER BY updated_at DESC, case_id DESC").fetchall()
        else:
            rows = self.conn.execute(
                "SELECT * FROM cases WHERE analyst_id = ? ORDER BY updated_at DESC, case_id DESC",
                (analyst_id,),
            ).fetchall()
        return [self._case_payload(dict(row)) for row in rows]

    def get_case(self, case_id: int) -> dict | None:
        row = self.conn.execute("SELECT * FROM cases WHERE case_id = ?", (case_id,)).fetchone()
        return self._case_payload(dict(row)) if row else None

    def get_case_for_alert(self, alert_id: int) -> dict | None:
        row = self.conn.execute(
            """
            SELECT c.* FROM cases c
            JOIN case_alerts ca ON ca.case_id = c.case_id
            WHERE ca.alert_id = ?
            """,
            (alert_id,),
        ).fetchone()
        return self._case_payload(dict(row)) if row else None

    def add_case_event(self, case_id: int, analyst_id: str, action: str, detail: str) -> dict:
        current = self.get_case(case_id)
        if current is None:
            raise KeyError("Dossier introuvable.")
        if current["status"] == "closed" and action != "note":
            raise ValueError("Un dossier clôturé n'accepte plus de changement d'état.")
        next_status = {
            "assign": "assigned",
            "start": "investigating",
            "escalate": "escalated",
            "close": "closed",
            "note": current["status"],
        }.get(action)
        if next_status is None:
            raise ValueError("Action de dossier inconnue.")
        now = _now()
        owner = analyst_id if action == "assign" else current.get("analyst_id")
        with self.conn:
            self.conn.execute(
                """
                INSERT INTO case_events (case_id, analyst_id, action, detail, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (case_id, analyst_id, action, detail, now),
            )
            self.conn.execute(
                """
                UPDATE cases
                SET status = ?, analyst_id = ?, updated_at = ?
                WHERE case_id = ?
                """,
                (next_status, owner, now, case_id),
            )
        updated = self.get_case(case_id)
        if updated is None:
            raise RuntimeError("Le dossier n'a pas pu être relu.")
        return updated

    def _case_payload(self, row: dict) -> dict:
        case_id = int(row["case_id"])
        alerts = self.conn.execute(
            "SELECT alert_id FROM case_alerts WHERE case_id = ? ORDER BY alert_id",
            (case_id,),
        ).fetchall()
        events = self.conn.execute(
            "SELECT * FROM case_events WHERE case_id = ? ORDER BY event_id ASC",
            (case_id,),
        ).fetchall()
        payload = dict(row)
        payload["alert_ids"] = [int(item["alert_id"]) for item in alerts]
        payload["events"] = [dict(item) for item in events]
        return payload
