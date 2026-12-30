# -*- coding: utf-8 -*-
"""Lớp bảo mật dùng chung: kiểm tra độ mạnh mật khẩu, mã hóa unicodePwd,
ánh xạ lỗi LDAP → thông báo an toàn, che email trong log, và lỗi API chuẩn.

Nguyên tắc (xem skill security-rules):
- KHÔNG log/lưu mật khẩu, OTP, token, email đầy đủ ở bất kỳ đâu.
- Thông báo lỗi cho người dùng KHÔNG lộ chi tiết kỹ thuật nhạy cảm.
"""
import re
from datetime import datetime, timedelta

from src.core import database as db

# --------------------------------------------------------------------------- #
#  Lỗi API chuẩn — handler ở app.py sẽ trả {success, message} + HTTP status.
#  Dùng cho dependency (require_admin/require_internal_ip) để "short-circuit".
# --------------------------------------------------------------------------- #
class APIError(Exception):
    def __init__(self, status_code: int, message: str, **extra):
        super().__init__(message)
        self.status_code = status_code
        self.message = message
        self.extra = extra          # trường bổ sung ghép vào body (vd source/data)


# --------------------------------------------------------------------------- #
#  Phiên admin — ngưỡng thời gian
# --------------------------------------------------------------------------- #
# Hết phiên admin khi không hoạt động quá ngần này (idle timeout)
ADMIN_IDLE_TIMEOUT_SECONDS = 15 * 60   # 15 phút
# Tái kiểm tra tài khoản với AD (còn bật? còn quyền admin?) tối đa mỗi ngần này giây
ADMIN_REAUTH_INTERVAL_SECONDS = 60     # 1 phút


# --------------------------------------------------------------------------- #
#  Mã hóa mật khẩu cho AD (unicodePwd)
# --------------------------------------------------------------------------- #
def encode_pw(pw: str) -> bytes:
    return f'"{pw}"'.encode("utf-16-le")


# --------------------------------------------------------------------------- #
#  Kiểm tra độ mạnh mật khẩu
# --------------------------------------------------------------------------- #
_COMMON_WEAK = [
    "1234", "12345", "123456", "1234567", "12345678", "123456789", "1234567890",
    "4321", "54321", "654321", "7654321", "87654321", "987654321", "0987654321",
    "1111", "2222", "3333", "4444", "5555", "6666", "7777", "8888", "9999",
    "0000", "111111", "000000", "aaaaaa", "password", "passw0rd",
    "abcd", "abcde", "abcdef", "qwerty", "qwertyui", "azerty",
    "iloveyou", "admin", "123123", "696969", "abc123",
]


def _has_sequence(s: str, min_len: int = 4) -> bool:
    s = s.lower()
    for i in range(len(s) - min_len + 1):
        chunk = s[i:i + min_len]
        diffs = [ord(chunk[j + 1]) - ord(chunk[j]) for j in range(min_len - 1)]
        if all(d == 1 for d in diffs) or all(d == -1 for d in diffs):
            return True
    return False


def validate_password(password: str, username: str,
                      email: str = "", display_name: str = "",
                      min_length: int = 8) -> str | None:
    # Policy app (admin đặt) là SÀN tối thiểu 8; nếu AD yêu cầu dài hơn thì theo AD
    min_len = max(8, min_length or 0)
    if len(password) < min_len:
        return f"Mật khẩu phải có ít nhất {min_len} ký tự"

    pw_lower = password.lower()

    for weak in _COMMON_WEAK:
        if weak in pw_lower:
            return f"Mật khẩu không được chứa chuỗi dễ đoán (ví dụ: {weak})"

    if _has_sequence(password):
        return "Mật khẩu không được chứa chuỗi liên tiếp (ví dụ: 1234, abcd)"

    if username.lower() in pw_lower:
        return "Mật khẩu không được chứa tên đăng nhập"

    if email:
        local = email.split("@")[0].lower()
        if len(local) >= 3 and local in pw_lower:
            return "Mật khẩu không được chứa phần tên trong địa chỉ email"

    if display_name:
        for part in display_name.split():
            if len(part) >= 3 and part.lower() in pw_lower:
                return "Mật khẩu không được chứa họ hoặc tên của bạn"

    checks = [(r"[A-Z]", "chữ hoa"), (r"[a-z]", "chữ thường"),
              (r"[0-9]", "chữ số"), (r"[^A-Za-z0-9]", "ký tự đặc biệt")]
    missing = [label for pattern, label in checks if not re.search(pattern, password)]
    if missing:
        return f"Mật khẩu phải chứa: {', '.join(missing)}"
    return None


def effective_min_length() -> int:
    """Độ dài tối thiểu hiệu lực = max(policy app = 8, minPwdLength của AD đã cache)."""
    try:
        return max(8, int(db.get_setting("pol_min_length") or 0))
    except (ValueError, TypeError):
        return 8


# FILETIME: số 100ns giữa 1601-01-01 và Unix epoch
_EPOCH_DIFF = 116444736000000000


