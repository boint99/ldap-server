import logging
import os
import smtplib
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

from dotenv import load_dotenv

load_dotenv()

logger = logging.getLogger(__name__)

SMTP_HOST = os.getenv("SMTP_HOST", "")
SMTP_PORT = int(os.getenv("SMTP_PORT", 587))
SMTP_USER = os.getenv("SMTP_USER", "")
SMTP_PASSWORD = os.getenv("SMTP_PASSWORD", "")
SMTP_FROM = os.getenv("SMTP_FROM", "noreply@student.local")
# SMTP_USE_SSL=true  → SMTP_SSL port 465 | false → STARTTLS port 587
SMTP_USE_SSL = os.getenv("SMTP_USE_SSL", "false").lower() == "true"


def send_otp(to_email: str, username: str, otp: str) -> tuple[bool, str]:
    if not SMTP_HOST:
        logger.warning(
            "[DEV MODE] OTP cho '%s' → %s (gửi đến: %s)", username, otp, to_email)
        return True, ""

    subject = f"Mã xác thực reset mật khẩu: {otp}"
    body_html = f"""
    <div style="font-family:Arial,sans-serif;max-width:480px;margin:0 auto;padding:24px;border:1px solid #e5e7eb;border-radius:10px">
      <h2 style="color:#1a56db;margin-top:0">Reset Mật Khẩu</h2>
      <p>Xin chào <b>{username}</b>,</p>
      <p>Bạn đã yêu cầu reset mật khẩu Active Directory. Mã xác thực của bạn:</p>
      <div style="text-align:center;margin:24px 0">
        <span style="font-size:36px;font-weight:700;letter-spacing:12px;color:#111928;background:#f3f4f6;padding:16px 24px;border-radius:8px">{otp}</span>
      </div>
      <p style="color:#ef4444"><b>Mã có hiệu lực trong 5 phút.</b> Không chia sẻ mã này với bất kỳ ai.</p>
      <p style="color:#6b7280;font-size:13px">Nếu bạn không yêu cầu reset mật khẩu, hãy liên hệ Helpdesk ngay.</p>
      <hr style="border:none;border-top:1px solid #e5e7eb;margin:16px 0">
      <p style="color:#9ca3af;font-size:12px">Hệ thống quản lý nội bộ</p>
    </div>
    """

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

        logger.info("OTP email sent | user=%s | to=%s", username, to_email)
        return True, ""

    except smtplib.SMTPAuthenticationError:
        return False, "Lỗi xác thực SMTP — kiểm tra SMTP_USER/SMTP_PASSWORD trong .env"
    except smtplib.SMTPException as e:
        return False, f"Lỗi gửi email: {e}"
    except Exception as e:
        return False, "Không thể kết nối đến máy chủ email"
