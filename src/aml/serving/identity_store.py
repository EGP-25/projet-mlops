"""Utilisateurs, sessions et journal d'audit en ajout seul."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

from aml.alerts.db import connect, migrate_security
from aml.serving.passwords import hash_password, hash_token, verify_password

ROLES = ("analyst", "supervisor", "admin")


def _now() -> datetime:
    return datetime.now(UTC)


class IdentityStore:
    """Accès identité. Le journal d'audit n'expose ni mise à jour ni suppression."""

    def __init__(self, db_path: str | Path):
        self.db_path = str(db_path)
        self.conn = connect(self.db_path)
        migrate_security(self.conn)
        self.conn.commit()

    def create_user(self, username: str, password: str, role: str) -> dict:
        if role not in ROLES:
            raise ValueError("Rôle inconnu.")
        self.conn.execute(
            """
            INSERT INTO users (username, password_hash, role, active, created_at)
            VALUES (?, ?, ?, 1, ?)
            """,
            (username, hash_password(password), role, _now().isoformat()),
        )
        self.conn.commit()
        return self.get_user(username) or {"username": username, "role": role, "active": 1}

    def upsert_demo_user(self, username: str, password: str, role: str) -> None:
        existing = self.get_user(username)
        if existing is None:
            self.create_user(username, password, role)

    def get_user(self, username: str) -> dict | None:
        row = self.conn.execute(
            "SELECT username, role, active, created_at FROM users WHERE username = ?",
            (username,),
        ).fetchone()
        return dict(row) if row else None

    def list_users(self) -> list[dict]:
        rows = self.conn.execute(
            "SELECT username, role, active, created_at FROM users ORDER BY username"
        ).fetchall()
        return [dict(row) for row in rows]

    def authenticate(self, username: str, password: str) -> dict | None:
        row = self.conn.execute(
            "SELECT username, password_hash, role, active FROM users WHERE username = ?",
            (username,),
        ).fetchone()
        if row is None or int(row["active"]) != 1:
            return None
        if not verify_password(password, str(row["password_hash"])):
            return None
        return {"username": row["username"], "role": row["role"], "active": row["active"]}

    def session_hours(self) -> int:
        row = self.conn.execute(
            "SELECT value FROM security_settings WHERE key = 'session_hours'"
        ).fetchone()
        try:
            hours = int(row["value"]) if row else 8
        except (TypeError, ValueError):
            hours = 8
        return max(1, min(hours, 24))

    def create_session(self, username: str, token: str) -> str:
        expires = _now() + timedelta(hours=self.session_hours())
        self.conn.execute(
            "INSERT INTO sessions (token_hash, username, expires_at, created_at) VALUES (?, ?, ?, ?)",
            (hash_token(token), username, expires.isoformat(), _now().isoformat()),
        )
        self.conn.commit()
        return expires.isoformat()

    def resolve_session(self, token: str) -> dict | None:
        row = self.conn.execute(
            """
            SELECT s.username, s.expires_at, u.role, u.active
            FROM sessions s
            JOIN users u ON u.username = s.username
            WHERE s.token_hash = ?
            """,
            (hash_token(token),),
        ).fetchone()
        if row is None or int(row["active"]) != 1:
            return None
        if str(row["expires_at"]) <= _now().isoformat():
            self.revoke_session(token)
            return None
        return {"username": row["username"], "role": row["role"]}

    def revoke_session(self, token: str) -> None:
        self.conn.execute("DELETE FROM sessions WHERE token_hash = ?", (hash_token(token),))
        self.conn.commit()

    def write_audit(
        self,
        actor: str,
        role: str,
        action: str,
        result: str,
        resource_type: str | None = None,
        resource_id: str | None = None,
    ) -> None:
        self.conn.execute(
            """
            INSERT INTO audit_log (actor, role, action, resource_type, resource_id, result, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (actor, role, action, resource_type, resource_id, result, _now().isoformat()),
        )
        self.conn.commit()

    def list_audit(self, limit: int = 100) -> list[dict]:
        rows = self.conn.execute(
            "SELECT * FROM audit_log ORDER BY event_id DESC LIMIT ?",
            (int(limit),),
        ).fetchall()
        return [dict(row) for row in rows]

    def get_setting(self, key: str, default: str) -> str:
        row = self.conn.execute("SELECT value FROM security_settings WHERE key = ?", (key,)).fetchone()
        return str(row["value"]) if row else default

    def set_role(self, username: str, role: str) -> dict:
        if role not in ROLES:
            raise ValueError("Rôle inconnu.")
        if self.get_user(username) is None:
            raise KeyError("Utilisateur introuvable.")
        self.conn.execute("UPDATE users SET role = ? WHERE username = ?", (role, username))
        self.conn.commit()
        user = self.get_user(username)
        if user is None:
            raise RuntimeError("Utilisateur introuvable après mise à jour.")
        return user

    def set_active(self, username: str, active: bool) -> dict:
        if self.get_user(username) is None:
            raise KeyError("Utilisateur introuvable.")
        self.conn.execute("UPDATE users SET active = ? WHERE username = ?", (1 if active else 0, username))
        self.conn.commit()
        user = self.get_user(username)
        if user is None:
            raise RuntimeError("Utilisateur introuvable après mise à jour.")
        return user

    def set_setting(self, key: str, value: str) -> dict:
        self.conn.execute(
            """
            INSERT INTO security_settings (key, value, updated_at) VALUES (?, ?, ?)
            ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at
            """,
            (key, value, _now().isoformat()),
        )
        self.conn.commit()
        return {"key": key, "value": value}
