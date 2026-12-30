# -*- coding: utf-8 -*-
"""Router quản trị: danh sách user, nhật ký, dashboard, cấu hình, gửi link.

Mọi endpoint đều qua `require_admin` (xác thực phiên + tái kiểm tra quyền với AD).
"""
import logging
from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import JSONResponse

from src.api.deps import client_ip, require_admin
from src.core import database as db
from src.core import security as sec
from src.schemas.auth import SendResetLinkIn, SettingsIn
from src.services import ldap_service, mailer, token_service

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/admin", tags=["admin"])

# Các key cấu hình được phép sửa qua API
_EDITABLE_SETTINGS = {"notify_enabled", "notify_days", "notify_hour", "app_url"}


def _json(data: dict, status: int = 200) -> JSONResponse:
    return JSONResponse(content=data, status_code=status)


# --------------------------------------------------------------------------- #
#  Danh sách user + hạn mật khẩu
# --------------------------------------------------------------------------- #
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


@router.get("/users")
def admin_users(admin: str = Depends(require_admin)):
    max_age = int(db.get_setting("max_pwd_age_days") or 0)
    users = [_user_with_expiry(u, max_age) for u in db.get_all_cached_users()]
    return {"success": True, "max_pwd_age_days": max_age,
            "total": len(users), "users": users}


# --------------------------------------------------------------------------- #
#  Nhật ký reset
# --------------------------------------------------------------------------- #
@router.get("/logs")
def admin_logs(admin: str = Depends(require_admin),
               page: int = 1, per_page: int = 50,
               username: str = "", date: str = "",
               from_: str = Query("", alias="from"), to: str = ""):
    page = max(1, page)
    per_page = min(200, max(1, per_page))
    username = username.strip()
    date = date.strip()
    from_date = from_.strip()
    to_date = to.strip()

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

    return {"success": True, "total": total, "page": page, "per_page": per_page,
            "logs": [dict(r) for r in rows]}


@router.get("/audit-logs")
def admin_audit_logs(admin: str = Depends(require_admin),
                     page: int = 1, per_page: int = 50,
                     event: str = "", actor: str = "", status: str = "",
                     date: str = "", from_: str = Query("", alias="from"),
                     to: str = "", q: str = ""):
    """Nhật ký kiểm toán tổng hợp — lọc theo event / actor / status / từ khóa / ngày."""
    page = max(1, page)
    per_page = min(500, max(1, per_page))

    event = event.strip()
    actor = actor.strip()
    status = status.strip()
    date = date.strip()
    from_date = from_.strip()
    to_date = to.strip()
    q = q.strip()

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

    return {"success": True, "total": total, "page": page, "per_page": per_page,
            "events": events, "logs": [dict(r) for r in rows]}


# --------------------------------------------------------------------------- #
#  Dashboard
# --------------------------------------------------------------------------- #
@router.get("/dashboard")
def admin_dashboard(admin: str = Depends(require_admin)):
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

    return {"success": True,
            "resets_today": resets_today,
            "resets_week": resets_week,
            "fails_today": fails_today,
            "total_users": db.cache_count(),
            "expiring_soon": expiring,      # ≤14 ngày
            "expired": expired}


# --------------------------------------------------------------------------- #
#  Cache + cấu hình
# --------------------------------------------------------------------------- #
@router.post("/refresh-cache")
def admin_refresh_cache(request: Request, admin: str = Depends(require_admin)):
    ip = client_ip(request)
    count = ldap_service.refresh_cache()
    if count < 0:
        db.log_event("cache.refresh", actor=admin, status="fail", ip=ip,
                     detail="không kết nối được AD để sync")
        return _json({"success": False, "message": "Không thể kết nối AD để sync"}, 502)
    db.log_event("cache.refresh", actor=admin, status="success", ip=ip,
                 detail=f"đồng bộ {count} user + chính sách AD")
    return {"success": True, "synced": count}


@router.get("/settings")
def admin_get_settings(admin: str = Depends(require_admin)):
    return {"success": True,
            "settings": {k: db.get_setting(k) for k in _EDITABLE_SETTINGS},
            "ad_policy": db.get_domain_policy()}


@router.post("/settings")
def admin_save_settings(request: Request, body: SettingsIn,
                        admin: str = Depends(require_admin)):
    ip = client_ip(request)
    saved = {}
    for key, value in body.model_dump().items():
        if key in _EDITABLE_SETTINGS and value is not None:
            db.set_setting(key, str(value))
            saved[key] = str(value)
    if saved:
        db.log_event("settings.update", actor=admin, status="success", ip=ip,
                     detail=", ".join(f"{k}={v}" for k, v in saved.items()))
    return {"success": True, "saved": saved}


@router.post("/notify-expiring-now")
def admin_notify_now(request: Request, admin: str = Depends(require_admin)):
    from src.jobs.scheduler import notify_expiring_job
    sent = notify_expiring_job()
    db.log_event("notify.run", actor=admin, status="success", ip=client_ip(request),
                 detail=f"gửi thủ công {sent} email nhắc hạn")
    return {"success": True, "sent": sent}


@router.post("/send-reset-link")
def admin_send_reset_link(request: Request, body: SendResetLinkIn,
                          admin: str = Depends(require_admin)):
    ip = client_ip(request)
    # Chỉ nhận uuid bí danh (server tự resolve → username). KHÔNG nhận username
    # tùy ý từ client → chống giả mạo mục tiêu (IDOR).
    handle = (body.uuid or "").strip()
    username = db.username_for_handle(handle)
    if not username:
        db.log_event("reset_link.admin_send", actor=admin, status="fail", ip=ip,
                     detail="uuid bí danh không hợp lệ")
        return _json({"success": False, "message": "Định danh không hợp lệ"}, 400)

    try:
        user = ldap_service.lookup_user(username)
    except Exception as exc:
        logger.error("admin send-reset-link ldap error: %s", exc)
        return _json({"success": False, "message": "Lỗi kết nối LDAP"}, 500)

    if not user:
        return _json({"success": False, "message": f"Không tìm thấy user: {username}"}, 404)
    if sec.is_disabled(user):
        db.log_event("reset_link.admin_send", actor=admin, target=user["username"],
                     status="fail", ip=ip, detail="tài khoản đã bị vô hiệu hóa")
        return _json({"success": False,
                      "message": "Tài khoản đã bị vô hiệu hóa — không thể gửi link đổi mật khẩu."}, 403)
    if not user["mail"]:
        return _json({"success": False, "message": "Tài khoản chưa có email"}, 400)

    raw = token_service.create(user["username"], ttl_seconds=1800)   # link admin: 30 phút
    sent, mail_err = mailer.send_reset_link(user["mail"], user["display_name"],
                                            token_service.reset_link_url(raw),
                                            by_admin=True, ttl_minutes=30)
    if not sent:
        db.log_event("reset_link.admin_send", actor=admin, target=user["username"],
                     status="fail", ip=ip,
                     detail=sec.scrub(f"admin {admin} gửi link lỗi: {mail_err}"))
        return _json({"success": False, "message": mail_err}, 500)

    masked = sec.mask_email(user["mail"])
    logger.info("admin=%s sent reset-link to %s", admin, user["username"])
    db.log_event("reset_link.admin_send", actor=admin, target=user["username"],
                 status="success", ip=ip,
                 detail=f"admin {admin} gửi link cho {user['username']} qua email đã đăng ký")
    return {"success": True, "message": f"Đã gửi link đến {masked}"}
