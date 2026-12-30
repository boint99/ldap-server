# -*- coding: utf-8 -*-
"""Facade dịch vụ token link đổi mật khẩu + tiện ích dựng URL.

Kho lưu thực tế (SHA-256 của token, in-memory, single-use, có TTL) nằm ở
`stores/token_store.py`.
"""
from src.core import database as db
from src.core.config import AppConfig
from src.stores.token_store import (  # noqa: F401
    RESEND_COOLDOWN_SECONDS,
    cleanup_expired,
    consume,
    cooldown,
    create,
    verify,
)


def reset_link_url(raw_token: str) -> str:
    """Dựng URL trang đổi mật khẩu kèm token (ưu tiên app_url trong settings)."""
    base = (db.get_setting("app_url") or AppConfig.APP_URL).rstrip("/")
    return f"{base}/dat-lai-mat-khau?token={raw_token}"
