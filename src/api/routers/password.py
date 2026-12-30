# -*- coding: utf-8 -*-
"""Router công khai (self-service): tra cứu user, OTP, reset/đổi mật khẩu, link.

Tất cả endpoint ở đây đều qua `require_internal_ip` (chặn IP ngoài nếu có cấu hình).
"""
import logging
import re

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from ldap3 import ALL, MODIFY_ADD, MODIFY_DELETE, Connection, Server, Tls

from src.api.deps import client_ip, require_internal_ip
from src.core import database as db
from src.core import security as sec
from src.core.config import LDAPConfig
from src.schemas.password import (ChangePasswordIn, RequestResetLinkIn,
                                  ResetPasswordIn, ResetWithTokenIn,
                                  SendOtpIn, VerifyOtpIn)
from src.services import ldap_service, mailer, otp_service, token_service

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api", tags=["public"],
                   dependencies=[Depends(require_internal_ip)])


def _json(data: dict, status: int = 200) -> JSONResponse:
    return JSONResponse(content=data, status_code=status)


# --------------------------------------------------------------------------- #
#  Tra cứu user AD
# --------------------------------------------------------------------------- #
@router.get("/check-user")
def check_user(username: str = ""):
    def _resp(success, message, data=None, http=200):
        return JSONResponse(
            {"success": success, "source": "active_directory",
             "message": message, "data": data or {}}, status_code=http)

    username = (username or "").strip()
    if not username:
        return _resp(False, "Thiếu username", http=400)
    try:
        conn = ldap_service.get_connection()
        user = ldap_service.find_user(conn, username)   # query live để có department/title/enabled mới nhất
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
    return _resp(True, "OK", {"domain_user": domain_user})


# --------------------------------------------------------------------------- #
#  OTP
# --------------------------------------------------------------------------- #
@router.post("/send-otp")
def send_otp(request: Request, body: SendOtpIn):
    ip = client_ip(request)
    otp_service.cleanup_expired()
    username = body.username.strip()
    if not username:
        return _json({"success": False, "message": "Thiếu username"}, 400)

    try:
        user = ldap_service.lookup_user(username)
    except Exception as exc:
        logger.error("send-otp ldap error: %s", exc)
        return _json({"success": False, "message": "Lỗi kết nối LDAP"}, 500)

    if not user:
        db.log_event("otp.request", actor=username, target=username, status="fail",
                     ip=ip, detail="không tìm thấy user")
        return _json({"success": False, "message": f"Không tìm thấy user: {username}"}, 404)

    if sec.is_disabled(user):
        db.log_event("otp.request", actor=username, target=user["username"], status="fail",
                     ip=ip, detail="tài khoản đã bị vô hiệu hóa")
        return _json({"success": False, "message": sec.DISABLED_MSG}, 403)

    email = user["mail"]
    if not email:
        db.log_event("otp.request", actor=username, target=username, status="fail",
                     ip=ip, detail="tài khoản chưa có email")
        return _json({"success": False,
                      "message": "Tài khoản chưa có thông tin trên hệ thống, vui lòng liên hệ quản trị viên"}, 400)

    otp, err = otp_service.generate(username)
    if err:
        db.log_event("otp.request", actor=username, target=username, status="fail",
                     ip=ip, detail=f"giới hạn tần suất: {err}")
        return _json({"success": False, "message": err}, 429)

    sent, mail_err = mailer.send_otp(email, username, otp)
    if not sent:
        db.log_event("otp.request", actor=username, target=username, status="fail",
                     ip=ip, detail=sec.scrub(f"gửi email lỗi: {mail_err}"))
        return _json({"success": False, "message": mail_err}, 500)

    masked = sec.mask_email(email)
    logger.info("OTP sent | user=%s", username)   # KHÔNG ghi email ra log
    db.log_event("otp.request", actor=username, target=username, status="success",
                 ip=ip, detail="đã gửi OTP qua email đã đăng ký")
    return {"success": True, "message": f"Mã OTP đã gửi đến {masked}",
            "expires_in": otp_service.OTP_EXPIRY_SECONDS}


@router.post("/verify-otp")
def verify_otp(request: Request, body: VerifyOtpIn):
    ip = client_ip(request)
    otp_service.cleanup_expired()
    username = body.username.strip()
    otp_code = body.otp.strip()
    if not username or not otp_code:
        return _json({"success": False, "message": "Thiếu username hoặc OTP"}, 400)
    ok, msg = otp_service.check(username, otp_code)
    if not ok:
        db.log_event("otp.verify", actor=username, target=username, status="fail",
                     ip=ip, detail=msg)
        return _json({"success": False, "message": msg}, 400)
    db.log_event("otp.verify", actor=username, target=username, status="success", ip=ip)
    return {"success": True, "message": "OTP hợp lệ"}


