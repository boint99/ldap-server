import os
import ssl
from dotenv import load_dotenv

load_dotenv()


class LDAPConfig:
    SERVER = os.getenv("LDAP_SERVER", "ldaps://localhost")
    PORT = int(os.getenv("LDAP_PORT", 636))
    BASE_DN = os.getenv("LDAP_BASE_DN", "DC=company,DC=local")
    ADMIN_DN = os.getenv("LDAP_ADMIN_DN", "")
    ADMIN_PASSWORD = os.getenv("LDAP_ADMIN_PASSWORD", "")
    USE_SSL = os.getenv("LDAP_USE_SSL", "true").lower() == "true"
    VERIFY_CERT = os.getenv("LDAP_VERIFY_CERT", "true").lower() == "true"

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
