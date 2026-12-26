---
name: security-rules
description: >
  Nguyên tắc bảo mật BẮT BUỘC cho mọi thay đổi trong dự án PROJECT ACT / LDAP
  (Flask + Active Directory). Áp dụng mỗi khi: sửa backend Python/LDAP3, thêm/sửa
  endpoint, xử lý input người dùng, thao tác user trên AD (tra cứu, reset, đổi MK),
  gửi email, ghi log, hoặc bất kỳ việc gì đụng tới dữ liệu/quyền. Kích hoạt kể cả
  khi người dùng không nói "bảo mật" — mục đích là chặn rò rỉ dữ liệu nhạy cảm,
  thao tác thiếu quyền, và input độc hại. Liên quan chặt tới skill [[session-token]]
  (token/phiên) — đọc kèm khi đụng tới xác thực.
---

# Nguyên tắc bảo mật — PROJECT ACT / LDAP

Đây là các ràng buộc KHÔNG thương lượng cho dự án. Vi phạm là lỗi nghiêm trọng,
dù "tiện" tới đâu.

## 1. Không tin input — validate & sanitize

- Mọi dữ liệu từ người dùng/mạng đều **không đáng tin**: kiểm tra kiểu, độ dài,
  định dạng trước khi dùng.
- Với LDAP, **lọc ký tự nguy hiểm** khỏi username trước khi đưa vào filter để tránh
  LDAP injection (dự án đã dùng `re.sub(r"[\\*()\x00/]", "", username)`). Giữ nguyên
  thói quen này ở mọi chỗ tạo filter.
- Validate **cả client lẫn server** — backend luôn kiểm tra lại, không tin client.

## 2. Không lưu / không lộ dữ liệu nhạy cảm

- **Không bao giờ lưu mật khẩu** ở DB/log/response. App này *không* giữ mật khẩu —
  mật khẩu nằm ở Active Directory; chỉ *bind* để xác thực, xong là thôi.
- **Không lưu token/OTP thô** — token persist lưu `sha256` (xem [[session-token]]).
- **Không log** mật khẩu, OTP, token, hay email đầy đủ. Dùng `_scrub()` (app.py) để
  che email trong thông báo lỗi. Email dạng che chỉ trả về response tức thời, không lưu.
- Secrets (`LDAP_ADMIN_PASSWORD`, `SMTP_PASSWORD`, `SECRET_KEY`) chỉ ở `.env` —
  **KHÔNG commit**, không in ra log, không đưa vào response.

## 3. Luôn kiểm tra quyền trước khi hành động

- Mọi endpoint quản trị phải sau `@require_admin`; mọi endpoint nội bộ sau
  `@require_internal_ip`. Không tạo đường vòng bỏ qua decorator.
- **Không thêm/xóa/sửa/reset** bất kỳ user AD nào nếu request chưa qua kiểm tra
  quyền phù hợp. Mỗi request bảo vệ còn phải tái kiểm tra tài khoản (còn bị khóa?).
- **Không gửi email reset / OTP** nếu chưa xác thực được danh tính người yêu cầu
  theo luồng đã định (OTP qua email AD, hoặc link có token hết hạn).

## 4. Ghi nhật ký để rà soát — nhưng sạch

- Ghi **mọi sự kiện quan trọng** qua `db.log_event(event, actor, target, ip, status,
  detail)`: đăng nhập (cả thất bại), chặn truy cập, reset/đổi MK, gửi link, đổi cấu
  hình, làm mới cache... (bảng `audit_logs`, xem trang **Nhật ký hệ thống**).
- `detail` **không chứa giá trị bí mật**. Ghi *ai / làm gì / khi nào / kết quả*,
  không ghi *bí mật là gì*.

## 5. Tuân thủ chuẩn nền tảng

- **LDAPS (636), không plain LDAP.** Đổi mật khẩu phải encode UTF-16-LE trong
  `unicodePwd`.
- Flask: cookie `HttpOnly` + `SameSite`, bật `Secure` khi HTTPS; `SECRET_KEY` mạnh
  & cố định; phiên quản lý qua `admin_sessions` (xem [[session-token]]).
- Production: `FLASK_DEBUG=false`, không để lộ stack trace ra người dùng.

## 6. Không lộ định danh nội bộ ra FE — dùng bí danh UUID v7

Mọi thứ server **trả về FE làm định danh record** phải là **UUID v7**, không bao
giờ là khóa số tuần tự (`id` AUTOINCREMENT) hay `username`/`Id` thật dùng để query.

- **Vì sao:** `id` tuần tự để lộ số lượng/thứ tự và cho phép dò (IDOR). Bí danh
  uuid chặn việc client tự đoán/giả mạo mục tiêu. UUID **v7** có timestamp → sắp
  theo thời gian → chèn index B-tree tối ưu (vừa an toàn vừa nhanh).
- **Mẫu đã có (`db.py`):**
  - `uuid7()` — tự hiện thực RFC 9562 (Python 3.10 chưa có `uuid.uuid7()`).
  - **Bí danh user ổn định**: `user_handles(uuid PK, username UNIQUE)` —
    `handle_for_username()` trả 1 uuid/username (không phình bảng),
    `username_for_handle()` resolve ngược. FE chỉ cầm uuid; thao tác gửi uuid,
    server resolve → username → query AD.
  - **Record nhật ký**: `reset_logs`/`audit_logs` có cột `uuid` (sinh khi ghi),
    API trả `uuid` và **ẩn `id` số**.
- **Endpoint thao tác CHỈ nhận uuid** do server cấp, **không nhận username/id tùy
  ý** từ client (vd `admin_send_reset_link` nhận `uuid`, 400 nếu không hợp lệ).
- **Ranh giới:** luồng *public* buộc người dùng tự nhập `username` của chính mình
  (họ không có uuid), và token/OTP ở đó vốn là chuỗi bí mật ngẫu nhiên — không áp
  bí danh uuid cho *input danh tính* này. Quy tắc chỉ cho dữ liệu server **trả ra**.

## Checklist nhanh trước khi giao việc

- [ ] Input đã validate/sanitize (nhất là trước LDAP filter)?
- [ ] Không có mật khẩu/OTP/token/email đầy đủ trong log hay response lưu lại?
- [ ] Endpoint có đúng decorator quyền (`@require_admin` / `@require_internal_ip`)?
- [ ] Thao tác thay đổi dữ liệu có kiểm tra quyền + ghi `db.log_event`?
- [ ] Secrets vẫn chỉ nằm trong `.env`, không commit?
- [ ] Định danh trả về FE là **uuid v7** (không phải `id` số / username thật dùng để query)? Thao tác chỉ nhận uuid do server cấp?