@router.get("/otp-status")
def otp_status(username: str = ""):
    username = (username or "").strip()
    if not username:
        return _json({"seconds": 0}, 400)
    return {"seconds": otp_service.seconds_remaining(username)}


# --------------------------------------------------------------------------- #
#  Reset mật khẩu bằng OTP
# --------------------------------------------------------------------------- #
@router.post("/reset-password")
def reset_password(request: Request, body: ResetPasswordIn):
    ip = client_ip(request)
    otp_service.cleanup_expired()
    username = body.username.strip()
    otp_code = body.otp.strip()
    new_password = body.new_password

    if not username or not otp_code or not new_password:
        return _json({"success": False, "message": "Thiếu username, OTP hoặc mật khẩu"}, 400)

    otp_ok, otp_msg = otp_service.verify(username, otp_code)
    if not otp_ok:
        return _json({"success": False, "message": otp_msg}, 400)

    try:
        conn = ldap_service.get_connection()
        user = ldap_service.find_user(conn, username)
        if not user:
            conn.unbind()
            return _json({"success": False, "message": f"Không tìm thấy user: {username}"}, 404)
        db.upsert_user(user)   # refresh cache với dữ liệu mới nhất

        if sec.is_disabled(user):
            conn.unbind()
            db.log_reset(username, ip, "fail", reason="tài khoản đã bị vô hiệu hóa")
            return _json({"success": False, "message": sec.DISABLED_MSG}, 403)

        pw_error = sec.validate_password(
            new_password, username, user["mail"], user["display_name"],
            sec.effective_min_length())
        if pw_error:
            conn.unbind()
            db.log_reset(username, ip, "fail", reason=pw_error)
            return _json({"success": False, "message": pw_error}, 400)

        user_dn = user["dn"]
        conn.unbind()                                  # xong phần ĐỌC
        success, ldap_result = ldap_service.reset_ad_password(user_dn, new_password)  # GHI = account reset

        if success:
            logger.info("Password reset SUCCESS | user=%s | ip=%s", username, ip)
            db.log_reset(username, ip, "success")
            return {"success": True,
                    "message": f"Đã reset mật khẩu cho {user['display_name']} ({username})"}

        message = sec.map_ldap_error(ldap_result.get("description", ""), ldap_result)
        logger.warning("Password reset FAILED | user=%s | ldap=%s", username, ldap_result)
        db.log_reset(username, ip, "fail", reason=message)
        return _json({"success": False, "message": message}, 400)

    except Exception as exc:
        logger.error("reset-password error: %s", exc)
        db.log_reset(username, ip, "fail", reason="Lỗi kết nối AD")
        return _json({"success": False, "message": "Lỗi kết nối đến máy chủ AD"}, 500)


