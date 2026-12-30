# -*- coding: utf-8 -*-
"""Gửi email qua SMTP. CHỈ lo kết nối/login/sendmail — nội dung ở templates/emails.py.

Nguyên tắc bảo mật: KHÔNG log/lưu nội dung email (OTP/link/email người nhận).
"""
import logging
import os
import smtplib
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

from dotenv import load_dotenv

from src.templates import emails as tpl

load_dotenv()

logger = logging.getLogger(__name__)

SMTP_HOST = os.getenv("SMTP_HOST", "")
SMTP_PORT = int(os.getenv("SMTP_PORT", 587))
SMTP_USER = os.getenv("SMTP_USER", "")
SMTP_PASSWORD = os.getenv("SMTP_PASSWORD", "")
SMTP_FROM = os.getenv("SMTP_FROM", "noreply@student.local")
# SMTP_USE_SSL=true  → SMTP_SSL port 465 | false → STARTTLS port 587
SMTP_USE_SSL = os.getenv("SMTP_USE_SSL", "false").lower() == "true"


def _send_html(to_email: str, subject: str, body_html: str) -> tuple[bool, str]:
    msg = MIMEMultipart("alternative")
    msg["Subject"] = subject
    msg["From"] = SMTP_FROM
    msg["To"] = to_email
    msg.attach(MIMEText(body_html, "html", "utf-8"))

    try:
        if SMTP_USE_SSL:
            with smtplib.SMTP_SSL(SMTP_HOST, SMTP_PORT, timeout=10) as server:
                if SMTP_USER:
                    server.login(SMTP_USER, SMTP_PASSWORD)
                server.sendmail(SMTP_FROM, [to_email], msg.as_string())
        else:
            with smtplib.SMTP(SMTP_HOST, SMTP_PORT, timeout=10) as server:
                server.ehlo()
                server.starttls()
                if SMTP_USER:
                    server.login(SMTP_USER, SMTP_PASSWORD)
                server.sendmail(SMTP_FROM, [to_email], msg.as_string())
        return True, ""
    except smtplib.SMTPAuthenticationError:
        return False, "Lỗi xác thực SMTP — kiểm tra SMTP_USER/SMTP_PASSWORD trong .env"
    except smtplib.SMTPException as e:
        return False, f"Lỗi gửi email: {e}"
    except Exception:
        return False, "Không thể kết nối đến máy chủ email"


def send_otp(to_email: str, username: str, otp: str) -> tuple[bool, str]:
    if not SMTP_HOST:
        # Không in OTP/email ra log — tránh lưu dữ liệu nhạy cảm
        logger.warning(
            "[DEV MODE] Bỏ qua gửi OTP cho user=%s (SMTP chưa cấu hình)", username)
        return True, ""

    subject, body = tpl.otp(username, otp)
    ok, err = _send_html(to_email, subject, body)
    if ok:
        # KHÔNG ghi email ra log
        logger.info("OTP email sent | user=%s", username)
    return ok, err


def send_reset_link(to_email: str, display_name: str, link: str,
                    by_admin: bool = False, ttl_minutes: int = 30) -> tuple[bool, str]:
    if not SMTP_HOST:
        # Không in link/token ra log — tránh lưu dữ liệu nhạy cảm
        logger.warning(
            "[DEV MODE] Bỏ qua gửi link đổi MK cho user=%s (SMTP chưa cấu hình)", display_name)
        return True, ""

    subject, body = tpl.reset_link(display_name, link, by_admin, ttl_minutes)
    ok, err = _send_html(to_email, subject, body)
    if ok:
        logger.info("Reset-link sent | user=%s | by_admin=%s",
                    display_name, by_admin)  # KHÔNG ghi email
    return ok, err


def send_expiry_reminder(to_email: str, display_name: str, expiry_date,
                         days_left: int, app_url: str) -> tuple[bool, str]:
    if not SMTP_HOST:
        logger.warning("[DEV MODE] Nhắc hết hạn '%s' còn %s ngày",
                       display_name, days_left)
        return True, ""

    subject, body = tpl.expiry_reminder(display_name, expiry_date, days_left, app_url)
    ok, err = _send_html(to_email, subject, body)
    if ok:
        logger.info("Expiry reminder sent | user=%s | days_left=%s",
                    display_name, days_left)  # KHÔNG ghi email
    return ok, err
