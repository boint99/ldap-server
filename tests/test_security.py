# -*- coding: utf-8 -*-
"""Test lớp bảo mật thuần (không cần AD/DB): validate_password, mask_email, scrub,
ánh xạ lỗi bind/change, is_disabled, encode_pw, min_age_remaining_days."""
import pytest

from src.core import security as sec


# --- validate_password ---------------------------------------------------- #
def test_password_too_short():
    assert sec.validate_password("Ab1@", "user") is not None


def test_password_missing_classes():
    # đủ dài, không chuỗi yếu/liên tiếp, nhưng thiếu ký tự đặc biệt
    msg = sec.validate_password("Xmzqkptr9", "user")
    assert msg is not None and "ký tự đặc biệt" in msg


def test_password_rejects_weak_substring():
    msg = sec.validate_password("Xqw!password2025", "user")
    assert msg is not None and "dễ đoán" in msg


def test_password_rejects_sequence():
    # "wxyz" là chuỗi liên tiếp nhưng KHÔNG nằm trong danh sách chuỗi yếu
    msg = sec.validate_password("Zq!wxyzAb9", "user")
    assert msg is not None and "liên tiếp" in msg


def test_password_rejects_contains_username():
    msg = sec.validate_password("Nguyenvana@2025X", "nguyenvana")
    assert msg is not None and "tên đăng nhập" in msg


def test_password_rejects_email_local_part():
    msg = sec.validate_password("Vanaemail@2025X", "u1", email="vanaemail@vienthongact.vn")
    assert msg is not None and "email" in msg


def test_password_rejects_display_name_part():
    msg = sec.validate_password("Nguyen@2025Xqz", "u1", display_name="Nguyen Van A")
    assert msg is not None  # chứa "nguyen"


def test_password_valid_strong():
    assert sec.validate_password("Tr! etLm#92Kx", "trietlm1") is None


def test_password_respects_min_length_floor_8():
    # min_length nhỏ hơn 8 vẫn bị nâng lên 8
    assert sec.validate_password("Aa1@aa", "u", min_length=4) is not None


def test_password_respects_ad_min_length():
    # AD yêu cầu 14 → mật khẩu 12 ký tự hợp lệ vẫn bị chặn
    msg = sec.validate_password("Qz!9Kx#7Lm2", "u", min_length=14)
    assert msg is not None and "14" in msg


# --- mask_email ----------------------------------------------------------- #
@pytest.mark.parametrize("email,expected_prefix", [
    ("nguyenvana@vienthongact.vn", "ng"),
    ("ab@x.vn", "a"),
])
def test_mask_email_hides_local(email, expected_prefix):
    masked = sec.mask_email(email)
    assert masked.startswith(expected_prefix)
    assert "@" in masked and "*" in masked
    assert email.split("@")[0] not in masked  # phần local bị che


def test_mask_email_no_at():
    assert sec.mask_email("khong-co-at") == "***"


# --- scrub ---------------------------------------------------------------- #
def test_scrub_removes_email():
    out = sec.scrub("Gửi tới nguyenvana@vienthongact.vn thất bại")
    assert "nguyenvana@vienthongact.vn" not in out
    assert "<email đã ẩn>" in out


def test_scrub_none_passthrough():
    assert sec.scrub("") == ""
    assert sec.scrub(None) is None


# --- bind error mapping --------------------------------------------------- #
@pytest.mark.parametrize("sub,needle", [
    ("533", "vô hiệu hóa"),
    ("775", "bị khóa"),
    ("532", "hết hạn"),
    ("52e", "không đúng"),
])
def test_bind_error_message(sub, needle):
    msg = sec.bind_error_message(f"8009030C: LdapErr ... data {sub}, v2580")
    assert needle in msg


def test_bind_subcode_extraction():
    assert sec.bind_subcode("...data 52e,...") == "52e"
    assert sec.bind_subcode("no code here") == ""


# --- map_change_error ----------------------------------------------------- #
def test_map_change_error_policy():
    out = sec.map_change_error({"description": "constraintViolation", "message": ""})
    assert out == sec.POLICY_DENY_MSG


def test_map_change_error_0000052D():
    out = sec.map_change_error({"description": "other", "message": "0000052D: ..."})
    assert out == sec.POLICY_DENY_MSG


# --- is_disabled ---------------------------------------------------------- #
def test_is_disabled_flag():
    assert sec.is_disabled({"uac": 0x0002}) is True
    assert sec.is_disabled({"uac": 512}) is False
    assert sec.is_disabled(None) is False


# --- encode_pw ------------------------------------------------------------ #
def test_encode_pw_utf16_quoted():
    assert sec.encode_pw("Ab1@") == '"Ab1@"'.encode("utf-16-le")


# --- min_age_remaining_days (không set policy → 0) ------------------------- #
def test_min_age_zero_when_no_policy():
    assert sec.min_age_remaining_days(133000000000000000) == 0
