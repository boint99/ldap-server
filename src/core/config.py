# -*- coding: utf-8 -*-
import os
import ssl
from dotenv import load_dotenv

load_dotenv()


def _domain_from_base_dn(base_dn: str) -> str:
    """DC=student,DC=local → student.local"""
    parts = [p.split("=", 1)[1] for p in base_dn.split(",")
             if p.strip().lower().startswith("dc=")]
    return ".".join(parts)


class LDAPConfig:
    SERVER = os.getenv("LDAP_SERVER", "ldaps://localhost")
    PORT = int(os.getenv("LDAP_PORT", 636))
    BASE_DN = os.getenv("LDAP_BASE_DN", "DC=company,DC=local")
    # Tài khoản dịch vụ "tổng" (giữ để tương thích ngược + làm fallback)
    ADMIN_DN = os.getenv("LDAP_ADMIN_DN", "")
    ADMIN_PASSWORD = os.getenv("LDAP_ADMIN_PASSWORD", "")
    # --- Tách 2 vai theo least-privilege ---
    # Account CHỈ-ĐỌC: bind + tra cứu user + đọc policy (không cần quyền ghi).
    READ_DN = os.getenv("LDAP_READ_DN", "") or ADMIN_DN
    READ_PASSWORD = os.getenv("LDAP_READ_PASSWORD", "") or ADMIN_PASSWORD
    # Account CHỉ-RESET: chỉ cần quyền "Reset Password" (+ ghi pwdLastSet) trên OU user.
    RESET_DN = os.getenv("LDAP_RESET_DN", "") or ADMIN_DN
    RESET_PASSWORD = os.getenv("LDAP_RESET_PASSWORD", "") or ADMIN_PASSWORD
    USE_SSL = os.getenv("LDAP_USE_SSL", "true").lower() == "true"
    VERIFY_CERT = os.getenv("LDAP_VERIFY_CERT", "true").lower() == "true"
    # Domain dùng để bind admin bằng UPN (username@domain)
    DOMAIN = os.getenv("LDAP_DOMAIN", "") or _domain_from_base_dn(BASE_DN)
    # Group AD được phép đăng nhập trang admin (DN đầy đủ, khớp cả nested). Rỗng = không dùng group.
    ADMIN_GROUP = os.getenv("LDAP_ADMIN_GROUP", "")
    # Danh sách sAMAccountName được phép đăng nhập admin (cách nhau dấu phẩy). Rỗng = không dùng allowlist.
    ADMIN_USERS = [
        u.strip()
        for u in os.getenv("LDAP_ADMIN_USERS", "").split(",")
        if u.strip()
    ]
    # Nếu CẢ ADMIN_GROUP lẫn ADMIN_USERS đều rỗng → cho phép mọi tài khoản AD hợp lệ (mở).

    @classmethod
    def ssl_context(cls):
        return ssl.CERT_REQUIRED if cls.VERIFY_CERT else ssl.CERT_NONE


class AppConfig:
    SECRET_KEY = os.getenv("SECRET_KEY", os.urandom(24).hex())
    DEBUG = os.getenv("FLASK_DEBUG", "false").lower() == "true"
    HOST = os.getenv("FLASK_HOST", "0.0.0.0")
    PORT = int(os.getenv("FLASK_PORT", 5000))
    ALLOWED_IPS = [
        ip.strip()
        for ip in os.getenv("ALLOWED_IPS", "").split(",")
        if ip.strip()
    ]
    # URL trang đổi mật khẩu (điền vào email nhắc/reset-link)
    APP_URL = os.getenv("APP_URL", "http://localhost")
    # Phiên admin hết hạn sau (giờ)
    SESSION_HOURS = int(os.getenv("SESSION_HOURS", 8))
    # Origin được phép gọi API kèm cookie (dev React). Production qua IIS là same-origin.
    CORS_ORIGINS = [
        o.strip()
        for o in os.getenv("CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173").split(",")
        if o.strip()
    ]
