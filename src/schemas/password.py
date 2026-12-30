# -*- coding: utf-8 -*-
"""Pydantic schema cho các luồng công khai (self-service đổi/reset mật khẩu).

Các trường để mặc định "" (không bắt buộc ở tầng Pydantic) để router tự kiểm tra
và trả đúng thông báo tiếng Việt ("Thiếu ...") như hợp đồng API cũ.
"""
from pydantic import BaseModel, Field


class SendOtpIn(BaseModel):
    username: str = Field("", description="sAMAccountName (phần trước @ của email)")


class VerifyOtpIn(BaseModel):
    username: str = ""
    otp: str = Field("", description="Mã OTP 6 chữ số")


class ResetPasswordIn(BaseModel):
    username: str = ""
    otp: str = ""
    new_password: str = ""


class ChangePasswordIn(BaseModel):
    username: str = ""
    old_password: str = ""
    new_password: str = ""


class RequestResetLinkIn(BaseModel):
    username: str = ""


class ResetWithTokenIn(BaseModel):
    token: str = ""
    new_password: str = ""
