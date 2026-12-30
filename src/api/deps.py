# -*- coding: utf-8 -*-
"""Dependency dùng chung cho các router (thay cho decorator của Flask).

- `require_internal_ip`: chặn IP ngoài danh sách cho phép (nếu có cấu hình).
- `require_admin`: kiểm tra phiên admin (server-side), idle timeout, tái xác thực
  với AD (throttle), rồi trả về username. Raise `APIError` để handler trả
  {success, message} + HTTP status đúng.
"""
import logging
import time

from fastapi import Request

from src.core import database as db
from src.core.config import AppConfig
from src.core.security import (APIError, ADMIN_IDLE_TIMEOUT_SECONDS,
                               ADMIN_REAUTH_INTERVAL_SECONDS)
from src.services import ldap_service

logger = logging.getLogger(__name__)


def client_ip(request: Request) -> str | None:
    return request.client.host if request.client else None


def require_internal_ip(request: Request) -> None:
    """Chặn request từ IP ngoài ALLOWED_IPS (rỗng = cho phép tất cả)."""
    if not AppConfig.ALLOWED_IPS:
        return
    ip = client_ip(request)
    if ip not in AppConfig.ALLOWED_IPS:
        db.log_event("access.denied_ip", status="warn", ip=ip,
                     target=request.url.path, detail="IP ngoài danh sách cho phép")
        raise APIError(403, "Truy cập bị từ chối")


def require_admin(request: Request) -> str:
    """Xác thực phiên admin. Trả về username; raise APIError nếu không hợp lệ."""
    session = request.session
    username = session.get("admin_user")
    sid = session.get("sid")
    ip = client_ip(request)
    path = request.url.path

    if not username:
        db.log_event("access.denied_auth", status="warn", ip=ip,
                     target=path, detail="chưa đăng nhập")
        raise APIError(401, "Chưa đăng nhập")

    # Đối chiếu phiên server-side: phát hiện bị thay thế (đăng nhập nơi khác)
    sess = db.get_admin_session(username)
    if not sess or sess["session_id"] != sid:
        session.clear()
        db.log_event("access.denied_auth", actor=username, status="warn",
                     ip=ip, target=path,
                     detail="phiên không hợp lệ hoặc đã bị thay thế")
        raise APIError(401, "Phiên đã kết thúc hoặc tài khoản đã đăng nhập ở nơi khác")

    # Idle timeout: quá lâu không hoạt động → hủy phiên
    if time.time() - sess["last_seen"] > ADMIN_IDLE_TIMEOUT_SECONDS:
        db.delete_admin_session(username)
        session.clear()
        db.log_event("admin.session_timeout", actor=username, status="info", ip=ip,
                     detail=f"hết phiên do nhàn rỗi > {ADMIN_IDLE_TIMEOUT_SECONDS // 60} phút")
        raise APIError(401, "Phiên hết hạn do không hoạt động, vui lòng đăng nhập lại")

    # Tái kiểm tra với AD (throttle): thu hồi phiên nếu user bị disable / rớt quyền
    now = time.time()
    if now - session.get("last_auth_check", 0) > ADMIN_REAUTH_INTERVAL_SECONDS:
        ok, reason = ldap_service.account_still_valid_live(username)
        if not ok:
            db.delete_admin_session(username)
            session.clear()
            db.log_event("access.denied_auth", actor=username, status="warn",
                         ip=ip, target=path, detail=f"thu hồi truy cập: {reason}")
            raise APIError(403, f"Truy cập đã bị thu hồi ({reason}). Vui lòng đăng nhập lại.")
        session["last_auth_check"] = now

    # Còn hạn → trượt mốc nhàn rỗi
    db.touch_admin_session(username, sid)
    return username
