"""Authentification par clé d'API, réservée aux appels de service."""

from __future__ import annotations

import secrets

from fastapi import Header, HTTPException

from aml.serving.settings import api_keys


def api_key_matches(x_api_key: str) -> bool:
    keys = api_keys()
    if not keys:
        return False
    matched = False
    for key in keys:
        if len(key) == len(x_api_key) and secrets.compare_digest(x_api_key, key):
            matched = True
    return matched


def require_api_key(x_api_key: str | None = Header(default=None, alias="X-API-Key")) -> str:
    if not x_api_key or not api_key_matches(x_api_key):
        raise HTTPException(status_code=401, detail="Clé d'API absente ou invalide.")
    return x_api_key
