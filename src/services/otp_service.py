# -*- coding: utf-8 -*-
"""Facade dịch vụ OTP — điểm import ổn định cho router.

Kho lưu thực tế (in-memory, có hết hạn + chống brute-force) nằm ở
`stores/otp_store.py`. Lớp service giữ routers khỏi phụ thuộc trực tiếp vào store.
"""
from src.stores.otp_store import (  # noqa: F401
    MAX_ATTEMPTS,
    OTP_EXPIRY_SECONDS,
    RESEND_COOLDOWN_SECONDS,
    check,
    cleanup_expired,
    generate,
    seconds_remaining,
    verify,
)
