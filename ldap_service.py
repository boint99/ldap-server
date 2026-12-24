# -*- coding: utf-8 -*-
"""Đồng bộ toàn bộ user AD vào cache SQLite (bảng ad_users).

Mục đích: tránh query LDAP nhiều lần. Các luồng đọc (check-user, send-otp,
danh sách admin) đọc từ cache; chỉ sync lại định kỳ hoặc khi cần.
"""
import logging

from ldap3 import ALL, Connection, Server, Tls

import db
from config import LDAPConfig

logger = logging.getLogger(__name__)

# Lọc tài khoản người dùng thật (bỏ computer account)
_USER_FILTER = "(&(objectCategory=person)(objectClass=user)(sAMAccountName=*))"
_ATTRS = ["sAMAccountName", "distinguishedName", "displayName",
          "mail", "userAccountControl", "pwdLastSet"]


def _get_connection() -> Connection:
    tls = Tls(validate=LDAPConfig.ssl_context())
    server = Server(LDAPConfig.SERVER, port=LDAPConfig.PORT,
                    use_ssl=LDAPConfig.USE_SSL, tls=tls, get_info=ALL)
    return Connection(server, LDAPConfig.ADMIN_DN, LDAPConfig.ADMIN_PASSWORD, auto_bind=True)


def fetch_all_users(conn: Connection) -> list[dict]:
    """Phân trang (AD giới hạn 1000/query) → trả về list tất cả user."""
    entries = conn.extend.standard.paged_search(
        search_base=LDAPConfig.BASE_DN,
        search_filter=_USER_FILTER,
        attributes=_ATTRS,
        paged_size=500,
        generator=False,
    )
    users = []
    for e in entries:
        attrs = e.get("attributes")
        if not attrs:
            continue
        sam = _scalar(attrs.get("sAMAccountName"))
        if not sam:
            continue
        users.append({
            "username":     sam,
            "dn":           e.get("dn", ""),
            "display_name": _scalar(attrs.get("displayName")) or sam,
            "mail":         _scalar(attrs.get("mail")) or "",
            "uac":          _to_int(attrs.get("userAccountControl")),
            "pwd_last_set": _to_int(attrs.get("pwdLastSet")),
        })
    return users


def _scalar(val):
    """Chuẩn hóa attribute về giá trị đơn (ldap3 có thể trả list)."""
    if isinstance(val, list):
        return val[0] if val else ""
    return val if val is not None else ""


def _to_int(val) -> int:
    """pwdLastSet/UAC có thể là int, datetime, hoặc list — ép về int an toàn."""
    if isinstance(val, list):
        val = val[0] if val else 0
    if isinstance(val, int):
        return val
    try:
        return int(val)
    except (ValueError, TypeError):
        return 0


def refresh_cache() -> int:
    """Kéo toàn bộ user AD → sync vào cache. Trả về số user đã sync.

    Non-fatal: nếu AD lỗi, ghi warning và trả -1 (caller tự fallback)."""
    try:
        conn = _get_connection()
        users = fetch_all_users(conn)
        conn.unbind()
        count = db.bulk_sync_users(users)
        logger.info("Cache user AD: đã sync %d user", count)
        return count
    except Exception as exc:
        logger.warning("Không thể sync cache user AD: %s", exc)
        return -1
