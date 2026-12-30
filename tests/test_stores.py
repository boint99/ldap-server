# -*- coding: utf-8 -*-
"""Test store in-memory: otp_store (OTP + cooldown + brute-force) và
token_store (link đổi MK: single-use + cooldown)."""
from src.stores import otp_store, token_store


# --- otp_store ------------------------------------------------------------ #
def test_otp_generate_then_check_valid():
    otp, err = otp_store.generate("u1")
    assert err is None and len(otp) == 6 and otp.isdigit()
    ok, msg = otp_store.check("u1", otp)
    assert ok is True


def test_otp_check_does_not_consume_verify_does():
    otp, _ = otp_store.generate("u2")
    assert otp_store.check("u2", otp)[0] is True      # check: không tiêu thụ
    assert otp_store.check("u2", otp)[0] is True      # vẫn còn
    assert otp_store.verify("u2", otp)[0] is True     # verify: tiêu thụ
    ok, msg = otp_store.verify("u2", otp)             # đã bị xóa
    assert ok is False


def test_otp_wrong_code_counts_attempts():
    otp, _ = otp_store.generate("u3")
    ok, msg = otp_store.verify("u3", "000000" if otp != "000000" else "111111")
    assert ok is False and "còn" in msg.lower()


def test_otp_resend_cooldown():
    otp1, err1 = otp_store.generate("u4")
    assert err1 is None
    otp2, err2 = otp_store.generate("u4")             # gọi lại ngay → cooldown
    assert otp2 == "" and err2 is not None and "chờ" in err2


def test_otp_max_attempts_locks():
    otp, _ = otp_store.generate("u5")
    wrong = "000000" if otp != "000000" else "111111"
    last = None
    for _ in range(otp_store.MAX_ATTEMPTS + 1):
        last = otp_store.verify("u5", wrong)
    assert last[0] is False
    # sau khi vượt số lần → entry bị xóa, gửi lại mới được
    assert otp_store.verify("u5", otp)[0] is False


def test_otp_seconds_remaining():
    otp_store.generate("u6")
    assert 0 < otp_store.seconds_remaining("u6") <= otp_store.OTP_EXPIRY_SECONDS
    assert otp_store.seconds_remaining("khong-ton-tai") == 0


# --- token_store ---------------------------------------------------------- #
def test_token_create_verify_consume_single_use():
    raw = token_store.create("alice", ttl_seconds=900)
    assert isinstance(raw, str) and len(raw) > 20
    assert token_store.verify(raw) == "alice"          # verify: không tiêu thụ
    assert token_store.verify(raw) == "alice"          # vẫn còn
    assert token_store.consume(raw) == "alice"         # consume: single-use
    assert token_store.consume(raw) is None            # đã dùng rồi


def test_token_invalid_returns_none():
    assert token_store.verify("khong-hop-le") is None
    assert token_store.consume("khong-hop-le") is None


def test_token_cooldown_after_create():
    token_store.create("bob", ttl_seconds=900)
    assert token_store.cooldown("bob") > 0
    assert token_store.cooldown("nguoi-khac") == 0


def test_token_only_hash_stored():
    raw = token_store.create("carol")
    # raw token KHÔNG được lưu trực tiếp — chỉ sha256
    assert raw not in token_store._store
    import hashlib
    assert hashlib.sha256(raw.encode()).hexdigest() in token_store._store
