# -*- coding: utf-8 -*-
"""Lớp LDAP tập trung: kết nối (đọc/reset), tra cứu user, reset mật khẩu,
đồng bộ cache, đọc chính sách domain, xác thực admin.

Tách 2 tài khoản dịch vụ theo least-privilege:
  - READ  (LDAP_READ_DN):  bind + tra cứu + đọc policy (không cần quyền ghi).
  - RESET (LDAP_RESET_DN): chỉ MODIFY unicodePwd (quyền "Reset Password").
"""
import datetime
import logging
import re

from ldap3 import (ALL, MODIFY_REPLACE, Connection, Server, Tls)

from src.core import database as db
from src.core.config import LDAPConfig
from src.core.security import encode_pw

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

# Attribute đầy đủ cho tra cứu 1 user (thêm department/title cho check-user)
_FIND_ATTRS = ["sAMAccountName", "distinguishedName", "displayName", "mail",
               "userAccountControl", "pwdLastSet", "department", "title"]


# --------------------------------------------------------------------------- #
#  Kết nối
# --------------------------------------------------------------------------- #
def get_connection() -> Connection:
    """Kết nối bằng tài khoản dịch vụ CHỈ-ĐỌC (bind + tra cứu + đọc policy)."""
    tls = Tls(validate=LDAPConfig.ssl_context())
    server = Server(LDAPConfig.SERVER, port=LDAPConfig.PORT,
                    use_ssl=LDAPConfig.USE_SSL, tls=tls, get_info=ALL)
    return Connection(server, LDAPConfig.READ_DN, LDAPConfig.READ_PASSWORD, auto_bind=True)


def get_reset_connection() -> Connection:
    """Kết nối bằng tài khoản dịch vụ CHỈ-RESET — chỉ dùng cho MODIFY unicodePwd.

    Tách khỏi tài khoản đọc để áp least-privilege: account này chỉ cần quyền
    'Reset Password' (+ ghi pwdLastSet) trên OU chứa user, không cần đọc gì.
    get_info=None vì MODIFY bằng bytes thô không cần schema."""
    tls = Tls(validate=LDAPConfig.ssl_context())
    server = Server(LDAPConfig.SERVER, port=LDAPConfig.PORT,
                    use_ssl=LDAPConfig.USE_SSL, tls=tls, get_info=None)
    return Connection(server, LDAPConfig.RESET_DN, LDAPConfig.RESET_PASSWORD, auto_bind=True)


# --------------------------------------------------------------------------- #
#  Tra cứu 1 user
# --------------------------------------------------------------------------- #
def _raw_filetime(attr) -> int:
    """Lấy FILETIME nguyên thủy (ldap3 có thể format pwdLastSet thành datetime)."""
    try:
        return int(attr.raw_values[0])
    except (AttributeError, IndexError, ValueError, TypeError):
        return 0


def find_user(conn: Connection, username: str) -> dict | None:
    safe_username = re.sub(r"[\\*()\x00/]", "", username)
    conn.search(LDAPConfig.BASE_DN, f"(sAMAccountName={safe_username})",
                attributes=_FIND_ATTRS)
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


def lookup_user(username: str) -> dict | None:
    """Đọc user từ cache trước; miss thì query AD 1 lần rồi nạp vào cache."""
    cached = db.get_cached_user(username)
    if cached:
        return cached
    conn = get_connection()
    user = find_user(conn, username)
    conn.unbind()
    if user:
        db.upsert_user(user)
    return user


# --------------------------------------------------------------------------- #
#  Reset mật khẩu (admin) bằng tài khoản dịch vụ CHỈ-RESET
# --------------------------------------------------------------------------- #
def reset_ad_password(user_dn: str, new_password: str) -> tuple[bool, dict]:
    """Reset MK (admin) bằng tài khoản dịch vụ CHỈ-RESET. Tự mở & đóng kết nối.

    Trả (ok, ldap_result) — tách kết nối reset khỏi kết nối đọc để least-privilege."""
    conn = get_reset_connection()
    try:
        ok = conn.modify(user_dn, {"unicodePwd": [(MODIFY_REPLACE, [encode_pw(new_password)])]})
        return ok, dict(conn.result)
    finally:
        conn.unbind()


