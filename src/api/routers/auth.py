# -*- coding: utf-8 -*-
"""Router xác thực admin: đăng nhập / đăng xuất / thông tin phiên.

- /login  : qua require_internal_ip; bind AD bằng credentials người dùng + check quyền.
- /logout : không cần auth (giải phóng phiên hiện có nếu có).
- /me     : qua require_admin.
"""
import logging
import secrets
import time

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse

from src.api.deps import client_ip, require_admin, require_internal_ip
from src.core import database as db
from src.core import security as sec
from src.schemas.auth import AdminLoginIn
from src.services import ldap_service

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/admin", tags=["admin-auth"])


def _json(data: dict, status: int = 200) -> JSONResponse:
    return JSONResponse(content=data, status_code=status)


@router.post("/login", dependencies=[Depends(require_internal_ip)])
def admin_login(request: Request, body: AdminLoginIn):
    ip = client_ip(request)
    username = body.username.strip()
    password = body.password
    if not username or not password:
        return _json({"success": False, "message": "Thiếu tên đăng nhập hoặc mật khẩu"}, 400)

    user, err = ldap_service.authenticate_admin(username, password)
    if not user:
        # Phân loại lý do để báo đúng cho admin. Chỉ nêu rõ các trạng thái cần người
        # dùng hành động (vô hiệu hóa / bị khóa / MK hết hạn) — còn sai mật khẩu /
        # không tồn tại giữ chung chung để KHÔNG lộ tài khoản nào có thật.
        code = sec.bind_subcode(err) if err and err != "unauthorized" else ""
        if err == "unauthorized":
            msg = "Tài khoản không có quyền quản trị"
        elif code == "533":
            msg = sec.DISABLED_MSG
        elif code == "775":
            msg = "Tài khoản đang bị khóa (đăng nhập sai quá nhiều lần)"
        elif code in ("532", "773"):
            msg = "Mật khẩu đã hết hạn hoặc cần đổi — vui lòng dùng chức năng Quên mật khẩu"
        else:
            msg = "Sai thông tin đăng nhập hoặc không có quyền"
        db.log_event("admin.login", actor=username, status="fail", ip=ip, detail=msg)
        return _json({"success": False, "message": msg}, 401)

    # 1 phiên/user (first-wins): nếu đã có phiên đang hoạt động (chưa quá idle) → từ chối
    existing = db.get_admin_session(user["username"])
    if existing and (time.time() - existing["last_seen"] <= sec.ADMIN_IDLE_TIMEOUT_SECONDS):
        logger.info("admin login DENIED (đã có phiên) | user=%s | ip=%s", user["username"], ip)
        db.log_event("admin.login", actor=user["username"], status="fail", ip=ip,
                     detail="tài khoản đang đăng nhập ở nơi khác (first-wins)")
        return _json({"success": False,
                      "message": "Tài khoản đang đăng nhập ở nơi khác. "
                                 "Vui lòng đăng xuất phiên kia hoặc thử lại sau khi phiên đó hết hạn."}, 409)

    sid = secrets.token_urlsafe(16)
    session = request.session
    session["admin_user"] = user["username"]
    session["sid"] = sid
    session["last_auth_check"] = time.time()   # vừa xác thực → hoãn tái kiểm tra 1 chu kỳ
    db.upsert_admin_session(user["username"], sid)
    logger.info("admin login OK | user=%s | ip=%s", user["username"], ip)
    db.log_event("admin.login", actor=user["username"], status="success", ip=ip)
    return {"success": True, "user": {"username": user["username"],
                                      "display_name": user["display_name"]}}


@router.post("/logout")
def admin_logout(request: Request):
    session = request.session
    actor = session.get("admin_user")
    if actor:
        db.delete_admin_session(actor)   # giải phóng phiên để đăng nhập lại ngay
    session.clear()
    if actor:
        db.log_event("admin.logout", actor=actor, status="success", ip=client_ip(request))
    return {"success": True}


@router.get("/me")
def admin_me(admin: str = Depends(require_admin)):
    cached = db.get_cached_user(admin)
    return {"success": True, "user": {
        "username": admin,
        "display_name": cached["display_name"] if cached else admin,
    }}
