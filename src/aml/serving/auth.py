"""Sessions, rôles et contrôle d'accès de la console."""

from __future__ import annotations

import os
import re
import secrets
from dataclasses import dataclass
from pathlib import Path

from fastapi import Cookie, Header, HTTPException, Request

from aml.serving.identity_store import IdentityStore
from aml.serving.security import api_key_matches
from aml.serving.settings import db_path, load_local_env

USERNAME_RE = re.compile(r"^[A-Za-z0-9._-]{3,64}$")
SESSION_COOKIE = "aml_session"
ROLE_RANK = {"analyst": 1, "supervisor": 2, "admin": 3, "service": 3}


@dataclass(frozen=True)
class Principal:
    username: str
    role: str
    auth: str

    @property
    def actor(self) -> str:
        return self.username


def validate_username(username: str) -> str:
    value = username.strip()
    if not USERNAME_RE.match(value):
        raise ValueError("Identifiant invalide.")
    return value


def validate_password(password: str) -> str:
    if len(password) < 8 or len(password) > 128:
        raise ValueError("Le mot de passe doit contenir entre 8 et 128 caractères.")
    return password


def identity_store() -> IdentityStore:
    path = db_path()
    if str(path) != ":memory:" and not Path(path).exists():
        raise HTTPException(
            status_code=503,
            detail="Base absente. Lancez python scripts/init_db.py puis le scoring quotidien.",
        )
    from aml.alerts.db import init_db

    init_db(path)
    return IdentityStore(path)


def seed_demo_users(path: str | Path) -> None:
    """Crée les comptes de démonstration seulement si AML_DEMO_USERS=1. Aucun secret n'est écrit dans Git."""
    load_local_env()
    if os.environ.get("AML_DEMO_USERS", "").strip() != "1":
        return
    store = IdentityStore(path)
    defaults = (
        ("analyste-demo", os.environ.get("AML_DEMO_ANALYST_PASSWORD", "aml-demo"), "analyst"),
        ("superviseur-demo", os.environ.get("AML_DEMO_SUPERVISOR_PASSWORD", "aml-super"), "supervisor"),
        ("admin-demo", os.environ.get("AML_DEMO_ADMIN_PASSWORD", "aml-admin1"), "admin"),
    )
    for username, password, role in defaults:
        store.upsert_demo_user(username, password, role)


def _token_from_request(
    authorization: str | None,
    session_cookie: str | None,
) -> str | None:
    if authorization and authorization.lower().startswith("bearer "):
        token = authorization[7:].strip()
        return token or None
    if session_cookie:
        return session_cookie
    return None


def require_console_access(
    request: Request,
    x_api_key: str | None = Header(default=None, alias="X-API-Key"),
    authorization: str | None = Header(default=None),
    aml_session: str | None = Cookie(default=None),
) -> Principal:
    token = _token_from_request(authorization, aml_session)
    store = None
    if token:
        store = identity_store()
        session = store.resolve_session(token)
        if session is None:
            store.write_audit("anonymous", "none", "session", "denied", "session", None)
            raise HTTPException(status_code=401, detail="Session absente ou expirée.")
        principal = Principal(session["username"], session["role"], "session")
        request.state.principal = principal
        return principal
    if x_api_key and api_key_matches(x_api_key):
        principal = Principal("api-service", "service", "api_key")
        request.state.principal = principal
        return principal
    raise HTTPException(status_code=401, detail="Authentification requise.")


def ensure_role(principal: Principal, *roles: str) -> Principal:
    if principal.role == "service" or principal.role in roles:
        return principal
    identity_store().write_audit(principal.username, principal.role, "authorize", "denied", "route", None)
    raise HTTPException(status_code=403, detail="Accès refusé pour ce rôle.")


def actor_name(principal: Principal, submitted: str | None) -> str:
    """L'identité de session prime. La clé de service conserve l'identifiant fourni pour les automates."""
    if principal.auth == "session":
        return principal.username
    value = (submitted or "").strip()
    if not value:
        raise HTTPException(status_code=422, detail="Identifiant analyste obligatoire.")
    return value


def can_view_all_cases(principal: Principal) -> bool:
    return principal.role in {"supervisor", "admin", "service"}


def issue_session(username: str) -> str:
    token = secrets.token_urlsafe(32)
    identity_store().create_session(username, token)
    return token