def account_still_valid_live(username: str) -> tuple[bool, str]:
    """Tái kiểm tra tài khoản TRỰC TIẾP với AD (không qua cache) cho phiên đang mở:
    còn tồn tại? chưa bị khóa (ACCOUNTDISABLE)? còn quyền admin (nhóm/user)?

    Trả (ok, lý do). Lỗi AD (DC chập chờn) → fail-open có cảnh báo: KHÔNG tự khóa
    admin đang làm việc, nhưng ghi log để rà soát. Cache được đồng bộ lại khi đọc OK."""
    try:
        conn = get_connection()
        try:
            user = find_user(conn, username)
            if not user:
                return False, "tài khoản không còn tồn tại"
            if user["uac"] & UAC_ACCOUNTDISABLE:
                return False, "tài khoản đã bị khóa"
            if not _is_authorized_admin(conn, user["username"]):
                return False, "không còn quyền admin"
            db.upsert_user(user)   # giữ cache nhất quán với AD
            return True, ""
        finally:
            conn.unbind()
    except Exception as exc:
        logger.warning("re-auth AD lookup lỗi | user=%s | %s", username, exc)
        return True, ""   # fail-open (đã log) — tránh tự khóa khi DC lỗi


# --------------------------------------------------------------------------- #
#  Đồng bộ toàn bộ user AD vào cache
# --------------------------------------------------------------------------- #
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
        # pwdLastSet/userAccountControl: đọc RAW để tránh ldap3 tự format pwdLastSet
        # thành datetime (khiến _to_int trả 0 → cache sai, pre-check tuổi tối thiểu hỏng)
        raw = e.get("raw_attributes") or {}
        users.append({
            "username":     sam,
            "dn":           e.get("dn", ""),
            "display_name": _scalar(attrs.get("displayName")) or sam,
            "mail":         _scalar(attrs.get("mail")) or "",
            "uac":          _raw_scalar_int(raw.get("userAccountControl")),
            "pwd_last_set": _raw_scalar_int(raw.get("pwdLastSet")),
        })
    return users


def _raw_scalar_int(val) -> int:
    """Lấy giá trị nguyên thủy (bytes/list) → int. Dùng cho attr thời gian/cờ."""
    if isinstance(val, list):
        val = val[0] if val else None
    if val is None:
        return 0
    try:
        return int(val.decode() if isinstance(val, (bytes, bytearray)) else val)
    except (ValueError, TypeError, AttributeError):
        return 0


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


# --------------------------------------------------------------------------- #
#  Chính sách mật khẩu domain
# --------------------------------------------------------------------------- #
# Sentinel "never" của AD cho maxPwdAge/minPwdAge (0x8000000000000000)
_FILETIME_NEVER = -0x8000000000000000
# bit DOMAIN_PASSWORD_COMPLEX trong pwdProperties
_PWD_COMPLEX = 0x1


def _raw_int(entry, name: str) -> int:
    """Đọc giá trị NGUYÊN THỦY (raw) của attribute — tránh ldap3 tự format thành
       datetime/timedelta làm sai số."""
    try:
        raw = entry[name].raw_values[0]
        return int(raw.decode() if isinstance(raw, bytes) else raw)
    except Exception:
        return 0


def _filetime_to_days(raw: int) -> int:
    """FILETIME âm (100ns) → số ngày. 0 hoặc 'never' → 0 (không giới hạn)."""
    if not raw or raw == _FILETIME_NEVER:
        return 0
    return abs(raw) // 10_000_000 // 86400


def get_max_password_age(conn: Connection) -> int:
    """maxPwdAge của domain là FILETIME ÂM. Trả về số ngày, 0 = không giới hạn."""
    conn.search(LDAPConfig.BASE_DN, "(objectClass=domainDNS)",
                attributes=["maxPwdAge"], search_scope="BASE")
    if not conn.entries:
        return 0
    return _filetime_to_days(_raw_int(conn.entries[0], "maxPwdAge"))


