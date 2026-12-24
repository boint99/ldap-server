# -*- coding: utf-8 -*-
import logging
import re
from datetime import datetime
from functools import wraps

from flask import Flask, jsonify, request
from flask_cors import CORS
from ldap3 import ALL, MODIFY_REPLACE, Connection, Server, Tls

import threading

import otp_store
import mailer
import db
import ldap_service
from config import AppConfig, LDAPConfig

app = Flask(__name__)
app.config["SECRET_KEY"] = AppConfig.SECRET_KEY
CORS(app)

logging.basicConfig(level=logging.INFO,
                    format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger(__name__)

# Khởi tạo SQLite ở cấp module để chạy cả khi `python app.py` lẫn khi waitress import `app:app`
db.init_db()

# Nạp cache user AD trong thread nền (non-fatal, không block startup/serving)
threading.Thread(target=ldap_service.refresh_cache, name="warm-user-cache",
                 daemon=True).start()


def require_internal_ip(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if not AppConfig.ALLOWED_IPS:
            return f(*args, **kwargs)
        if request.remote_addr not in AppConfig.ALLOWED_IPS:
            return jsonify({"success": False, "message": "Truy cập bị từ chối"}), 403
        return f(*args, **kwargs)
    return decorated


def _get_connection() -> Connection:
    tls = Tls(validate=LDAPConfig.ssl_context())
    server = Server(LDAPConfig.SERVER, port=LDAPConfig.PORT,
                    use_ssl=LDAPConfig.USE_SSL, tls=tls, get_info=ALL)
    return Connection(server, LDAPConfig.ADMIN_DN, LDAPConfig.ADMIN_PASSWORD, auto_bind=True)


def _find_user(conn: Connection, username: str) -> dict | None:
    safe_username = re.sub(r"[\\*()\x00/]", "", username)
    conn.search(LDAPConfig.BASE_DN, f"(sAMAccountName={safe_username})",
                attributes=["sAMAccountName", "distinguishedName", "displayName",
                            "mail", "userAccountControl", "pwdLastSet"])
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
                       email: str = "", display_name: str = "") -> str | None:
    if len(password) < 8:
        return "Mật khẩu phải có ít nhất 8 ký tự"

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


def _reset_ad_password(conn: Connection, user_dn: str, new_password: str) -> bool:
    unicode_pass = f'"{new_password}"'.encode("utf-16-le")
    return conn.modify(user_dn, {"unicodePwd": [(MODIFY_REPLACE, [unicode_pass])]})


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


@app.route("/api/health", methods=["GET"])
def health():
    return jsonify({"status": "ok", "timestamp": datetime.utcnow().isoformat()})


@app.route("/api/check-user", methods=["GET"])
@require_internal_ip
def check_user():
    username = request.args.get("username", "").strip()
    if not username:
        return jsonify({"exists": False, "message": "Thiếu username"}), 400
    try:
        user = _lookup_user(username)
        if user:
            return jsonify({"exists": True, "display_name": user["display_name"],
                            "mail": user["mail"], "has_email": bool(user["mail"])})
        return jsonify({"exists": False})
    except Exception as exc:
        logger.error("check-user error: %s", exc)
        return jsonify({"exists": False, "message": "Lỗi kết nối LDAP"}), 500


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
        return jsonify({"success": False, "message": f"Không tìm thấy user: {username}"}), 404

    email = user["mail"]
    if not email:
        return jsonify({"success": False,
                        "message": "Tài khoản chưa có thông tin trên hệ thống, vui lòng liên hệ quản trị viên"}), 400

    otp, err = otp_store.generate(username)
    if err:
        return jsonify({"success": False, "message": err}), 429

    sent, mail_err = mailer.send_otp(email, username, otp)
    if not sent:
        return jsonify({"success": False, "message": mail_err}), 500

    at_idx = email.find("@")
    visible = email[:2] if at_idx > 2 else email[:1]
    masked = visible + "*" * max(1, at_idx - 2) + email[at_idx:] if at_idx > 0 else "***"

    logger.info("OTP sent | user=%s | email=%s", username, email)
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
        return jsonify({"success": False, "message": msg}), 400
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

        pw_error = _validate_password(
            new_password, username, user["mail"], user["display_name"])
        if pw_error:
            conn.unbind()
            db.log_reset(username, request.remote_addr, "fail", reason=pw_error)
            return jsonify({"success": False, "message": pw_error}), 400

        success = _reset_ad_password(conn, user["dn"], new_password)
        ldap_result = dict(conn.result)
        conn.unbind()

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


def _check_ldap_on_startup() -> None:
    """Kiểm tra kết nối LDAPS trước khi khởi động dịch vụ. Thoát nếu thất bại."""
    logger.info("Kiểm tra kết nối LDAPS tới %s:%s ...", LDAPConfig.SERVER, LDAPConfig.PORT)
    try:
        conn = _get_connection()
        conn.unbind()
        logger.info("Kết nối LDAPS thành công — dịch vụ sẵn sàng")
    except Exception as exc:
        logger.critical("Không thể kết nối LDAPS: %s", exc)
        logger.critical("Kiểm tra lại LDAP_SERVER, LDAP_PORT, LDAP_ADMIN_DN, LDAP_ADMIN_PASSWORD trong .env")
        raise SystemExit(1)


if __name__ == "__main__":
    _check_ldap_on_startup()
    app.run(host=AppConfig.HOST, port=AppConfig.PORT, debug=AppConfig.DEBUG)