# --------------------------------------------------------------------------- #
#  Tự đổi mật khẩu (biết mật khẩu cũ) — self-service change password
# --------------------------------------------------------------------------- #
@router.post("/change-password")
def change_password(request: Request, body: ChangePasswordIn):
    """Người dùng tự đổi MK bằng MK hiện tại — không cần ngồi tại máy, không cần OTP.

    Bind LDAP bằng chính MK cũ (xác thực), rồi MODIFY_DELETE old + MODIFY_ADD new
    trên unicodePwd. Đây là thao tác 'change' (tôn trọng lịch sử + độ phức tạp của
    AD), khác với 'reset' của admin.
    """
    ip = client_ip(request)
    username = body.username.strip()
    old_password = body.old_password
    new_password = body.new_password

    if not username or not old_password or not new_password:
        return _json({"success": False, "message": "Thiếu tên đăng nhập hoặc mật khẩu"}, 400)
    if old_password == new_password:
        return _json({"success": False, "message": "Mật khẩu mới phải khác mật khẩu hiện tại"}, 400)

    # Query LIVE để có DN + pwdLastSet MỚI NHẤT → pre-check tuổi tối thiểu không bị sai do cache trễ.
    try:
        conn0 = ldap_service.get_connection()
        user = ldap_service.find_user(conn0, username)
        conn0.unbind()
    except Exception as exc:
        logger.error("change-password lookup error: %s", exc)
        return _json({"success": False, "message": "Lỗi kết nối LDAP"}, 500)

    if not user:
        return _json({"success": False, "message": f"Không tìm thấy user: {username}"}, 404)
    db.upsert_user(user)   # làm tươi cache với dữ liệu mới nhất

    pw_error = sec.validate_password(new_password, username, user.get("mail", ""),
                                     user.get("display_name", ""), sec.effective_min_length())
    if pw_error:
        db.log_reset(username, ip, "fail", reason=f"đổi MK: {pw_error}")
        return _json({"success": False, "message": pw_error}, 400)

    # Pre-check 'minimum password age' của AD (dùng pwdLastSet live, KHÔNG cần password)
    wait_days = sec.min_age_remaining_days(user.get("pwd_last_set", 0))
    if wait_days > 0:
        logger.info("change-password DENIED (min-age) | user=%s | còn %d ngày", username, wait_days)
        db.log_reset(username, ip, "fail", reason=f"đổi MK: policy min-age (còn {wait_days} ngày)")
        return _json({"success": False, "message": sec.POLICY_DENY_MSG}, 400)

    safe = re.sub(r"[\\*()\x00/]", "", username)
    upn = username if "@" in username else f"{safe}@{LDAPConfig.DOMAIN}"
    try:
        tls = Tls(validate=LDAPConfig.ssl_context())
        server = Server(LDAPConfig.SERVER, port=LDAPConfig.PORT,
                        use_ssl=LDAPConfig.USE_SSL, tls=tls, get_info=ALL)
        user_conn = Connection(server, upn, old_password)
        if not user_conn.bind():                       # MK cũ sai / account có vấn đề
            message = sec.bind_error_message(user_conn.result.get("message", ""))
            logger.info("change-password bind FAIL | user=%s | %s",
                        username, user_conn.result.get("description"))
            db.log_reset(username, ip, "fail", reason=f"đổi MK: {message}")
            return _json({"success": False, "message": message}, 400)

        ok = user_conn.modify(user["dn"], {"unicodePwd": [
            (MODIFY_DELETE, [sec.encode_pw(old_password)]),
            (MODIFY_ADD,    [sec.encode_pw(new_password)]),
        ]})
        result = dict(user_conn.result)
        user_conn.unbind()

        if ok:
            logger.info("Self change-password SUCCESS | user=%s | ip=%s", username, ip)
            db.log_reset(username, ip, "success", reason="Tự đổi mật khẩu")
            return {"success": True, "message": "Đổi mật khẩu thành công"}

        message = sec.map_change_error(result)
        logger.warning("Self change-password FAILED | user=%s | ldap=%s", username, result)
        db.log_reset(username, ip, "fail",
                     reason=f"đổi MK: policy AD ({result.get('description') or 'constraintViolation'})")
        return _json({"success": False, "message": message}, 400)

    except Exception as exc:
        logger.error("change-password error: %s", exc)
        db.log_reset(username, ip, "fail", reason="đổi MK: Lỗi kết nối AD")
        return _json({"success": False, "message": "Lỗi kết nối đến máy chủ AD"}, 500)


# --------------------------------------------------------------------------- #
#  Đổi mật khẩu qua link (token)
# --------------------------------------------------------------------------- #
def _reset_for_username(username: str, new_password: str, ip: str) -> tuple[dict, int]:
    """Tìm user (live) → validate → reset AD → ghi log. Trả về (json, http_status)."""
    try:
        conn = ldap_service.get_connection()
        user = ldap_service.find_user(conn, username)
        if not user:
            conn.unbind()
            return {"success": False, "message": f"Không tìm thấy user: {username}"}, 404
        db.upsert_user(user)

        if sec.is_disabled(user):
            conn.unbind()
            db.log_reset(username, ip, "fail", reason="tài khoản đã bị vô hiệu hóa")
            return {"success": False, "message": sec.DISABLED_MSG}, 403

        pw_error = sec.validate_password(new_password, username, user["mail"],
                                         user["display_name"], sec.effective_min_length())
        if pw_error:
            conn.unbind()
            db.log_reset(username, ip, "fail", reason=pw_error)
            return {"success": False, "message": pw_error}, 400

        user_dn = user["dn"]
        conn.unbind()                                  # xong phần ĐỌC
        success, ldap_result = ldap_service.reset_ad_password(user_dn, new_password)  # GHI = account reset

        if success:
            logger.info("Password reset SUCCESS | user=%s | ip=%s", username, ip)
            db.log_reset(username, ip, "success")
            return {"success": True,
                    "message": f"Đã reset mật khẩu cho {user['display_name']} ({username})"}, 200

        message = sec.map_ldap_error(ldap_result.get("description", ""), ldap_result)
        logger.warning("Password reset FAILED | user=%s | ldap=%s", username, ldap_result)
        db.log_reset(username, ip, "fail", reason=message)
        return {"success": False, "message": message}, 400

    except Exception as exc:
        logger.error("reset error: %s", exc)
        db.log_reset(username, ip, "fail", reason="Lỗi kết nối AD")
        return {"success": False, "message": "Lỗi kết nối đến máy chủ AD"}, 500


