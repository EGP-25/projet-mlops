"""Masquage d'affichage. Ce n'est pas une anonymisation."""

from __future__ import annotations


def mask_account(account_id: str) -> str:
    """Masque un identifiant de compte pour les listes. L'identifiant complet reste en base."""
    value = str(account_id)
    if len(value) <= 4:
        return "••••"
    return f"•••• {value[-4:]}"


def public_list_alert(row: dict) -> dict:
    """Prépare une alerte de liste avec identifiant masqué pour l'affichage."""
    item = dict(row)
    account_id = str(item.get("account_id", ""))
    item["account_masked"] = mask_account(account_id)
    return item


def public_account_summary(row: dict) -> dict:
    item = dict(row)
    item["account_masked"] = mask_account(str(item.get("account_id", "")))
    return item
