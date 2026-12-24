"""Connexion, session et administration des accès."""

from __future__ import annotations

from typing import Annotated, Literal

from fastapi import APIRouter, Cookie, Depends, Header, HTTPException, Response
from pydantic import BaseModel, Field

from aml.serving.auth import (
    SESSION_COOKIE,
    Principal,
    ensure_role,
    identity_store,
    issue_session,
    require_console_access,
    validate_password,
    validate_username,
)

router = APIRouter()
CurrentUser = Annotated[Principal, Depends(require_console_access)]


class LoginIn(BaseModel):
    username: str = Field(min_length=3, max_length=64)
    password: str = Field(min_length=8, max_length=128)


class UserIn(BaseModel):
    username: str = Field(min_length=3, max_length=64)
    password: str = Field(min_length=8, max_length=128)
    role: Literal["analyst", "supervisor", "admin"]


class RoleIn(BaseModel):
    role: Literal["analyst", "supervisor", "admin"]


class ActiveIn(BaseModel):
    active: bool


class SettingIn(BaseModel):
    value: str = Field(min_length=1, max_length=16)


def _set_session_cookie(response: Response, token: str) -> None:
    hours = identity_store().session_hours()
    response.set_cookie(
        SESSION_COOKIE,
        token,
        httponly=True,
        samesite="lax",
        secure=False,
        max_age=hours * 3600,
        path="/",
    )


@router.post("/v1/auth/login")
def login(payload: LoginIn, response: Response) -> dict:
    store = identity_store()
    try:
        username = validate_username(payload.username)
        password = validate_password(payload.password)
    except ValueError as exc:
        store.write_audit("anonymous", "none", "login", "failure", "session", None)
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    user = store.authenticate(username, password)
    if user is None:
        store.write_audit(username, "none", "login", "failure", "session", None)
        raise HTTPException(status_code=401, detail="Identifiant ou mot de passe invalide.")
    token = issue_session(username)
    _set_session_cookie(response, token)
    store.write_audit(username, str(user["role"]), "login", "success", "session", None)
    return {"username": username, "role": user["role"]}


@router.post("/v1/auth/logout")
def logout(
    response: Response,
    principal: CurrentUser,
    authorization: str | None = Header(default=None),
    aml_session: str | None = Cookie(default=None),
) -> dict:
    token = None
    if authorization and authorization.lower().startswith("bearer "):
        token = authorization[7:].strip()
    elif aml_session:
        token = aml_session
    if token:
        identity_store().revoke_session(token)
    response.delete_cookie(SESSION_COOKIE, path="/")
    identity_store().write_audit(principal.username, principal.role, "logout", "success", "session", None)
    return {"status": "ok"}


@router.get("/v1/auth/me")
def me(principal: CurrentUser) -> dict:
    return {"username": principal.username, "role": principal.role, "auth": principal.auth}


@router.get("/v1/admin/users")
def list_users(principal: CurrentUser) -> dict:
    ensure_role(principal, "admin")
    return {"items": identity_store().list_users()}


@router.post("/v1/admin/users")
def create_user(payload: UserIn, principal: CurrentUser) -> dict:
    ensure_role(principal, "admin")
    store = identity_store()
    try:
        username = validate_username(payload.username)
        password = validate_password(payload.password)
        created = store.create_user(username, password, payload.role)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=409, detail="Utilisateur déjà présent ou invalide.") from exc
    store.write_audit(principal.username, principal.role, "user_create", "success", "user", username)
    return created


@router.post("/v1/admin/users/{username}/role")
def change_role(username: str, payload: RoleIn, principal: CurrentUser) -> dict:
    ensure_role(principal, "admin")
    store = identity_store()
    try:
        updated = store.set_role(validate_username(username), payload.role)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Utilisateur introuvable.") from exc
    store.write_audit(principal.username, principal.role, "role_change", "success", "user", username)
    return updated


@router.post("/v1/admin/users/{username}/active")
def change_active(username: str, payload: ActiveIn, principal: CurrentUser) -> dict:
    ensure_role(principal, "admin")
    store = identity_store()
    try:
        updated = store.set_active(validate_username(username), payload.active)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Utilisateur introuvable.") from exc
    store.write_audit(principal.username, principal.role, "user_active", "success", "user", username)
    return updated


@router.get("/v1/admin/audit")
def list_audit(principal: CurrentUser, limit: int = 100) -> dict:
    ensure_role(principal, "admin")
    bounded = max(1, min(int(limit), 200))
    identity_store().write_audit(principal.username, principal.role, "audit_read", "success", "audit", None)
    return {"items": identity_store().list_audit(bounded)}


@router.get("/v1/admin/settings")
def get_settings(principal: CurrentUser) -> dict:
    ensure_role(principal, "admin")
    store = identity_store()
    return {"session_hours": store.get_setting("session_hours", "8")}


@router.post("/v1/admin/settings/session_hours")
def set_session_hours(payload: SettingIn, principal: CurrentUser) -> dict:
    ensure_role(principal, "admin")
    try:
        hours = int(payload.value)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="Durée de session invalide.") from exc
    if hours < 1 or hours > 24:
        raise HTTPException(status_code=422, detail="La session doit durer entre 1 et 24 heures.")
    store = identity_store()
    store.set_setting("session_hours", str(hours))
    store.write_audit(principal.username, principal.role, "security_setting", "success", "setting", "session_hours")
    return {"session_hours": str(hours)}