@router.post("/request-reset-link")
def request_reset_link(request: Request, body: RequestResetLinkIn):
    ip = client_ip(request)
    token_service.cleanup_expired()
    username = body.username.strip()
    if not username:
        return _json({"success": False, "message": "Thiếu username"}, 400)

    wait = token_service.cooldown(username)
    if wait > 0:
        db.log_event("reset_link.request", actor=username, target=username, status="fail",
                     ip=ip, detail=f"còn cooldown {wait}s")
        return _json({"success": False, "message": f"Vui lòng chờ {wait} giây trước khi gửi lại"}, 429)

    try:
        user = ldap_service.lookup_user(username)
    except Exception as exc:
        logger.error("request-reset-link ldap error: %s", exc)
        return _json({"success": False, "message": "Lỗi kết nối LDAP"}, 500)

    if not user:
        db.log_event("reset_link.request", actor=username, target=username, status="fail",
                     ip=ip, detail="không tìm thấy user")
        return _json({"success": False, "message": f"Không tìm thấy user: {username}"}, 404)
    if sec.is_disabled(user):
        db.log_event("reset_link.request", actor=username, target=user["username"], status="fail",
                     ip=ip, detail="tài khoản đã bị vô hiệu hóa")
        return _json({"success": False, "message": sec.DISABLED_MSG}, 403)
    if not user["mail"]:
        db.log_event("reset_link.request", actor=username, target=user["username"], status="fail",
                     ip=ip, detail="tài khoản chưa có email")
        return _json({"success": False,
                      "message": "Tài khoản chưa có email, vui lòng liên hệ quản trị viên"}, 400)

    raw = token_service.create(user["username"], ttl_seconds=900)   # link user: 15 phút
    sent, mail_err = mailer.send_reset_link(user["mail"], user["display_name"],
                                            token_service.reset_link_url(raw),
                                            by_admin=False, ttl_minutes=15)
    if not sent:
        db.log_event("reset_link.request", actor=username, target=user["username"], status="fail",
                     ip=ip, detail=sec.scrub(f"gửi email lỗi: {mail_err}"))
        return _json({"success": False, "message": mail_err}, 500)

    masked = sec.mask_email(user["mail"])
    logger.info("Reset-link requested | user=%s", user["username"])
    db.log_event("reset_link.request", actor=user["username"], target=user["username"],
                 status="success", ip=ip, detail="đã gửi link qua email đã đăng ký")
    return {"success": True, "message": f"Đã gửi link đổi mật khẩu đến {masked}"}


@router.get("/verify-reset-token")
def verify_reset_token(token: str = ""):
    token = (token or "").strip()
    username = token_service.verify(token) if token else None
    if not username:
        return _json({"valid": False, "message": "Link không hợp lệ hoặc đã hết hạn"}, 400)
    user = db.get_cached_user(username)
    return {"valid": True, "username": username,
            "display_name": user["display_name"] if user else username}


@router.post("/reset-with-token")
def reset_with_token(request: Request, body: ResetWithTokenIn):
    ip = client_ip(request)
    token = body.token.strip()
    new_password = body.new_password
    if not token or not new_password:
        return _json({"success": False, "message": "Thiếu token hoặc mật khẩu"}, 400)

    username = token_service.consume(token)
    if not username:
        db.log_event("reset_link.consume", status="fail", ip=ip,
                     detail="dùng link không hợp lệ hoặc đã hết hạn")
        return _json({"success": False, "message": "Link không hợp lệ hoặc đã hết hạn"}, 400)

    # _reset_for_username đã ghi password.reset (actor = chính user tác động)
    result, status = _reset_for_username(username, new_password, ip)
    return _json(result, status)
