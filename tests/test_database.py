# -*- coding: utf-8 -*-
"""Test lớp DB (SQLite tạm): uuid7, settings, bí danh handle, cache user,
log_reset (mirror audit), chính sách domain."""
import uuid

from src.core import database as db


def test_uuid7_is_version_7():
    u = uuid.UUID(db.uuid7())
    assert u.version == 7


def test_settings_default_and_override():
    assert db.get_setting("notify_enabled") == "true"   # default
    db.set_setting("notify_enabled", "false")
    assert db.get_setting("notify_enabled") == "false"


def test_handle_stable_and_resolves_back():
    h1 = db.handle_for_username("trietlm1")
    h2 = db.handle_for_username("trietlm1")
    assert h1 == h2                                       # ổn định
    assert db.username_for_handle(h1) == "trietlm1"       # resolve ngược
    assert db.username_for_handle("khong-ton-tai") is None


def test_upsert_and_get_cached_user(fake_user):
    db.upsert_user(fake_user)
    got = db.get_cached_user("nguyenvana")
    assert got["dn"] == fake_user["dn"]
    assert got["mail"] == fake_user["mail"]
    # COLLATE NOCASE → không phân biệt hoa thường
    assert db.get_cached_user("NGUYENVANA") is not None


def test_bulk_sync_removes_absent(fake_user):
    db.upsert_user(fake_user)
    db.upsert_user({**fake_user, "username": "olduser", "dn": "CN=x"})
    db.bulk_sync_users([fake_user])                      # chỉ còn nguyenvana
    assert db.get_cached_user("olduser") is None
    assert db.get_cached_user("nguyenvana") is not None
    assert db.cache_count() == 1


def test_log_reset_mirrors_audit():
    db.log_reset("nguyenvana", "127.0.0.1", "success")
    with db.get_db() as con:
        rl = con.execute("SELECT COUNT(*) FROM reset_logs").fetchone()[0]
        al = con.execute(
            "SELECT COUNT(*) FROM audit_logs WHERE event='password.reset'").fetchone()[0]
    assert rl == 1 and al == 1


def test_log_reset_change_prefix_classified_as_change():
    db.log_reset("nguyenvana", "127.0.0.1", "fail", reason="đổi MK: sai mật khẩu")
    with db.get_db() as con:
        al = con.execute(
            "SELECT COUNT(*) FROM audit_logs WHERE event='password.change'").fetchone()[0]
    assert al == 1


def test_save_and_read_domain_policy():
    db.save_domain_policy({"min_length": 8, "history": 5, "complexity": True,
                           "min_age_days": 1, "max_age_days": 90, "lockout_threshold": 5})
    pol = db.get_domain_policy()
    assert pol["min_length"] == 8 and pol["max_age_days"] == 90
    assert pol["complexity"] is True


def test_log_event_never_raises():
    # ghi log không được làm hỏng luồng chính, kể cả giá trị lạ
    db.log_event("test.event", actor="x", status="info", detail="ok")
    with db.get_db() as con:
        n = con.execute("SELECT COUNT(*) FROM audit_logs WHERE event='test.event'").fetchone()[0]
    assert n == 1
