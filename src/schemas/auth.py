# -*- coding: utf-8 -*-
"""Pydantic schema cho luồng quản trị (admin)."""
from typing import Optional

from pydantic import BaseModel, Field


class AdminLoginIn(BaseModel):
    username: str = ""
    password: str = ""


class SendResetLinkIn(BaseModel):
    # Chỉ nhận uuid bí danh (server resolve → username) → chống giả mạo mục tiêu (IDOR).
    uuid: str = Field("", description="UUID bí danh của user (không phải username)")


class SettingsIn(BaseModel):
    """Cấu hình nhắc email — chỉ các khóa trong _EDITABLE_SETTINGS được lưu."""
    notify_enabled: Optional[str] = None
    notify_days: Optional[str] = None
    notify_hour: Optional[str] = None
    app_url: Optional[str] = None
