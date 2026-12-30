# -*- coding: utf-8 -*-
import logging
import re
import secrets
import time
from datetime import datetime, timedelta
from functools import wraps

from flask import Flask, jsonify, request, session
from flask_cors import CORS
from ldap3 import ALL, MODIFY_ADD, MODIFY_DELETE, MODIFY_REPLACE, Connection, Server, Tls

import threading

import otp_store
import token_store
import mailer
import db
import ldap_service
from config import AppConfig, LDAPConfig

app = Flask(__name__)
app.config.update(
    SECRET_KEY=AppConfig.SECRET_KEY,
    PERMANENT_SESSION_LIFETIME=timedelta(hours=AppConfig.SESSION_HOURS),
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    # SESSION_COOKIE_SECURE=True khi chạy HTTPS
)
# supports_credentials để gửi cookie session; production qua IIS là same-origin
CORS(app, supports_credentials=True, origins=AppConfig.CORS_ORIGINS)

logging.basicConfig(level=logging.INFO,
                    format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger(__name__)

# Hết phiên admin khi không hoạt động quá ngần này (idle timeout)
ADMIN_IDLE_TIMEOUT_SECONDS = 15 * 60   # 15 phút

# Tái kiểm tra tài khoản với AD (còn bật? còn quyền admin?) tối đa mỗi ngần này giây
# cho mỗi phiên — thu hồi truy cập khi user bị disable / rớt nhóm mà phiên vẫn còn.
ADMIN_REAUTH_INTERVAL_SECONDS = 60     # 1 phút

# Khởi tạo SQLite ở cấp module để chạy cả khi `python app.py` lẫn khi waitress import `app:app`
db.init_db()
db.log_event("system.startup", actor="system", status="info",
             detail="Khởi động backend")


def _warm_user_cache() -> None:
    """Nạp cache AD lúc khởi động + ghi nhật ký kết quả."""
    count = ldap_service.refresh_cache()
    if count < 0:
        db.log_event("cache.refresh", actor="system", status="fail",
                     detail="không kết nối được AD khi khởi động")
    else:
        db.log_event("cache.refresh", actor="system", status="success",
                     detail=f"nạp cache lúc khởi động: {count} user")


# Nạp cache user AD trong thread nền (non-fatal, không block startup/serving)
threading.Thread(target=_warm_user_cache, name="warm-user-cache",
                 daemon=True).start()

# Khởi động APScheduler gửi email nhắc hết hạn (non-fatal)
try:
    import scheduler as _scheduler_mod
    _scheduler_mod.start_scheduler(app)
except Exception as _exc:
    logger.warning("Không thể khởi động scheduler: %s", _exc)


def require_internal_ip(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if not AppConfig.ALLOWED_IPS:
            return f(*args, **kwargs)
        if request.remote_addr not in AppConfig.ALLOWED_IPS:
            db.log_event("access.denied_ip", status="warn", ip=request.remote_addr,
                         target=request.path, detail="IP ngoài danh sách cho phép")
            return jsonify({"success": False, "message": "Truy cập bị từ chối"}), 403
        return f(*args, **kwargs)
    return decorated


def _account_still_valid_live(username: str) -> tuple[bool, str]:
    """Tái kiểm tra tài khoản TRỰC TIẾP với AD (không qua cache) cho phiên đang mở:
    còn tồn tại? chưa bị khóa (ACCOUNTDISABLE)? còn quyền admin (nhóm/user)?

    Trả (ok, lý do). Lỗi AD (DC chập chờn) → fail-open có cảnh báo: KHÔNG tự khóa
    admin đang làm việc, nhưng ghi log để rà soát. Cache được đồng bộ lại khi đọc OK."""
    try:
        conn = _get_connection()
        try:
            user = _find_user(conn, username)
            if not user:
                return False, "tài khoản không còn tồn tại"
            if user["uac"] & 0x0002:
                return False, "tài khoản đã bị khóa"
            if not ldap_service._is_authorized_admin(conn, user["username"]):
                return False, "không còn quyền admin"
            db.upsert_user(user)   # giữ cache nhất quán với AD
            return True, ""
        finally:
            conn.unbind()
    except Exception as exc:
        logger.warning("re-auth AD lookup lỗi | user=%s | %s", username, exc)
        return True, ""   # fail-open (đã log) — tránh tự khóa khi DC lỗi


def require_admin(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        username = session.get("admin_user")
        sid = session.get("sid")
        if not username:
            db.log_event("access.denied_auth", status="warn", ip=request.remote_addr,
                         target=request.path, detail="chưa đăng nhập")
            return jsonify({"success": False, "message": "Chưa đăng nhập"}), 401

        # Đối chiếu phiên server-side: phát hiện bị thay thế (đăng nhập nơi khác)
        sess = db.get_admin_session(username)
        if not sess or sess["session_id"] != sid:
            session.clear()
            db.log_event("access.denied_auth", actor=username, status="warn",
                         ip=request.remote_addr, target=request.path,
                         detail="phiên không hợp lệ hoặc đã bị thay thế")
            return jsonify({"success": False,
                            "message": "Phiên đã kết thúc hoặc tài khoản đã đăng nhập ở nơi khác"}), 401

        # Idle timeout: quá lâu không hoạt động → hủy phiên
        if time.time() - sess["last_seen"] > ADMIN_IDLE_TIMEOUT_SECONDS:
            db.delete_admin_session(username)
            session.clear()
            db.log_event("admin.session_timeout", actor=username, status="info",
                         ip=request.remote_addr,
                         detail=f"hết phiên do nhàn rỗi > {ADMIN_IDLE_TIMEOUT_SECONDS // 60} phút")
            return jsonify({"success": False,
                            "message": "Phiên hết hạn do không hoạt động, vui lòng đăng nhập lại"}), 401

        # Tái kiểm tra với AD (throttle): thu hồi phiên nếu user bị disable / rớt quyền
        now = time.time()
        if now - session.get("last_auth_check", 0) > ADMIN_REAUTH_INTERVAL_SECONDS:
            ok, reason = _account_still_valid_live(username)
            if not ok:
                db.delete_admin_session(username)
                session.clear()
                db.log_event("access.denied_auth", actor=username, status="warn",
                             ip=request.remote_addr, target=request.path,
                             detail=f"thu hồi truy cập: {reason}")
                return jsonify({"success": False,
                                "message": f"Truy cập đã bị thu hồi ({reason}). Vui lòng đăng nhập lại."}), 403
            session["last_auth_check"] = now

        # Còn hạn → trượt mốc nhàn rỗi
        db.touch_admin_session(username, sid)
        return f(*args, **kwargs)
    return decorated


def _get_connection() -> Connection:
    """Kết nối bằng tài khoản dịch vụ CHỈ-ĐỌC (bind + tra cứu + đọc policy)."""
    tls = Tls(validate=LDAPConfig.ssl_context())
    server = Server(LDAPConfig.SERVER, port=LDAPConfig.PORT,
                    use_ssl=LDAPConfig.USE_SSL, tls=tls, get_info=ALL)
    return Connection(server, LDAPConfig.READ_DN, LDAPConfig.READ_PASSWORD, auto_bind=True)


def _get_reset_connection() -> Connection:
    """Kết nối bằng tài khoản dịch vụ CHỈ-RESET — chỉ dùng cho MODIFY unicodePwd.

    Tách khỏi tài khoản đọc để áp least-privilege: account này chỉ cần quyền
    'Reset Password' (+ ghi pwdLastSet) trên OU chứa user, không cần đọc gì.
    get_info=None vì MODIFY bằng bytes thô không cần schema."""
    tls = Tls(validate=LDAPConfig.ssl_context())
    server = Server(LDAPConfig.SERVER, port=LDAPConfig.PORT,
                    use_ssl=LDAPConfig.USE_SSL, tls=tls, get_info=None)
    return Connection(server, LDAPConfig.RESET_DN, LDAPConfig.RESET_PASSWORD, auto_bind=True)


def _find_user(conn: Connection, username: str) -> dict | None:
    safe_username = re.sub(r"[\\*()\x00/]", "", username)
    conn.search(LDAPConfig.BASE_DN, f"(sAMAccountName={safe_username})",
                attributes=["sAMAccountName", "distinguishedName", "displayName",
                            "mail", "userAccountControl", "pwdLastSet",
                            "department", "title"])
    if not conn.entries:
        return None
    entry = conn.entries[0]
    return {
        "username":      str(entry.sAMAccountName) if entry.sAMAccountName else username,
        "dn":            str(entry.distinguishedName),
        "display_name":  str(entry.displayName) if entry.displayName else username,
        "mail":          str(entry.mail) if entry.mail else "",
        "uac":           int(entry.userAccountControl.value) if entry.userAccountControl else 0,
        "pwd_last_set":  _raw_filetime(entry.pwdLastSet),
        "department":    str(entry.department) if entry.department else "",
        "title":         str(entry.title) if entry.title else "",
    }


def _raw_filetime(attr) -> int:
    """Lấy FILETIME nguyên thủy (ldap3 có thể format pwdLastSet thành datetime)."""
    try:
        return int(attr.raw_values[0])
    except (AttributeError, IndexError, ValueError, TypeError):
        return 0


def _lookup_user(username: str) -> dict | None:
    """Đọc user từ cache trước; miss thì query AD 1 lần rồi nạp vào cache."""
    cached = db.get_cached_user(username)
    if cached:
        return cached
    conn = _get_connection()
    user = _find_user(conn, username)
    conn.unbind()
    if user:
        db.upsert_user(user)
    return user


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


def _validate_password(password: str, username: str,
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


def _reset_ad_password(user_dn: str, new_password: str) -> tuple[bool, dict]:
    """Reset MK (admin) bằng tài khoản dịch vụ CHỈ-RESET. Tự mở & đóng kết nối.

    Trả (ok, ldap_result) — tách kết nối reset khỏi kết nối đọc để least-privilege."""
    conn = _get_reset_connection()
    try:
        ok = conn.modify(user_dn, {"unicodePwd": [(MODIFY_REPLACE, [_encode_pw(new_password)])]})
        return ok, dict(conn.result)
    finally:
        conn.unbind()


def _encode_pw(pw: str) -> bytes:
    return f'"{pw}"'.encode("utf-16-le")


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


def _bind_subcode(result_message: str) -> str:
    """Trích sub-code (vd '52e' từ 'data 52e') trong thông báo lỗi bind của AD."""
    m = re.search(r"data\s+([0-9a-fA-F]+)", result_message or "")
    return m.group(1).lower() if m else ""


def _bind_error_message(result_message: str) -> str:
    """Sub-code lỗi bind → câu tiếng Việt (mặc định: sai mật khẩu)."""
    return _BIND_ERROR_MESSAGES.get(_bind_subcode(result_message), "Mật khẩu hiện tại không đúng")


# Tài khoản AD đã bị vô hiệu hóa (cờ ACCOUNTDISABLE) — thông báo chung cho user
_DISABLED_MSG = "Tài khoản đã bị vô hiệu hóa, vui lòng liên hệ quản trị viên."


def _is_disabled(user: dict) -> bool:
    """True nếu user AD đang bị vô hiệu hóa (userAccountControl & ACCOUNTDISABLE)."""
    return bool(user and (user.get("uac", 0) & 0x0002))


# Thông báo chung khi bị CHÍNH SÁCH AD từ chối (không lộ chi tiết kỹ thuật cho user)
_POLICY_DENY_MSG = ("Chính sách bảo mật của hệ thống không cho phép đổi mật khẩu lúc này. "
                    "Vui lòng liên hệ quản trị viên.")


def _map_change_error(result: dict) -> str:
    desc = result.get("description", "") or ""
    msg = result.get("message", "") or ""
    # Lỗi do CHÍNH SÁCH AD (lịch sử / độ phức tạp / tuổi tối thiểu) → báo gọn
    if "0000052D" in msg or desc in ("constraintViolation", "insufficientAccessRights"):
        return _POLICY_DENY_MSG
    return _map_ldap_error(desc, result)


# FILETIME: số 100ns giữa 1601-01-01 và Unix epoch
_EPOCH_DIFF = 116444736000000000


def _effective_min_length() -> int:
    """Độ dài tối thiểu hiệu lực = max(policy app = 8, minPwdLength của AD đã cache)."""
    try:
        return max(8, int(db.get_setting("pol_min_length") or 0))
    except (ValueError, TypeError):
        return 8


def _min_age_remaining_days(pwd_last_set: int) -> int:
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


def _reset_for_username(username: str, new_password: str, ip: str) -> tuple[dict, int]:
    """Tìm user (live) → validate → reset AD → ghi log. Trả về (json, http_status)."""
    try:
        conn = _get_connection()
        user = _find_user(conn, username)
        if not user:
            conn.unbind()
            return {"success": False, "message": f"Không tìm thấy user: {username}"}, 404
        db.upsert_user(user)

        if _is_disabled(user):
            conn.unbind()
            db.log_reset(username, ip, "fail", reason="tài khoản đã bị vô hiệu hóa")
            return {"success": False, "message": _DISABLED_MSG}, 403

        pw_error = _validate_password(new_password, username, user["mail"],
                                     user["display_name"], _effective_min_length())
        if pw_error:
            conn.unbind()
            db.log_reset(username, ip, "fail", reason=pw_error)
            return {"success": False, "message": pw_error}, 400

        user_dn = user["dn"]
        conn.unbind()                                  # xong phần ĐỌC
        success, ldap_result = _reset_ad_password(user_dn, new_password)  # GHI = account reset

        if success:
            logger.info("Password reset SUCCESS | user=%s | ip=%s", username, ip)
            db.log_reset(username, ip, "success")
            return {"success": True,
                    "message": f"Đã reset mật khẩu cho {user['display_name']} ({username})"}, 200

        message = _map_ldap_error(ldap_result.get("description", ""), ldap_result)
        logger.warning("Password reset FAILED | user=%s | ldap=%s", username, ldap_result)
        db.log_reset(username, ip, "fail", reason=message)
        return {"success": False, "message": message}, 400

    except Exception as exc:
        logger.error("reset error: %s", exc)
        db.log_reset(username, ip, "fail", reason="Lỗi kết nối AD")
        return {"success": False, "message": "Lỗi kết nối đến máy chủ AD"}, 500


def _map_ldap_error(description: str, result: dict) -> str:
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


_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")


def _scrub(text) -> str | None:
    """Che mọi địa chỉ email trong chuỗi trước khi ghi ra log/DB.

    Dùng cho các thông báo lỗi (vd lỗi SMTP có thể chứa email người nhận) để bảo
    đảm thông tin nhạy cảm KHÔNG được lưu ở bất kỳ đâu.
    """
    if not text:
        return text
    return _EMAIL_RE.sub("<email đã ẩn>", str(text))


@app.route("/api/health", methods=["GET"])
def health():
    return jsonify({"status": "ok", "timestamp": datetime.utcnow().isoformat()})


@app.route("/api/check-user", methods=["GET"])
@require_internal_ip
def check_user():
    # Hàm dựng response theo contract chuẩn: success + source + message + data
    def _resp(success, message, data=None, http=200):
        return jsonify({"success": success, "source": "active_directory",
                        "message": message, "data": data or {}}), http

    username = request.args.get("username", "").strip()
    if not username:
        return _resp(False, "Thiếu username", http=400)
    try:
        conn = _get_connection()
        user = _find_user(conn, username)   # query live để có department/title/enabled mới nhất
        conn.unbind()
    except Exception as exc:
        logger.error("check-user error: %s", exc)
        return _resp(False, "Lỗi kết nối LDAP", http=500)

    if not user:
        return _resp(False, "User not found", http=404)

    db.upsert_user(user)   # đồng bộ cache
    domain_user = {
        "exists":       True,
        "display_name": user["display_name"],
        "username":     user["username"],
        "email":        user["mail"],
        "department":   user.get("department", ""),
        "title":        user.get("title", ""),
        "enabled":      not bool(user["uac"] & 0x0002),
    }
    # Format lồng (source + data.domain_user) để dễ mở rộng về sau
    return _resp(True, "OK", {"domain_user": domain_user})


@app.route("/api/send-otp", methods=["POST"])
@require_internal_ip
def send_otp():
    otp_store.cleanup_expired()
    data = request.get_json(silent=True) or {}
    username = data.get("username", "").strip()
    if not username:
        return jsonify({"success": False, "message": "Thiếu username"}), 400

    try:
        user = _lookup_user(username)
    except Exception as exc:
        logger.error("send-otp ldap error: %s", exc)
        return jsonify({"success": False, "message": "Lỗi kết nối LDAP"}), 500

    if not user:
        db.log_event("otp.request", actor=username, target=username, status="fail",
                     ip=request.remote_addr, detail="không tìm thấy user")
        return jsonify({"success": False, "message": f"Không tìm thấy user: {username}"}), 404

    if _is_disabled(user):
        db.log_event("otp.request", actor=username, target=user["username"], status="fail",
                     ip=request.remote_addr, detail="tài khoản đã bị vô hiệu hóa")
        return jsonify({"success": False, "message": _DISABLED_MSG}), 403

    email = user["mail"]
    if not email:
        db.log_event("otp.request", actor=username, target=username, status="fail",
                     ip=request.remote_addr, detail="tài khoản chưa có email")
        return jsonify({"success": False,
                        "message": "Tài khoản chưa có thông tin trên hệ thống, vui lòng liên hệ quản trị viên"}), 400

    otp, err = otp_store.generate(username)
    if err:
        db.log_event("otp.request", actor=username, target=username, status="fail",
                     ip=request.remote_addr, detail=f"giới hạn tần suất: {err}")
        return jsonify({"success": False, "message": err}), 429

    sent, mail_err = mailer.send_otp(email, username, otp)
    if not sent:
        db.log_event("otp.request", actor=username, target=username, status="fail",
                     ip=request.remote_addr, detail=_scrub(f"gửi email lỗi: {mail_err}"))
        return jsonify({"success": False, "message": mail_err}), 500

    at_idx = email.find("@")
    visible = email[:2] if at_idx > 2 else email[:1]
    masked = visible + "*" * max(1, at_idx - 2) + email[at_idx:] if at_idx > 0 else "***"

    logger.info("OTP sent | user=%s", username)   # KHÔNG ghi email ra log
    db.log_event("otp.request", actor=username, target=username, status="success",
                 ip=request.remote_addr, detail="đã gửi OTP qua email đã đăng ký")
    return jsonify({"success": True, "message": f"Mã OTP đã gửi đến {masked}",
                    "expires_in": otp_store.OTP_EXPIRY_SECONDS})


@app.route("/api/verify-otp", methods=["POST"])
@require_internal_ip
def verify_otp():
    otp_store.cleanup_expired()
    data = request.get_json(silent=True) or {}
    username = data.get("username", "").strip()
    otp_code = data.get("otp", "").strip()
    if not username or not otp_code:
        return jsonify({"success": False, "message": "Thiếu username hoặc OTP"}), 400
    ok, msg = otp_store.check(username, otp_code)
    if not ok:
        db.log_event("otp.verify", actor=username, target=username, status="fail",
                     ip=request.remote_addr, detail=msg)
        return jsonify({"success": False, "message": msg}), 400
    db.log_event("otp.verify", actor=username, target=username, status="success",
                 ip=request.remote_addr)
    return jsonify({"success": True, "message": "OTP hợp lệ"})


@app.route("/api/reset-password", methods=["POST"])
@require_internal_ip
def reset_password():
    otp_store.cleanup_expired()
    data = request.get_json(silent=True) or {}
    username = data.get("username", "").strip()
    otp_code = data.get("otp", "").strip()
    new_password = data.get("new_password", "")

    if not username or not otp_code or not new_password:
        return jsonify({"success": False, "message": "Thiếu username, OTP hoặc mật khẩu"}), 400

    otp_ok, otp_msg = otp_store.verify(username, otp_code)
    if not otp_ok:
        return jsonify({"success": False, "message": otp_msg}), 400

    try:
        conn = _get_connection()
        user = _find_user(conn, username)
        if not user:
            conn.unbind()
            return jsonify({"success": False, "message": f"Không tìm thấy user: {username}"}), 404
        db.upsert_user(user)   # refresh cache với dữ liệu mới nhất

        if _is_disabled(user):
            conn.unbind()
            db.log_reset(username, request.remote_addr, "fail", reason="tài khoản đã bị vô hiệu hóa")
            return jsonify({"success": False, "message": _DISABLED_MSG}), 403

        pw_error = _validate_password(
            new_password, username, user["mail"], user["display_name"],
            _effective_min_length())
        if pw_error:
            conn.unbind()
            db.log_reset(username, request.remote_addr, "fail", reason=pw_error)
            return jsonify({"success": False, "message": pw_error}), 400

        user_dn = user["dn"]
        conn.unbind()                                  # xong phần ĐỌC
        success, ldap_result = _reset_ad_password(user_dn, new_password)  # GHI = account reset

        if success:
            logger.info("Password reset SUCCESS | user=%s | ip=%s",
                        username, request.remote_addr)
            db.log_reset(username, request.remote_addr, "success")
            return jsonify({"success": True,
                            "message": f"Đã reset mật khẩu cho {user['display_name']} ({username})"})

        message = _map_ldap_error(ldap_result.get("description", ""), ldap_result)
        logger.warning("Password reset FAILED | user=%s | ldap=%s", username, ldap_result)
        db.log_reset(username, request.remote_addr, "fail", reason=message)
        return jsonify({"success": False, "message": message}), 400

    except Exception as exc:
        logger.error("reset-password error: %s", exc)
        db.log_reset(username, request.remote_addr, "fail", reason="Lỗi kết nối AD")
        return jsonify({"success": False, "message": "Lỗi kết nối đến máy chủ AD"}), 500


@app.route("/api/otp-status", methods=["GET"])
@require_internal_ip
def otp_status():
    username = request.args.get("username", "").strip()
    if not username:
        return jsonify({"seconds": 0}), 400
    return jsonify({"seconds": otp_store.seconds_remaining(username)})


# --------------------------------------------------------------------------- #
#  Tự đổi mật khẩu (biết mật khẩu cũ) — self-service change password
# --------------------------------------------------------------------------- #
@app.route("/api/change-password", methods=["POST"])
@require_internal_ip
def change_password():
    """Người dùng tự đổi MK bằng MK hiện tại — không cần ngồi tại máy, không cần OTP.

    Bind LDAP bằng chính MK cũ (xác thực), rồi MODIFY_DELETE old + MODIFY_ADD new
    trên unicodePwd. Đây là thao tác 'change' (tôn trọng lịch sử + độ phức tạp của
    AD), khác với 'reset' của admin.
    """
    data = request.get_json(silent=True) or {}
    username = data.get("username", "").strip()
    old_password = data.get("old_password", "")
    new_password = data.get("new_password", "")
    ip = request.remote_addr

    if not username or not old_password or not new_password:
        return jsonify({"success": False, "message": "Thiếu tên đăng nhập hoặc mật khẩu"}), 400
    if old_password == new_password:
        return jsonify({"success": False, "message": "Mật khẩu mới phải khác mật khẩu hiện tại"}), 400

    # Query LIVE để có DN + pwdLastSet MỚI NHẤT (pwdLastSet đọc raw, chính xác) →
    # pre-check tuổi tối thiểu không bị sai do cache trễ.
    try:
        conn0 = _get_connection()
        user = _find_user(conn0, username)
        conn0.unbind()
    except Exception as exc:
        logger.error("change-password lookup error: %s", exc)
        return jsonify({"success": False, "message": "Lỗi kết nối LDAP"}), 500

    if not user:
        return jsonify({"success": False, "message": f"Không tìm thấy user: {username}"}), 404
    db.upsert_user(user)   # làm tươi cache với dữ liệu mới nhất

    pw_error = _validate_password(new_password, username, user.get("mail", ""),
                                 user.get("display_name", ""), _effective_min_length())
    if pw_error:
        db.log_reset(username, ip, "fail", reason=f"đổi MK: {pw_error}")
        return jsonify({"success": False, "message": pw_error}), 400

    # Pre-check 'minimum password age' của AD (dùng pwdLastSet live, KHÔNG cần password)
    wait_days = _min_age_remaining_days(user.get("pwd_last_set", 0))
    if wait_days > 0:
        logger.info("change-password DENIED (min-age) | user=%s | còn %d ngày", username, wait_days)
        db.log_reset(username, ip, "fail", reason=f"đổi MK: policy min-age (còn {wait_days} ngày)")
        return jsonify({"success": False, "message": _POLICY_DENY_MSG}), 400

    safe = re.sub(r"[\\*()\x00/]", "", username)
    upn = username if "@" in username else f"{safe}@{LDAPConfig.DOMAIN}"
    try:
        tls = Tls(validate=LDAPConfig.ssl_context())
        server = Server(LDAPConfig.SERVER, port=LDAPConfig.PORT,
                        use_ssl=LDAPConfig.USE_SSL, tls=tls, get_info=ALL)
        user_conn = Connection(server, upn, old_password)
        if not user_conn.bind():                       # MK cũ sai / account có vấn đề
            message = _bind_error_message(user_conn.result.get("message", ""))
            logger.info("change-password bind FAIL | user=%s | %s",
                        username, user_conn.result.get("description"))
            db.log_reset(username, ip, "fail", reason=f"đổi MK: {message}")
            return jsonify({"success": False, "message": message}), 400

        ok = user_conn.modify(user["dn"], {"unicodePwd": [
            (MODIFY_DELETE, [_encode_pw(old_password)]),
            (MODIFY_ADD,    [_encode_pw(new_password)]),
        ]})
        result = dict(user_conn.result)
        user_conn.unbind()

        if ok:
            logger.info("Self change-password SUCCESS | user=%s | ip=%s", username, ip)
            db.log_reset(username, ip, "success", reason="Tự đổi mật khẩu")
            return jsonify({"success": True, "message": "Đổi mật khẩu thành công"})

        message = _map_change_error(result)
        logger.warning("Self change-password FAILED | user=%s | ldap=%s", username, result)
        db.log_reset(username, ip, "fail",
                     reason=f"đổi MK: policy AD ({result.get('description') or 'constraintViolation'})")
        return jsonify({"success": False, "message": message}), 400

    except Exception as exc:
        logger.error("change-password error: %s", exc)
        db.log_reset(username, ip, "fail", reason="đổi MK: Lỗi kết nối AD")
        return jsonify({"success": False, "message": "Lỗi kết nối đến máy chủ AD"}), 500


# --------------------------------------------------------------------------- #
#  Đổi mật khẩu qua link (token) — 11a
# --------------------------------------------------------------------------- #
def _reset_link_url(raw_token: str) -> str:
    base = (db.get_setting("app_url") or AppConfig.APP_URL).rstrip("/")
    return f"{base}/dat-lai-mat-khau?token={raw_token}"


@app.route("/api/request-reset-link", methods=["POST"])
@require_internal_ip
def request_reset_link():
    token_store.cleanup_expired()
    data = request.get_json(silent=True) or {}
    username = data.get("username", "").strip()
    if not username:
        return jsonify({"success": False, "message": "Thiếu username"}), 400

    wait = token_store.cooldown(username)
    if wait > 0:
        db.log_event("reset_link.request", actor=username, target=username, status="fail",
                     ip=request.remote_addr, detail=f"còn cooldown {wait}s")
        return jsonify({"success": False, "message": f"Vui lòng chờ {wait} giây trước khi gửi lại"}), 429

    try:
        user = _lookup_user(username)
    except Exception as exc:
        logger.error("request-reset-link ldap error: %s", exc)
        return jsonify({"success": False, "message": "Lỗi kết nối LDAP"}), 500

    if not user:
        db.log_event("reset_link.request", actor=username, target=username, status="fail",
                     ip=request.remote_addr, detail="không tìm thấy user")
        return jsonify({"success": False, "message": f"Không tìm thấy user: {username}"}), 404
    if _is_disabled(user):
        db.log_event("reset_link.request", actor=username, target=user["username"], status="fail",
                     ip=request.remote_addr, detail="tài khoản đã bị vô hiệu hóa")
        return jsonify({"success": False, "message": _DISABLED_MSG}), 403
    if not user["mail"]:
        db.log_event("reset_link.request", actor=username, target=user["username"], status="fail",
                     ip=request.remote_addr, detail="tài khoản chưa có email")
        return jsonify({"success": False,
                        "message": "Tài khoản chưa có email, vui lòng liên hệ quản trị viên"}), 400

    raw = token_store.create(user["username"], ttl_seconds=900)   # link user: 15 phút
    sent, mail_err = mailer.send_reset_link(user["mail"], user["display_name"],
                                            _reset_link_url(raw), by_admin=False, ttl_minutes=15)
    if not sent:
        db.log_event("reset_link.request", actor=username, target=user["username"], status="fail",
                     ip=request.remote_addr, detail=_scrub(f"gửi email lỗi: {mail_err}"))
        return jsonify({"success": False, "message": mail_err}), 500

    at = user["mail"].find("@")
    masked = (user["mail"][:2] + "*" * max(1, at - 2) + user["mail"][at:]) if at > 0 else "***"
    logger.info("Reset-link requested | user=%s", user["username"])
    db.log_event("reset_link.request", actor=user["username"], target=user["username"],
                 status="success", ip=request.remote_addr, detail="đã gửi link qua email đã đăng ký")
    return jsonify({"success": True, "message": f"Đã gửi link đổi mật khẩu đến {masked}"})


@app.route("/api/verify-reset-token", methods=["GET"])
@require_internal_ip
def verify_reset_token():
    token = request.args.get("token", "").strip()
    username = token_store.verify(token) if token else None
    if not username:
        return jsonify({"valid": False, "message": "Link không hợp lệ hoặc đã hết hạn"}), 400
    user = db.get_cached_user(username)
    return jsonify({"valid": True, "username": username,
                    "display_name": user["display_name"] if user else username})


@app.route("/api/reset-with-token", methods=["POST"])
@require_internal_ip
def reset_with_token():
    data = request.get_json(silent=True) or {}
    token = data.get("token", "").strip()
    new_password = data.get("new_password", "")
    if not token or not new_password:
        return jsonify({"success": False, "message": "Thiếu token hoặc mật khẩu"}), 400

    username = token_store.consume(token)
    if not username:
        db.log_event("reset_link.consume", status="fail", ip=request.remote_addr,
                     detail="dùng link không hợp lệ hoặc đã hết hạn")
        return jsonify({"success": False, "message": "Link không hợp lệ hoặc đã hết hạn"}), 400

    # _reset_for_username đã ghi password.reset (actor = chính user tác động)
    result, status = _reset_for_username(username, new_password, request.remote_addr)
    return jsonify(result), status


# --------------------------------------------------------------------------- #
#  Admin API
# --------------------------------------------------------------------------- #
@app.route("/api/admin/login", methods=["POST"])
@require_internal_ip
def admin_login():
    data = request.get_json(silent=True) or {}
    username = data.get("username", "").strip()
    password = data.get("password", "")
    if not username or not password:
        return jsonify({"success": False, "message": "Thiếu tên đăng nhập hoặc mật khẩu"}), 400

    user, err = ldap_service.authenticate_admin(username, password)
    if not user:
        # Phân loại lý do để báo đúng cho admin. Chỉ nêu rõ các trạng thái cần người
        # dùng hành động (vô hiệu hóa / bị khóa / MK hết hạn) — còn sai mật khẩu /
        # không tồn tại giữ chung chung để KHÔNG lộ tài khoản nào có thật.
        code = _bind_subcode(err) if err and err != "unauthorized" else ""
        if err == "unauthorized":
            msg = "Tài khoản không có quyền quản trị"
        elif code == "533":
            msg = _DISABLED_MSG
        elif code == "775":
            msg = "Tài khoản đang bị khóa (đăng nhập sai quá nhiều lần)"
        elif code in ("532", "773"):
            msg = "Mật khẩu đã hết hạn hoặc cần đổi — vui lòng dùng chức năng Quên mật khẩu"
        else:
            msg = "Sai thông tin đăng nhập hoặc không có quyền"
        db.log_event("admin.login", actor=username, status="fail", ip=request.remote_addr,
                     detail=msg)
        return jsonify({"success": False, "message": msg}), 401

    # 1 phiên/user (first-wins): nếu đã có phiên đang hoạt động (chưa quá idle) → từ chối
    existing = db.get_admin_session(user["username"])
    if existing and (time.time() - existing["last_seen"] <= ADMIN_IDLE_TIMEOUT_SECONDS):
        logger.info("admin login DENIED (đã có phiên) | user=%s | ip=%s",
                    user["username"], request.remote_addr)
        db.log_event("admin.login", actor=user["username"], status="fail", ip=request.remote_addr,
                     detail="tài khoản đang đăng nhập ở nơi khác (first-wins)")
        return jsonify({"success": False,
                        "message": "Tài khoản đang đăng nhập ở nơi khác. "
                                   "Vui lòng đăng xuất phiên kia hoặc thử lại sau khi phiên đó hết hạn."}), 409

    sid = secrets.token_urlsafe(16)
    session.permanent = True
    session["admin_user"] = user["username"]
    session["sid"] = sid
    session["last_auth_check"] = time.time()   # vừa xác thực → hoãn tái kiểm tra 1 chu kỳ
    db.upsert_admin_session(user["username"], sid)
    logger.info("admin login OK | user=%s | ip=%s", user["username"], request.remote_addr)
    db.log_event("admin.login", actor=user["username"], status="success", ip=request.remote_addr)
    return jsonify({"success": True, "user": {"username": user["username"],
                                              "display_name": user["display_name"]}})


@app.route("/api/admin/logout", methods=["POST"])
def admin_logout():
    actor = session.get("admin_user")
    if actor:
        db.delete_admin_session(actor)   # giải phóng phiên để đăng nhập lại ngay
    session.clear()
    if actor:
        db.log_event("admin.logout", actor=actor, status="success", ip=request.remote_addr)
    return jsonify({"success": True})


@app.route("/api/admin/me", methods=["GET"])
@require_admin
def admin_me():
    username = session["admin_user"]
    cached = db.get_cached_user(username)
    return jsonify({"success": True, "user": {
        "username": username,
        "display_name": cached["display_name"] if cached else username,
    }})


def _user_with_expiry(user: dict, max_age_days: int) -> dict:
    status, expiry = ldap_service.calc_expiry(
        user["pwd_last_set"], max_age_days, user["uac"])
    days_left = (expiry - datetime.utcnow().date()).days if expiry else None
    return {
        "uuid":          db.handle_for_username(user["username"]),  # bí danh FE dùng cho thao tác
        "username":      user["username"],
        "display_name":  user["display_name"],
        "mail":          user["mail"],
        "disabled":      bool(user["uac"] & 0x0002),
        "status":        status,          # never | must_change | active
        "expiry_date":   expiry.isoformat() if expiry else None,
        "days_left":     days_left,
    }


@app.route("/api/admin/users", methods=["GET"])
@require_admin
def admin_users():
    max_age = int(db.get_setting("max_pwd_age_days") or 0)
    users = [_user_with_expiry(u, max_age) for u in db.get_all_cached_users()]
    return jsonify({"success": True, "max_pwd_age_days": max_age,
                    "total": len(users), "users": users})


@app.route("/api/admin/logs", methods=["GET"])
@require_admin
def admin_logs():
    try:
        page = max(1, int(request.args.get("page", 1)))
        per_page = min(200, max(1, int(request.args.get("per_page", 50))))
    except ValueError:
        page, per_page = 1, 50
    username = request.args.get("username", "").strip()
    date = request.args.get("date", "").strip()          # YYYY-MM-DD (1 ngày, tương thích cũ)
    from_date = request.args.get("from", "").strip()     # YYYY-MM-DD (khoảng: từ ngày)
    to_date = request.args.get("to", "").strip()         # YYYY-MM-DD (khoảng: đến ngày)

    where, params = [], []
    if username:
        where.append("username LIKE ?"); params.append(f"%{username}%")
    if from_date:
        where.append("date(created_at) >= date(?)"); params.append(from_date)
    if to_date:
        where.append("date(created_at) <= date(?)"); params.append(to_date)
    if date and not (from_date or to_date):
        where.append("created_at LIKE ?"); params.append(f"{date}%")
    sql_where = ("WHERE " + " AND ".join(where)) if where else ""
    offset = (page - 1) * per_page

    with db.get_db() as con:
        total = con.execute(
            f"SELECT COUNT(*) FROM reset_logs {sql_where}", params).fetchone()[0]
        rows = con.execute(
            f"SELECT uuid, username, ip, status, reason, created_at FROM reset_logs "
            f"{sql_where} ORDER BY id DESC LIMIT ? OFFSET ?",
            params + [per_page, offset]).fetchall()

    return jsonify({"success": True, "total": total, "page": page, "per_page": per_page,
                    "logs": [dict(r) for r in rows]})


@app.route("/api/admin/audit-logs", methods=["GET"])
@require_admin
def admin_audit_logs():
    """Nhật ký kiểm toán tổng hợp — lọc theo event / actor / status / từ khóa / ngày."""
    try:
        page = max(1, int(request.args.get("page", 1)))
        per_page = min(500, max(1, int(request.args.get("per_page", 50))))
    except ValueError:
        page, per_page = 1, 50

    event = request.args.get("event", "").strip()
    actor = request.args.get("actor", "").strip()
    status = request.args.get("status", "").strip()
    date = request.args.get("date", "").strip()        # YYYY-MM-DD (1 ngày, tương thích cũ)
    from_date = request.args.get("from", "").strip()   # YYYY-MM-DD (khoảng: từ ngày)
    to_date = request.args.get("to", "").strip()       # YYYY-MM-DD (khoảng: đến ngày)
    q = request.args.get("q", "").strip()              # tìm trong target/detail

    where, params = [], []
    if event:
        where.append("event = ?"); params.append(event)
    if actor:
        where.append("actor LIKE ?"); params.append(f"%{actor}%")
    if status:
        where.append("status = ?"); params.append(status)
    if from_date:
        where.append("date(created_at) >= date(?)"); params.append(from_date)
    if to_date:
        where.append("date(created_at) <= date(?)"); params.append(to_date)
    if date and not (from_date or to_date):
        where.append("created_at LIKE ?"); params.append(f"{date}%")
    if q:
        where.append("(target LIKE ? OR detail LIKE ?)"); params += [f"%{q}%", f"%{q}%"]
    sql_where = ("WHERE " + " AND ".join(where)) if where else ""
    offset = (page - 1) * per_page

    with db.get_db() as con:
        total = con.execute(
            f"SELECT COUNT(*) FROM audit_logs {sql_where}", params).fetchone()[0]
        rows = con.execute(
            f"SELECT uuid, event, actor, target, ip, status, detail, created_at FROM audit_logs "
            f"{sql_where} ORDER BY id DESC LIMIT ? OFFSET ?",
            params + [per_page, offset]).fetchall()
        events = [r[0] for r in con.execute(
            "SELECT DISTINCT event FROM audit_logs ORDER BY event").fetchall()]

    return jsonify({"success": True, "total": total, "page": page, "per_page": per_page,
                    "events": events, "logs": [dict(r) for r in rows]})


@app.route("/api/admin/dashboard", methods=["GET"])
@require_admin
def admin_dashboard():
    max_age = int(db.get_setting("max_pwd_age_days") or 0)
    today = datetime.utcnow().date()
    week_ago = (today - timedelta(days=7)).isoformat()

    with db.get_db() as con:
        resets_today = con.execute(
            "SELECT COUNT(*) FROM reset_logs WHERE status='success' AND created_at LIKE ?",
            (f"{today.isoformat()}%",)).fetchone()[0]
        resets_week = con.execute(
            "SELECT COUNT(*) FROM reset_logs WHERE status='success' AND created_at >= ?",
            (week_ago,)).fetchone()[0]
        fails_today = con.execute(
            "SELECT COUNT(*) FROM reset_logs WHERE status='fail' AND created_at LIKE ?",
            (f"{today.isoformat()}%",)).fetchone()[0]

    expiring = expired = 0
    for u in db.get_all_cached_users():
        if u["uac"] & 0x0002:        # bỏ qua account disabled
            continue
        status, expiry = ldap_service.calc_expiry(u["pwd_last_set"], max_age, u["uac"])
        if status != "active" or not expiry:
            continue
        d = (expiry - today).days
        if d < 0:
            expired += 1
        elif d <= 14:
            expiring += 1

    return jsonify({"success": True,
                    "resets_today": resets_today,
                    "resets_week": resets_week,
                    "fails_today": fails_today,
                    "total_users": db.cache_count(),
                    "expiring_soon": expiring,      # ≤14 ngày
                    "expired": expired})


@app.route("/api/admin/refresh-cache", methods=["POST"])
@require_admin
def admin_refresh_cache():
    actor = session.get("admin_user")
    count = ldap_service.refresh_cache()
    if count < 0:
        db.log_event("cache.refresh", actor=actor, status="fail", ip=request.remote_addr,
                     detail="không kết nối được AD để sync")
        return jsonify({"success": False, "message": "Không thể kết nối AD để sync"}), 502
    db.log_event("cache.refresh", actor=actor, status="success", ip=request.remote_addr,
                 detail=f"đồng bộ {count} user + chính sách AD")
    return jsonify({"success": True, "synced": count})


# Các key cấu hình được phép sửa qua API
_EDITABLE_SETTINGS = {"notify_enabled", "notify_days", "notify_hour", "app_url"}


@app.route("/api/admin/settings", methods=["GET"])
@require_admin
def admin_get_settings():
    return jsonify({"success": True,
                    "settings": {k: db.get_setting(k) for k in _EDITABLE_SETTINGS},
                    "ad_policy": db.get_domain_policy()})


@app.route("/api/admin/settings", methods=["POST"])
@require_admin
def admin_save_settings():
    data = request.get_json(silent=True) or {}
    saved = {}
    for key, value in data.items():
        if key in _EDITABLE_SETTINGS:
            db.set_setting(key, str(value))
            saved[key] = str(value)
    if saved:
        db.log_event("settings.update", actor=session.get("admin_user"), status="success",
                     ip=request.remote_addr,
                     detail=", ".join(f"{k}={v}" for k, v in saved.items()))
    return jsonify({"success": True, "saved": saved})


@app.route("/api/admin/notify-expiring-now", methods=["POST"])
@require_admin
def admin_notify_now():
    from scheduler import notify_expiring_job
    sent = notify_expiring_job()
    db.log_event("notify.run", actor=session.get("admin_user"), status="success",
                 ip=request.remote_addr, detail=f"gửi thủ công {sent} email nhắc hạn")
    return jsonify({"success": True, "sent": sent})


@app.route("/api/admin/send-reset-link", methods=["POST"])
@require_admin
def admin_send_reset_link():
    data = request.get_json(silent=True) or {}
    # Chỉ nhận uuid bí danh (server tự resolve → username). KHÔNG nhận username
    # tùy ý từ client → chống giả mạo mục tiêu (IDOR).
    handle = (data.get("uuid") or "").strip()
    username = db.username_for_handle(handle)
    if not username:
        db.log_event("reset_link.admin_send", actor=session.get("admin_user"),
                     status="fail", ip=request.remote_addr,
                     detail="uuid bí danh không hợp lệ")
        return jsonify({"success": False, "message": "Định danh không hợp lệ"}), 400

    try:
        user = _lookup_user(username)
    except Exception as exc:
        logger.error("admin send-reset-link ldap error: %s", exc)
        return jsonify({"success": False, "message": "Lỗi kết nối LDAP"}), 500

    if not user:
        return jsonify({"success": False, "message": f"Không tìm thấy user: {username}"}), 404
    if _is_disabled(user):
        db.log_event("reset_link.admin_send", actor=session.get("admin_user"),
                     target=user["username"], status="fail", ip=request.remote_addr,
                     detail="tài khoản đã bị vô hiệu hóa")
        return jsonify({"success": False,
                        "message": "Tài khoản đã bị vô hiệu hóa — không thể gửi link đổi mật khẩu."}), 403
    if not user["mail"]:
        return jsonify({"success": False, "message": "Tài khoản chưa có email"}), 400

    raw = token_store.create(user["username"], ttl_seconds=1800)   # link admin: 30 phút
    sent, mail_err = mailer.send_reset_link(user["mail"], user["display_name"],
                                            _reset_link_url(raw), by_admin=True, ttl_minutes=30)
    if not sent:
        db.log_event("reset_link.admin_send", actor=session.get("admin_user"),
                     target=user["username"], status="fail", ip=request.remote_addr,
                     detail=_scrub(f"admin {session.get('admin_user')} gửi link lỗi: {mail_err}"))
        return jsonify({"success": False, "message": mail_err}), 500

    at = user["mail"].find("@")
    masked = (user["mail"][:2] + "*" * max(1, at - 2) + user["mail"][at:]) if at > 0 else "***"
    logger.info("admin=%s sent reset-link to %s", session.get("admin_user"), user["username"])
    db.log_event("reset_link.admin_send", actor=session.get("admin_user"),
                 target=user["username"], status="success", ip=request.remote_addr,
                 detail=f"admin {session.get('admin_user')} gửi link cho {user['username']} qua email đã đăng ký")
    return jsonify({"success": True, "message": f"Đã gửi link đến {masked}"})


def _check_ldap_on_startup() -> None:
    """Kiểm tra kết nối LDAPS trước khi khởi động dịch vụ. Thoát nếu thất bại."""
    logger.info("Kiểm tra kết nối LDAPS tới %s:%s ...", LDAPConfig.SERVER, LDAPConfig.PORT)
    try:
        conn = _get_connection()
        conn.unbind()
        logger.info("Kết nối LDAPS thành công — dịch vụ sẵn sàng")
    except Exception as exc:
        logger.critical("Không thể kết nối LDAPS: %s", exc)
        logger.critical("Kiểm tra lại LDAP_SERVER, LDAP_PORT, LDAP_READ_DN/LDAP_READ_PASSWORD "
                        "(hoặc LDAP_ADMIN_DN/LDAP_ADMIN_PASSWORD) trong .env")
        raise SystemExit(1)


if __name__ == "__main__":
    _check_ldap_on_startup()
    app.run(host=AppConfig.HOST, port=AppConfig.PORT, debug=AppConfig.DEBUG)
