# -*- coding: utf-8 -*-
"""Template HTML + tiêu đề (subject) cho email gửi đi — TÁCH khỏi logic SMTP.

`services/mailer.py` chỉ lo kết nối & gửi SMTP; module này lo NỘI DUNG hiển thị.
Mỗi hàm trả về `(subject, html_body)` để `mailer` dựng và gửi.

Nguyên tắc bảo mật (xem skill security-rules):
- KHÔNG log, KHÔNG lưu nội dung email. OTP/link chỉ xuất hiện trong email gửi tới
  chính người nhận — không ghi ra bất kỳ đâu khác.
- Gợi ý người dùng: *username = phần trước @ của email cá nhân* (không gồm @domain),
  nhắc trong các email để người dùng khỏi nhầm khi đăng nhập/đổi mật khẩu.
"""

PRIMARY = "#1a56db"
BRAND = "Hệ thống quản lý nội bộ"

# Gợi ý định danh — username chính là phần local của email cá nhân (bỏ phần @...)
USERNAME_HINT = (
    '<p style="color:#6b7280;font-size:12px">Lưu ý: <b>tên đăng nhập</b> của bạn là '
    'phần trước dấu <b>@</b> trong email cá nhân (không bao gồm phần <b>@...</b>).</p>'
)


def wrap(title: str, inner_html: str) -> str:
    """Khung ngoài chung cho mọi email."""
    return f"""
    <div style="font-family:Arial,sans-serif;max-width:480px;margin:0 auto;padding:24px;border:1px solid #e5e7eb;border-radius:10px">
      <h2 style="color:{PRIMARY};margin-top:0">{title}</h2>
      {inner_html}
      <hr style="border:none;border-top:1px solid #e5e7eb;margin:16px 0">
      <p style="color:#9ca3af;font-size:12px">{BRAND}</p>
    </div>
    """


def otp(username: str, otp_code: str) -> tuple[str, str]:
    """Email chứa mã OTP reset mật khẩu. Trả về (subject, html)."""
    inner = f"""
      <p>Xin chào <b>{username}</b>,</p>
      <p>Bạn đã yêu cầu reset mật khẩu Active Directory. Mã xác thực của bạn:</p>
      <div style="text-align:center;margin:24px 0">
        <span style="font-size:36px;font-weight:700;letter-spacing:12px;color:#111928;background:#f3f4f6;padding:16px 24px;border-radius:8px">{otp_code}</span>
      </div>
      <p style="color:#ef4444"><b>Mã có hiệu lực trong 5 phút.</b> Không chia sẻ mã này với bất kỳ ai.</p>
      <p style="color:#6b7280;font-size:13px">Nếu bạn không yêu cầu reset mật khẩu, hãy liên hệ Helpdesk ngay.</p>
      {USERNAME_HINT}
    """
    return f"Mã xác thực reset mật khẩu: {otp_code}", wrap("Reset Mật Khẩu", inner)


def reset_link(display_name: str, link: str, by_admin: bool = False,
               ttl_minutes: int = 30) -> tuple[str, str]:
    """Email chứa link đổi mật khẩu. Trả về (subject, html)."""
    intro = ("Bộ phận IT đã gửi cho bạn link đổi mật khẩu theo yêu cầu."
             if by_admin else
             "Bạn (hoặc ai đó) vừa yêu cầu đổi mật khẩu cho tài khoản này.")
    inner = f"""
      <p>Xin chào <b>{display_name}</b>,</p>
      <p>{intro} Link có hiệu lực trong <b>{ttl_minutes} phút</b>:</p>
      <div style="text-align:center;margin:24px 0">
        <a href="{link}" style="display:inline-block;background:{PRIMARY};color:#fff;text-decoration:none;font-weight:600;padding:12px 28px;border-radius:8px">Đổi mật khẩu</a>
      </div>
      <p style="color:#6b7280;font-size:13px;word-break:break-all">Nếu nút không hoạt động, dán link này vào trình duyệt:<br>{link}</p>
      <p style="color:#6b7280;font-size:13px">Nếu bạn không yêu cầu, hãy bỏ qua email này.</p>
      {USERNAME_HINT}
    """
    return "Yêu cầu đổi mật khẩu", wrap("Đổi Mật Khẩu", inner)


def expiry_reminder(display_name: str, expiry_date, days_left: int,
                    app_url: str) -> tuple[str, str]:
    """Email nhắc mật khẩu sắp hết hạn. Trả về (subject, html)."""
    urgent = days_left <= 1
    color = "#ef4444" if urgent else "#d97706"
    inner = f"""
      <p>Xin chào <b>{display_name}</b>,</p>
      <p>Mật khẩu của bạn sẽ hết hạn vào <b style="color:{color}">{expiry_date}</b>
         (còn <b style="color:{color}">{days_left}</b> ngày).</p>
      <p>Vui lòng đổi mật khẩu trước khi hết hạn để tránh gián đoạn đăng nhập:</p>
      <div style="text-align:center;margin:24px 0">
        <a href="{app_url}" style="display:inline-block;background:{PRIMARY};color:#fff;text-decoration:none;font-weight:600;padding:12px 28px;border-radius:8px">Đổi mật khẩu ngay</a>
      </div>
      <p style="color:#6b7280;font-size:13px">Liên hệ Helpdesk nếu cần hỗ trợ.</p>
      {USERNAME_HINT}
    """
    prefix = "[Khẩn] " if urgent else ""
    subject = f"{prefix}Mật khẩu sắp hết hạn — còn {days_left} ngày"
    return subject, wrap("Mật Khẩu Sắp Hết Hạn", inner)
