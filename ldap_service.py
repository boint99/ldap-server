# -*- coding: utf-8 -*-
"""Đồng bộ toàn bộ user AD vào cache SQLite (bảng ad_users).

Mục đích: tránh query LDAP nhiều lần. Các luồng đọc (check-user, send-otp,
danh sách admin) đọc từ cache; chỉ sync lại định kỳ hoặc khi cần.
"""
import datetime
import logging
import re

from ldap3 import ALL, Connection, Server, Tls

import db
from config import LDAPConfig

logger = logging.getLogger(__name__)

# userAccountControl flags
UAC_ACCOUNTDISABLE     = 0x0002
UAC_DONT_EXPIRE_PASSWD = 0x10000

# FILETIME: số khoảng 100ns giữa 1601-01-01 và 1970-01-01 (Unix epoch)
_EPOCH_DIFF = 116444736000000000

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


def get_max_password_age(conn: Connection) -> int:
    """maxPwdAge của domain là FILETIME ÂM. Trả về số ngày, 0 = không giới hạn."""
    conn.search(LDAPConfig.BASE_DN, "(objectClass=domainDNS)",
                attributes=["maxPwdAge"], search_scope="BASE")
    if not conn.entries:
        return 0
    raw = _to_int(conn.entries[0].maxPwdAge.value if conn.entries[0].maxPwdAge else 0)
    if raw == 0:
        return 0
    return abs(raw) // 10_000_000 // 86400


def calc_expiry(pwd_last_set: int, max_age_days: int, uac: int = 0):
    """Trả về (status, expiry_date).
       status ∈ {'never','must_change','active'}; expiry_date=None nếu không áp dụng."""
    if uac & UAC_DONT_EXPIRE_PASSWD:
        return "never", None
    if not pwd_last_set:
        return "must_change", None
    if not max_age_days:
        return "never", None
    ts = (pwd_last_set - _EPOCH_DIFF) / 10_000_000
    changed = datetime.datetime.fromtimestamp(ts, datetime.timezone.utc)
    return "active", (changed + datetime.timedelta(days=max_age_days)).date()


# OID matching rule "in chain" → khớp cả group lồng nhau (nested membership)
_LDAP_MATCHING_RULE_IN_CHAIN = "1.2.840.113556.1.4.1941"


def _is_authorized_admin(conn: Connection, sam: str) -> bool:
    """Quyền admin nếu: không cấu hình gì (mở), HOẶC nằm trong ADMIN_USERS,
       HOẶC là thành viên (kể cả nested) của ADMIN_GROUP."""
    users = LDAPConfig.ADMIN_USERS
    group = LDAPConfig.ADMIN_GROUP
    if not users and not group:
        return True                                  # chưa giới hạn → mở
    if users and sam.lower() in [u.lower() for u in users]:
        return True
    if group:
        safe = re.sub(r"[\\*()\x00/]", "", sam)
        conn.search(
            LDAPConfig.BASE_DN,
            f"(&(sAMAccountName={safe})(memberOf:{_LDAP_MATCHING_RULE_IN_CHAIN}:={group}))",
            attributes=["cn"],
        )
        if conn.entries:
            return True
    return False


def authenticate_admin(username: str, password: str):
    """Bind LDAP bằng chính credentials của admin + kiểm tra quyền (group/user).
       Trả về dict user nếu hợp lệ, None nếu sai mật khẩu hoặc không có quyền."""
    safe = re.sub(r"[\\*()\x00/]", "", username)
    upn = username if "@" in username else f"{safe}@{LDAPConfig.DOMAIN}"
    tls = Tls(validate=LDAPConfig.ssl_context())
    server = Server(LDAPConfig.SERVER, port=LDAPConfig.PORT,
                    use_ssl=LDAPConfig.USE_SSL, tls=tls, get_info=ALL)
    try:
        conn = Connection(server, upn, password, auto_bind=True)   # sai mật khẩu → raise
    except Exception as exc:
        logger.info("admin login FAIL | user=%s | %s", username, exc)
        return None

    try:
        conn.search(LDAPConfig.BASE_DN, f"(sAMAccountName={safe})",
                    attributes=["sAMAccountName", "displayName", "mail"])
        if not conn.entries:
            return None
        e = conn.entries[0]
        real_sam = str(e.sAMAccountName) if e.sAMAccountName else safe
        if not _is_authorized_admin(conn, real_sam):
            logger.info("admin login DENIED (khong du quyen) | user=%s", username)
            return None
        return {
            "username":     real_sam,
            "display_name": str(e.displayName) if e.displayName else real_sam,
            "mail":         str(e.mail) if e.mail else "",
        }
    finally:
        conn.unbind()


def refresh_cache() -> int:
    """Kéo toàn bộ user AD → sync vào cache + lưu maxPwdAge. Trả về số user đã sync.

    Non-fatal: nếu AD lỗi, ghi warning và trả -1 (caller tự fallback)."""
    try:
        conn = _get_connection()
        users = fetch_all_users(conn)
        max_age = get_max_password_age(conn)
        conn.unbind()
        count = db.bulk_sync_users(users)
        db.set_setting("max_pwd_age_days", str(max_age))
        logger.info("Cache user AD: đã sync %d user, maxPwdAge=%d ngày", count, max_age)
        return count
    except Exception as exc:
        logger.warning("Không thể sync cache user AD: %s", exc)
        return -1
