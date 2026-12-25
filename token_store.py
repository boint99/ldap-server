# -*- coding: utf-8 -*-
"""Lưu token đổi mật khẩu qua link (in-memory, có hết hạn).

Chỉ lưu SHA-256 của token, không lưu raw token. Dùng cho:
  - 11a: user tự yêu cầu link đổi mật khẩu (TTL 30 phút)
  - 11b: admin gửi link đổi mật khẩu cho user (TTL 60 phút)
"""
import hashlib
import secrets
from datetime import datetime, timedelta
from threading import Lock

RESEND_COOLDOWN_SECONDS = 60

# key = sha256(raw_token) → { username, created_at, expires_at }
_store: dict[str, dict] = {}
# username → thời điểm tạo token gần nhất (cho cooldown)
_last_request: dict[str, datetime] = {}
_lock = Lock()


def _now() -> datetime:
    return datetime.utcnow()


def _hash(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def cooldown(username: str) -> int:
    """Số giây còn phải chờ trước khi được tạo link mới (0 = tạo được ngay)."""
    with _lock:
        last = _last_request.get(username)
        if not last:
            return 0
        elapsed = (_now() - last).total_seconds()
        return max(0, int(RESEND_COOLDOWN_SECONDS - elapsed))


def create(username: str, ttl_seconds: int = 1800) -> str:
    """Tạo token mới cho username, trả về raw token (gửi trong link)."""
    raw = secrets.token_urlsafe(32)
    with _lock:
        _store[_hash(raw)] = {
            "username":   username,
            "created_at": _now(),
            "expires_at": _now() + timedelta(seconds=ttl_seconds),
        }
        _last_request[username] = _now()
    return raw


def verify(raw_token: str) -> str | None:
    """Kiểm tra token hợp lệ, KHÔNG xóa — dùng khi mở trang để xác nhận."""
    with _lock:
        entry = _store.get(_hash(raw_token))
        if not entry:
            return None
        if _now() > entry["expires_at"]:
            del _store[_hash(raw_token)]
            return None
        return entry["username"]


def consume(raw_token: str) -> str | None:
    """Kiểm tra token + XÓA (single-use) — dùng khi reset mật khẩu thật."""
    with _lock:
        key = _hash(raw_token)
        entry = _store.get(key)
        if not entry:
            return None
        del _store[key]
        if _now() > entry["expires_at"]:
            return None
        return entry["username"]


def cleanup_expired() -> None:
    with _lock:
        expired = [k for k, e in _store.items() if _now() > e["expires_at"]]
        for k in expired:
            del _store[k]
