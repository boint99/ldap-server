# -*- coding: utf-8 -*-
"""Test API quản trị qua TestClient: đăng nhập (+ 1 phiên/user), me/logout,
chốt require_admin, users/dashboard/settings/logs, chống IDOR ở send-reset-link."""
from src.core import database as db
from src.services import ldap_service, mailer

_ADMIN = {"username": "trietlm1", "display_name": "Luu Minh Triet",
          "mail": "trietlm1@vienthongact.vn"}


def _login(client, monkeypatch, admin=_ADMIN):
    monkeypatch.setattr(ldap_service, "authenticate_admin", lambda u, p: (admin, None))
    monkeypatch.setattr(ldap_service, "account_still_valid_live", lambda u: (True, ""))
    return client.post("/api/admin/login",
                       json={"username": admin["username"], "password": "x"})


# --- guards --------------------------------------------------------------- #
def test_me_requires_auth(client):
    r = client.get("/api/admin/me")
    assert r.status_code == 401
    assert r.json() == {"success": False, "message": "Chưa đăng nhập"}


def test_users_requires_auth(client):
    r = client.get("/api/admin/users")
    assert r.status_code == 401 and r.json()["success"] is False


# --- login ---------------------------------------------------------------- #
def test_login_unauthorized(client, monkeypatch):
    monkeypatch.setattr(ldap_service, "authenticate_admin", lambda u, p: (None, "unauthorized"))
    r = client.post("/api/admin/login", json={"username": "u", "password": "p"})
    assert r.status_code == 401 and "quyền quản trị" in r.json()["message"]


def test_login_disabled_account(client, monkeypatch):
    err = "8009030C: LdapErr ... data 533, v2580"
    monkeypatch.setattr(ldap_service, "authenticate_admin", lambda u, p: (None, err))
    r = client.post("/api/admin/login", json={"username": "u", "password": "p"})
    assert r.status_code == 401 and "vô hiệu hóa" in r.json()["message"]


def test_login_missing_fields(client):
    r = client.post("/api/admin/login", json={"username": ""})
    assert r.status_code == 400


def test_login_success_then_me(client, monkeypatch):
    r = _login(client, monkeypatch)
    assert r.status_code == 200 and r.json()["user"]["username"] == "trietlm1"
    r2 = client.get("/api/admin/me")
    assert r2.status_code == 200 and r2.json()["user"]["username"] == "trietlm1"


def test_single_session_first_wins(client, monkeypatch):
    assert _login(client, monkeypatch).status_code == 200
    # phiên còn hoạt động → đăng nhập lần 2 bị từ chối
    r = client.post("/api/admin/login", json={"username": "trietlm1", "password": "x"})
    assert r.status_code == 409 and r.json()["success"] is False


def test_logout_clears_session(client, monkeypatch):
    _login(client, monkeypatch)
    assert client.post("/api/admin/logout").status_code == 200
    assert client.get("/api/admin/me").status_code == 401


# --- users / dashboard ---------------------------------------------------- #
def test_admin_users_list(client, monkeypatch, fake_user):
    _login(client, monkeypatch)
    db.set_setting("max_pwd_age_days", "90")
    db.upsert_user(fake_user)
    r = client.get("/api/admin/users")
    assert r.status_code == 200
    body = r.json()
    assert body["total"] == 1
    u = body["users"][0]
    assert u["username"] == "nguyenvana" and u["uuid"]      # có bí danh uuid
    assert "dn" not in u                                     # KHÔNG lộ DN cho FE


def test_admin_dashboard(client, monkeypatch):
    _login(client, monkeypatch)
    r = client.get("/api/admin/dashboard")
    assert r.status_code == 200
    for k in ("resets_today", "resets_week", "fails_today", "total_users",
              "expiring_soon", "expired"):
        assert k in r.json()


# --- settings ------------------------------------------------------------- #
def test_admin_settings_get_post(client, monkeypatch):
    _login(client, monkeypatch)
    r_save = client.post("/api/admin/settings", json={"notify_hour": "9"})
    assert r_save.status_code == 200 and r_save.json()["saved"]["notify_hour"] == "9"
    r_get = client.get("/api/admin/settings")
    assert r_get.json()["settings"]["notify_hour"] == "9"
    assert "ad_policy" in r_get.json()


def test_admin_settings_ignores_unknown_key(client, monkeypatch):
    _login(client, monkeypatch)
    r = client.post("/api/admin/settings", json={"evil_key": "x", "app_url": "http://a"})
    saved = r.json()["saved"]
    assert "evil_key" not in saved and saved.get("app_url") == "http://a"


# --- logs / audit --------------------------------------------------------- #
def test_admin_logs(client, monkeypatch):
    _login(client, monkeypatch)
    db.log_reset("nguyenvana", "127.0.0.1", "success")
    r = client.get("/api/admin/logs")
    assert r.status_code == 200 and r.json()["total"] == 1


def test_admin_audit_logs(client, monkeypatch):
    _login(client, monkeypatch)
    db.log_event("admin.test", actor="trietlm1", status="info")
    r = client.get("/api/admin/audit-logs")
    assert r.status_code == 200 and r.json()["total"] >= 1
    assert "events" in r.json()


# --- send-reset-link (IDOR qua uuid) ------------------------------------- #
def test_send_reset_link_bad_uuid(client, monkeypatch):
    _login(client, monkeypatch)
    r = client.post("/api/admin/send-reset-link", json={"uuid": "khong-ton-tai"})
    assert r.status_code == 400 and "Định danh" in r.json()["message"]


def test_send_reset_link_success(client, monkeypatch, fake_user):
    _login(client, monkeypatch)
    db.upsert_user(fake_user)
    handle = db.handle_for_username("nguyenvana")         # server cấp uuid bí danh
    monkeypatch.setattr(ldap_service, "lookup_user", lambda u: fake_user)
    monkeypatch.setattr(mailer, "send_reset_link", lambda *a, **k: (True, ""))
    r = client.post("/api/admin/send-reset-link", json={"uuid": handle})
    assert r.status_code == 200 and r.json()["success"] is True
