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


def _wrap(title: str, inner_html: str) -> str:
    return f"""
    <div style="font-family:Arial,sans-serif;max-width:480px;margin:0 auto;padding:24px;border:1px solid #e5e7eb;border-radius:10px">
      <h2 style="color:#1a56db;margin-top:0">{title}</h2>
      {inner_html}
      <hr style="border:none;border-top:1px solid #e5e7eb;margin:16px 0">
      <p style="color:#9ca3af;font-size:12px">Hệ thống quản lý nội bộ</p>
    </div>
    """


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
        logger.warning("[DEV MODE] Bỏ qua gửi OTP cho user=%s (SMTP chưa cấu hình)", username)
        return True, ""

    inner = f"""
      <p>Xin chào <b>{username}</b>,</p>
      <p>Bạn đã yêu cầu reset mật khẩu Active Directory. Mã xác thực của bạn:</p>
      <div style="text-align:center;margin:24px 0">
        <span style="font-size:36px;font-weight:700;letter-spacing:12px;color:#111928;background:#f3f4f6;padding:16px 24px;border-radius:8px">{otp}</span>
      </div>
      <p style="color:#ef4444"><b>Mã có hiệu lực trong 5 phút.</b> Không chia sẻ mã này với bất kỳ ai.</p>
      <p style="color:#6b7280;font-size:13px">Nếu bạn không yêu cầu reset mật khẩu, hãy liên hệ Helpdesk ngay.</p>
    """
    ok, err = _send_html(to_email, f"Mã xác thực reset mật khẩu: {otp}", _wrap("Reset Mật Khẩu", inner))
    if ok:
        logger.info("OTP email sent | user=%s", username)   # KHÔNG ghi email ra log
    return ok, err


def send_reset_link(to_email: str, display_name: str, link: str,
                    by_admin: bool = False, ttl_minutes: int = 30) -> tuple[bool, str]:
    if not SMTP_HOST:
        # Không in link/token ra log — tránh lưu dữ liệu nhạy cảm
        logger.warning("[DEV MODE] Bỏ qua gửi link đổi MK cho user=%s (SMTP chưa cấu hình)", display_name)
        return True, ""

    intro = ("Bộ phận IT đã gửi cho bạn link đổi mật khẩu theo yêu cầu."
             if by_admin else
             "Bạn (hoặc ai đó) vừa yêu cầu đổi mật khẩu cho tài khoản này.")
    inner = f"""
      <p>Xin chào <b>{display_name}</b>,</p>
      <p>{intro} Link có hiệu lực trong <b>{ttl_minutes} phút</b>:</p>
      <div style="text-align:center;margin:24px 0">
        <a href="{link}" style="display:inline-block;background:#1a56db;color:#fff;text-decoration:none;font-weight:600;padding:12px 28px;border-radius:8px">Đổi mật khẩu</a>
      </div>
      <p style="color:#6b7280;font-size:13px;word-break:break-all">Nếu nút không hoạt động, dán link này vào trình duyệt:<br>{link}</p>
      <p style="color:#6b7280;font-size:13px">Nếu bạn không yêu cầu, hãy bỏ qua email này.</p>
    """
    subject = "IT Helpdesk — Yêu cầu đổi mật khẩu" if by_admin else "Yêu cầu đổi mật khẩu"
    ok, err = _send_html(to_email, subject, _wrap("Đổi Mật Khẩu", inner))
    if ok:
        logger.info("Reset-link sent | user=%s | by_admin=%s", display_name, by_admin)  # KHÔNG ghi email
    return ok, err


def send_expiry_reminder(to_email: str, display_name: str, expiry_date,
                         days_left: int, app_url: str) -> tuple[bool, str]:
    if not SMTP_HOST:
        logger.warning("[DEV MODE] Nhắc hết hạn '%s' còn %s ngày", display_name, days_left)
        return True, ""

    urgent = days_left <= 1
    color = "#ef4444" if urgent else "#d97706"
    inner = f"""
      <p>Xin chào <b>{display_name}</b>,</p>
      <p>Mật khẩu của bạn sẽ hết hạn vào <b style="color:{color}">{expiry_date}</b>
         (còn <b style="color:{color}">{days_left}</b> ngày).</p>
      <p>Vui lòng đổi mật khẩu trước khi hết hạn để tránh gián đoạn đăng nhập:</p>
      <div style="text-align:center;margin:24px 0">
        <a href="{app_url}" style="display:inline-block;background:#1a56db;color:#fff;text-decoration:none;font-weight:600;padding:12px 28px;border-radius:8px">Đổi mật khẩu ngay</a>
      </div>
      <p style="color:#6b7280;font-size:13px">Liên hệ Helpdesk nếu cần hỗ trợ.</p>
    """
    prefix = "[Khẩn] " if urgent else ""
    subject = f"{prefix}Mật khẩu sắp hết hạn — còn {days_left} ngày"
    ok, err = _send_html(to_email, subject, _wrap("Mật Khẩu Sắp Hết Hạn", inner))
    if ok:
        logger.info("Expiry reminder sent | user=%s | days_left=%s", display_name, days_left)  # KHÔNG ghi email
    return ok, err
