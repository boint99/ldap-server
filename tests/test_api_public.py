# -*- coding: utf-8 -*-
"""Test API công khai qua TestClient. LDAP + SMTP được mock (không đụng AD thật).

Kiểm: hợp đồng {success, message[, source, data]}, HTTP status, luồng OTP/token,
đổi mật khẩu, chặn IP.
"""
from src.core.config import AppConfig
from src.services import ldap_service, mailer
from src.stores import otp_store, token_store


class _DummyReadConn:
    def unbind(self):
        pass


def _patch_read(monkeypatch, user):
    monkeypatch.setattr(ldap_service, "get_connection", lambda: _DummyReadConn())
    monkeypatch.setattr(ldap_service, "find_user", lambda conn, u: user)
    monkeypatch.setattr(ldap_service, "lookup_user", lambda u: user)


# --- health --------------------------------------------------------------- #
def test_health(client):
    r = client.get("/api/health")
    assert r.status_code == 200 and r.json()["status"] == "ok"


# --- check-user ----------------------------------------------------------- #
def test_check_user_missing(client):
    r = client.get("/api/check-user")
    assert r.status_code == 400
    body = r.json()
    assert body["success"] is False and body["source"] == "active_directory"


def test_check_user_not_found(client, monkeypatch):
    _patch_read(monkeypatch, None)
    r = client.get("/api/check-user", params={"username": "zzz"})
    assert r.status_code == 404 and r.json()["success"] is False


def test_check_user_found(client, monkeypatch, fake_user):
    _patch_read(monkeypatch, fake_user)
    r = client.get("/api/check-user", params={"username": "nguyenvana"})
    assert r.status_code == 200
    du = r.json()["data"]["domain_user"]
    assert du["username"] == "nguyenvana" and du["enabled"] is True


def test_check_user_ip_blocked(client, monkeypatch):
    monkeypatch.setattr(AppConfig, "ALLOWED_IPS", ["9.9.9.9"])
    r = client.get("/api/check-user", params={"username": "x"})
    assert r.status_code == 403 and r.json()["success"] is False


# --- send-otp ------------------------------------------------------------- #
def test_send_otp_success(client, monkeypatch, fake_user):
    _patch_read(monkeypatch, fake_user)
    monkeypatch.setattr(mailer, "send_otp", lambda *a, **k: (True, ""))
    r = client.post("/api/send-otp", json={"username": "nguyenvana"})
    assert r.status_code == 200
    assert r.json()["success"] is True
    assert "nguyenvana" in otp_store._store          # OTP đã tạo server-side


def test_send_otp_not_found(client, monkeypatch):
    _patch_read(monkeypatch, None)
    r = client.post("/api/send-otp", json={"username": "zzz"})
    assert r.status_code == 404


def test_send_otp_disabled(client, monkeypatch, fake_user):
    _patch_read(monkeypatch, {**fake_user, "uac": 0x0002})
    r = client.post("/api/send-otp", json={"username": "nguyenvana"})
    assert r.status_code == 403


def test_send_otp_no_email(client, monkeypatch, fake_user):
    _patch_read(monkeypatch, {**fake_user, "mail": ""})
    r = client.post("/api/send-otp", json={"username": "nguyenvana"})
    assert r.status_code == 400


def test_send_otp_missing_username(client):
    r = client.post("/api/send-otp", json={})
    assert r.status_code == 400


# --- verify-otp / otp-status --------------------------------------------- #
def test_verify_otp_ok_and_wrong(client):
    otp, _ = otp_store.generate("nguyenvana")
    r_ok = client.post("/api/verify-otp", json={"username": "nguyenvana", "otp": otp})
    assert r_ok.status_code == 200 and r_ok.json()["success"] is True
    wrong = "000000" if otp != "000000" else "111111"
    r_bad = client.post("/api/verify-otp", json={"username": "nguyenvana", "otp": wrong})
    assert r_bad.status_code == 400


def test_otp_status(client):
    otp_store.generate("nguyenvana")
    r = client.get("/api/otp-status", params={"username": "nguyenvana"})
    assert r.status_code == 200 and r.json()["seconds"] > 0


# --- reset-password (OTP) ------------------------------------------------- #
def test_reset_password_success(client, monkeypatch, fake_user):
    _patch_read(monkeypatch, fake_user)
    monkeypatch.setattr(ldap_service, "reset_ad_password", lambda dn, pw: (True, {}))
    otp, _ = otp_store.generate("nguyenvana")
    r = client.post("/api/reset-password", json={
        "username": "nguyenvana", "otp": otp, "new_password": "Qz!9Kx#7Lm2"})
    assert r.status_code == 200 and r.json()["success"] is True


def test_reset_password_bad_otp(client):
    otp_store.generate("nguyenvana")
    r = client.post("/api/reset-password", json={
        "username": "nguyenvana", "otp": "999999", "new_password": "Qz!9Kx#7Lm2"})
    assert r.status_code == 400


