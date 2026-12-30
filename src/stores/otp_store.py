import random
import string
from datetime import datetime, timedelta
from threading import Lock

OTP_EXPIRY_SECONDS      = 300
RESEND_COOLDOWN_SECONDS = 60
MAX_ATTEMPTS            = 5

_store: dict[str, dict] = {}
_lock = Lock()


def _now() -> datetime:
    return datetime.utcnow()


def _is_expired(entry: dict) -> bool:
    return _now() - entry["created_at"] > timedelta(seconds=OTP_EXPIRY_SECONDS)


def generate(username: str) -> tuple[str, str | None]:
    with _lock:
        entry = _store.get(username)
        if entry and not _is_expired(entry):
            elapsed = (_now() - entry["created_at"]).total_seconds()
            remaining_cooldown = RESEND_COOLDOWN_SECONDS - elapsed
            if remaining_cooldown > 0:
                return "", f"Vui lòng chờ {int(remaining_cooldown)} giây trước khi gửi lại"
        otp = "".join(random.choices(string.digits, k=6))
        _store[username] = {"otp": otp, "created_at": _now(), "attempts": 0}
        return otp, None


def check(username: str, otp: str) -> tuple[bool, str]:
    """Kiểm tra OTP hợp lệ nhưng KHÔNG xóa — dùng ở bước xác nhận trước reset."""
    with _lock:
        entry = _store.get(username)
        if not entry:
            return False, "Chưa có mã OTP hoặc đã hết hạn — vui lòng gửi lại"
        if _is_expired(entry):
            del _store[username]
            return False, "Mã OTP đã hết hạn (5 phút) — vui lòng gửi lại"
        entry["attempts"] += 1
        if entry["attempts"] > MAX_ATTEMPTS:
            del _store[username]
            return False, "Nhập sai quá nhiều lần — vui lòng gửi mã mới"
        if entry["otp"] != otp.strip():
            remaining = MAX_ATTEMPTS - entry["attempts"]
            return False, f"Mã OTP không đúng — còn {remaining} lần thử"
        return True, "OK"


def verify(username: str, otp: str) -> tuple[bool, str]:
    with _lock:
        entry = _store.get(username)
        if not entry:
            return False, "Chưa có mã OTP hoặc đã hết hạn — vui lòng gửi lại"
        if _is_expired(entry):
            del _store[username]
            return False, "Mã OTP đã hết hạn (5 phút) — vui lòng gửi lại"
        entry["attempts"] += 1
        if entry["attempts"] > MAX_ATTEMPTS:
            del _store[username]
            return False, "Nhập sai quá nhiều lần — vui lòng gửi mã mới"
        if entry["otp"] != otp.strip():
            remaining = MAX_ATTEMPTS - entry["attempts"]
            return False, f"Mã OTP không đúng — còn {remaining} lần thử"
        del _store[username]
        return True, "OK"


def seconds_remaining(username: str) -> int:
    with _lock:
        entry = _store.get(username)
        if not entry or _is_expired(entry):
            return 0
        elapsed = (_now() - entry["created_at"]).total_seconds()
        return max(0, int(OTP_EXPIRY_SECONDS - elapsed))


def cleanup_expired() -> None:
    with _lock:
        expired = [u for u, e in _store.items() if _is_expired(e)]
        for u in expired:
            del _store[u]