def get_domain_policy(conn: Connection) -> dict:
    """Query Default Domain Policy (chính sách mật khẩu cấp domain) từ AD."""
    conn.search(
        LDAPConfig.BASE_DN, "(objectClass=domainDNS)",
        attributes=["minPwdLength", "pwdHistoryLength", "pwdProperties",
                    "minPwdAge", "maxPwdAge", "lockoutThreshold"],
        search_scope="BASE",
    )
    if not conn.entries:
        return {}
    e = conn.entries[0]
    props = _raw_int(e, "pwdProperties")
    return {
        "min_length":        _raw_int(e, "minPwdLength"),
        "history":           _raw_int(e, "pwdHistoryLength"),
        "complexity":        bool(props & _PWD_COMPLEX),
        "min_age_days":      _filetime_to_days(_raw_int(e, "minPwdAge")),
        "max_age_days":      _filetime_to_days(_raw_int(e, "maxPwdAge")),
        "lockout_threshold": _raw_int(e, "lockoutThreshold"),
    }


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


# --------------------------------------------------------------------------- #
#  Xác thực admin (bind bằng chính credentials của người đăng nhập)
# --------------------------------------------------------------------------- #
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

    Trả về (user_dict, None) nếu hợp lệ; (None, lý_do) nếu không:
      - lý_do = chuỗi lỗi bind của AD (chứa 'data 533/775/52e...') khi bind thất bại
        → caller phân loại để báo đúng (vô hiệu hóa / bị khóa / sai mật khẩu);
      - lý_do = 'unauthorized' khi bind OK nhưng không đủ quyền admin;
      - lý_do = None khi không tìm thấy user sau khi bind."""
    safe = re.sub(r"[\\*()\x00/]", "", username)
    upn = username if "@" in username else f"{safe}@{LDAPConfig.DOMAIN}"
    tls = Tls(validate=LDAPConfig.ssl_context())
    server = Server(LDAPConfig.SERVER, port=LDAPConfig.PORT,
                    use_ssl=LDAPConfig.USE_SSL, tls=tls, get_info=ALL)
    try:
        conn = Connection(server, upn, password, auto_bind=True)   # sai mật khẩu → raise
    except Exception as exc:
        logger.info("admin login FAIL | user=%s | %s", username, exc)
        return None, str(exc)

    try:
        conn.search(LDAPConfig.BASE_DN, f"(sAMAccountName={safe})",
                    attributes=["sAMAccountName", "displayName", "mail"])
        if not conn.entries:
            return None, None
        e = conn.entries[0]
        real_sam = str(e.sAMAccountName) if e.sAMAccountName else safe
        if not _is_authorized_admin(conn, real_sam):
            logger.info("admin login DENIED (khong du quyen) | user=%s", username)
            return None, "unauthorized"
        return {
            "username":     real_sam,
            "display_name": str(e.displayName) if e.displayName else real_sam,
            "mail":         str(e.mail) if e.mail else "",
        }, None
    finally:
        conn.unbind()


def refresh_cache() -> int:
    """Kéo toàn bộ user AD → sync vào cache + lưu maxPwdAge. Trả về số user đã sync.

    Non-fatal: nếu AD lỗi, ghi warning và trả -1 (caller tự fallback)."""
    try:
        conn = get_connection()
        users = fetch_all_users(conn)
        policy = get_domain_policy(conn)
        conn.unbind()
        count = db.bulk_sync_users(users)
        db.save_domain_policy(policy)
        logger.info(
            "Cache AD: %d user | policy: min_len=%s history=%s complexity=%s "
            "min_age=%sd max_age=%sd",
            count, policy.get("min_length"), policy.get("history"),
            policy.get("complexity"), policy.get("min_age_days"),
            policy.get("max_age_days"),
        )
        return count
    except Exception as exc:
        logger.warning("Không thể sync cache AD: %s", exc)
        return -1