def test_reset_password_weak(client, monkeypatch, fake_user):
    _patch_read(monkeypatch, fake_user)
    monkeypatch.setattr(ldap_service, "reset_ad_password", lambda dn, pw: (True, {}))
    otp, _ = otp_store.generate("nguyenvana")
    r = client.post("/api/reset-password", json={
        "username": "nguyenvana", "otp": otp, "new_password": "password1"})
    assert r.status_code == 400 and r.json()["success"] is False


def test_reset_password_ldap_fail(client, monkeypatch, fake_user):
    _patch_read(monkeypatch, fake_user)
    monkeypatch.setattr(ldap_service, "reset_ad_password",
                        lambda dn, pw: (False, {"description": "insufficientAccessRights", "message": ""}))
    otp, _ = otp_store.generate("nguyenvana")
    r = client.post("/api/reset-password", json={
        "username": "nguyenvana", "otp": otp, "new_password": "Qz!9Kx#7Lm2"})
    assert r.status_code == 400 and r.json()["success"] is False


# --- change-password (bind bằng MK cũ) ----------------------------------- #
class _FakeUserConn:
    def __init__(self, bind_ok=True, modify_ok=True):
        self._bind_ok = bind_ok
        self._modify_ok = modify_ok
        self.result = {"description": "success", "message": ""}

    def bind(self):
        if not self._bind_ok:
            self.result = {"description": "invalidCredentials",
                           "message": "8009030C: LdapErr ... data 52e, v2580"}
        return self._bind_ok

    def modify(self, dn, changes):
        if not self._modify_ok:
            self.result = {"description": "constraintViolation", "message": ""}
        return self._modify_ok

    def unbind(self):
        pass


def _patch_change_conn(monkeypatch, fake_conn):
    import src.api.routers.password as p
    monkeypatch.setattr(p, "Tls", lambda *a, **k: None)
    monkeypatch.setattr(p, "Server", lambda *a, **k: None)
    monkeypatch.setattr(p, "Connection", lambda *a, **k: fake_conn)


def test_change_password_missing(client):
    r = client.post("/api/change-password", json={"username": "nguyenvana"})
    assert r.status_code == 400


def test_change_password_same_old_new(client):
    r = client.post("/api/change-password", json={
        "username": "nguyenvana", "old_password": "Aa1@aaaa", "new_password": "Aa1@aaaa"})
    assert r.status_code == 400 and "khác" in r.json()["message"]


def test_change_password_success(client, monkeypatch, fake_user):
    _patch_read(monkeypatch, fake_user)
    _patch_change_conn(monkeypatch, _FakeUserConn(bind_ok=True, modify_ok=True))
    r = client.post("/api/change-password", json={
        "username": "nguyenvana", "old_password": "OldP@ss123", "new_password": "Qz!9Kx#7Lm2"})
    assert r.status_code == 200 and r.json()["success"] is True


def test_change_password_wrong_old(client, monkeypatch, fake_user):
    _patch_read(monkeypatch, fake_user)
    _patch_change_conn(monkeypatch, _FakeUserConn(bind_ok=False))
    r = client.post("/api/change-password", json={
        "username": "nguyenvana", "old_password": "WrongOld1@", "new_password": "Qz!9Kx#7Lm2"})
    assert r.status_code == 400 and "không đúng" in r.json()["message"]


# --- request-reset-link / verify / reset-with-token ----------------------- #
def test_request_reset_link_success(client, monkeypatch, fake_user):
    _patch_read(monkeypatch, fake_user)
    monkeypatch.setattr(mailer, "send_reset_link", lambda *a, **k: (True, ""))
    r = client.post("/api/request-reset-link", json={"username": "nguyenvana"})
    assert r.status_code == 200 and r.json()["success"] is True
    assert len(token_store._store) == 1                 # token đã tạo


def test_verify_reset_token(client, fake_user):
    from src.core import database as db
    db.upsert_user(fake_user)
    raw = token_store.create("nguyenvana", ttl_seconds=900)
    r = client.get("/api/verify-reset-token", params={"token": raw})
    assert r.status_code == 200 and r.json()["valid"] is True


def test_verify_reset_token_invalid(client):
    r = client.get("/api/verify-reset-token", params={"token": "khong-hop-le"})
    assert r.status_code == 400 and r.json()["valid"] is False


def test_reset_with_token_success(client, monkeypatch, fake_user):
    _patch_read(monkeypatch, fake_user)
    monkeypatch.setattr(ldap_service, "reset_ad_password", lambda dn, pw: (True, {}))
    raw = token_store.create("nguyenvana", ttl_seconds=900)
    r = client.post("/api/reset-with-token", json={
        "token": raw, "new_password": "Qz!9Kx#7Lm2"})
    assert r.status_code == 200 and r.json()["success"] is True
    assert token_store.consume(raw) is None             # token đã bị tiêu thụ


def test_reset_with_token_invalid(client):
    r = client.post("/api/reset-with-token", json={
        "token": "khong-hop-le", "new_password": "Qz!9Kx#7Lm2"})
    assert r.status_code == 400
