"""Masquage des identifiants de comptes."""

from aml.privacy.masking import mask_account, public_list_alert


def test_mask_account_keeps_only_suffix() -> None:
    assert mask_account("ACC-123456") == "•••• 3456"
    assert mask_account("AB") == "••••"
    assert "ACC-123456" not in mask_account("ACC-123456")


def test_list_alert_exposes_masked_identifier() -> None:
    item = public_list_alert({"account_id": "ACC-998877", "alert_id": 1})
    assert item["account_masked"] == "•••• 8877"
    assert item["account_id"] == "ACC-998877"