def min_age_remaining_days(pwd_last_set: int) -> int:
    """Số ngày còn phải chờ theo 'minimum password age' của AD (0 = đổi được ngay).

    Dùng pwdLastSet đã cache — KHÔNG cần và KHÔNG lưu mật khẩu."""
    try:
        min_age = int(db.get_setting("pol_min_age_days") or 0)
    except (ValueError, TypeError):
        min_age = 0
    if not min_age or not pwd_last_set:
        return 0
    try:
        changed = datetime.utcfromtimestamp((pwd_last_set - _EPOCH_DIFF) / 10_000_000)
    except (OSError, OverflowError, ValueError):
        return 0
    allowed = changed + timedelta(days=min_age)
    now = datetime.utcnow()
    if allowed <= now:
        return 0
    return (allowed - now).days + 1


# --------------------------------------------------------------------------- #
#  Ánh xạ lỗi LDAP → thông báo an toàn
# --------------------------------------------------------------------------- #
# Mã lỗi sub-code của AD khi bind thất bại (nằm trong "...data XXX...")
_BIND_ERROR_MESSAGES = {
    "525": "Tài khoản không tồn tại",
    "52e": "Mật khẩu hiện tại không đúng",
    "530": "Không được phép đăng nhập vào thời điểm này",
    "531": "Không được phép đăng nhập từ máy trạm này",
    "532": "Mật khẩu đã hết hạn — vui lòng dùng chức năng \"Quên mật khẩu\"",
    "533": "Tài khoản đã bị vô hiệu hóa",
    "701": "Tài khoản đã hết hạn sử dụng",
    "773": "Tài khoản bắt buộc đổi mật khẩu — vui lòng dùng chức năng \"Quên mật khẩu\"",
    "775": "Tài khoản đang bị khóa (đăng nhập sai quá nhiều lần)",
}


def bind_subcode(result_message: str) -> str:
    """Trích sub-code (vd '52e' từ 'data 52e') trong thông báo lỗi bind của AD."""
    m = re.search(r"data\s+([0-9a-fA-F]+)", result_message or "")
    return m.group(1).lower() if m else ""


def bind_error_message(result_message: str) -> str:
    """Sub-code lỗi bind → câu tiếng Việt (mặc định: sai mật khẩu)."""
    return _BIND_ERROR_MESSAGES.get(bind_subcode(result_message), "Mật khẩu hiện tại không đúng")


# Tài khoản AD đã bị vô hiệu hóa (cờ ACCOUNTDISABLE) — thông báo chung cho user
DISABLED_MSG = "Tài khoản đã bị vô hiệu hóa, vui lòng liên hệ quản trị viên."

# Thông báo chung khi bị CHÍNH SÁCH AD từ chối (không lộ chi tiết kỹ thuật cho user)
POLICY_DENY_MSG = ("Chính sách bảo mật của hệ thống không cho phép đổi mật khẩu lúc này. "
                   "Vui lòng liên hệ quản trị viên.")


def is_disabled(user: dict) -> bool:
    """True nếu user AD đang bị vô hiệu hóa (userAccountControl & ACCOUNTDISABLE)."""
    return bool(user and (user.get("uac", 0) & 0x0002))


def map_ldap_error(description: str, result: dict) -> str:
    code_map = {
        "invalidCredentials":       "Thông tin xác thực admin không đúng",
        "unwillingToPerform":       "Máy chủ từ chối — kiểm tra cấu hình SSL/LDAPS",
        "constraintViolation":      "Mật khẩu không đáp ứng policy của AD",
        "insufficientAccessRights": "Tài khoản admin không có quyền reset password",
        "noSuchObject":             "Không tìm thấy user trên AD",
    }
    if description in code_map:
        return code_map[description]
    info = result.get("message", "")
    return f"Lỗi LDAP: {description}" + (f" — {info}" if info else "")


def map_change_error(result: dict) -> str:
    desc = result.get("description", "") or ""
    msg = result.get("message", "") or ""
    # Lỗi do CHÍNH SÁCH AD (lịch sử / độ phức tạp / tuổi tối thiểu) → báo gọn
    if "0000052D" in msg or desc in ("constraintViolation", "insufficientAccessRights"):
        return POLICY_DENY_MSG
    return map_ldap_error(desc, result)


# --------------------------------------------------------------------------- #
#  Che email trong chuỗi trước khi ghi log/DB
# --------------------------------------------------------------------------- #
_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")


def scrub(text) -> str | None:
    """Che mọi địa chỉ email trong chuỗi trước khi ghi ra log/DB.

    Dùng cho các thông báo lỗi (vd lỗi SMTP có thể chứa email người nhận) để bảo
    đảm thông tin nhạy cảm KHÔNG được lưu ở bất kỳ đâu.
    """
    if not text:
        return text
    return _EMAIL_RE.sub("<email đã ẩn>", str(text))


def mask_email(email: str) -> str:
    """Che một phần email để hiển thị cho người dùng: bo***@domain."""
    at = email.find("@")
    if at <= 0:
        return "***"
    visible = email[:2] if at > 2 else email[:1]
    return visible + "*" * max(1, at - 2) + email[at:]
