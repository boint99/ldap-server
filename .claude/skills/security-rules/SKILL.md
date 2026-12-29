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
  quyền phù hợp.
- **Tái kiểm tra tài khoản với AD cho phiên đang mở** (thu hồi khi bị disable / rớt
  nhóm admin mà phiên vẫn còn): `require_admin` gọi `_account_still_valid_live()` —
  query AD **TRỰC TIẾP, không qua cache** (cache có thể cũ) để xác nhận còn tồn tại +
  chưa bị `ACCOUNTDISABLE` + còn `_is_authorized_admin`. Có **throttle**
  (`ADMIN_REAUTH_INTERVAL_SECONDS`, mặc định 60s, mốc `session["last_auth_check"]`)
  để không query AD mỗi request. Lỗi AD → **fail-open có log** (`logger.warning`),
  không tự khóa admin khi DC chập chờn. Không được dựa vào cache cho quyết định thu hồi.
- **Không gửi email reset / OTP** nếu chưa xác thực được danh tính người yêu cầu
  theo luồng đã định (OTP qua email AD, hoặc link có token hết hạn).
- **Chặn sớm tài khoản bị vô hiệu hóa (ACCOUNTDISABLE)** ở MỌI luồng quên/đổi MK:
  `send-otp`, `request-reset-link`, `reset-password`, `reset-with-token`
  (`_reset_for_username`) và `admin/send-reset-link` đều gọi `_is_disabled(user)` —
  nếu bị vô hiệu hóa thì **không gửi OTP/link, không reset**, trả `_DISABLED_MSG` +
  ghi log. Reset cho tài khoản disabled là vô nghĩa (vẫn không đăng nhập được). Bật
  lại tài khoản chỉ làm thủ công trên DC (`Enable-ADAccount`) — app không tự bật.
- **Đăng nhập admin phải báo đúng lý do có thể hành động** (vô hiệu hóa / bị khóa /
  MK hết hạn) qua sub-code bind của AD (`_bind_subcode`: 533/775/532/773), NHƯNG
  **sai mật khẩu / không tồn tại giữ thông báo CHUNG CHUNG** để không lộ tài khoản
  nào có thật (chống dò user). `authenticate_admin` trả `(user, lý_do)` để caller phân loại.

## 4. Ghi nhật ký để rà soát — nhưng sạch

- Ghi **mọi sự kiện quan trọng** qua `db.log_event(event, actor, target, ip, status,
  detail)`: đăng nhập (cả thất bại), chặn truy cập, reset/đổi MK, gửi link, đổi cấu
  hình, làm mới cache... (bảng `audit_logs`, xem trang **Nhật ký hệ thống**).
- `detail` **không chứa giá trị bí mật**. Ghi *ai / làm gì / khi nào / kết quả*,
  không ghi *bí mật là gì*.

### Quy ước trang xem log (FE: `AdminLogs.jsx` = Lịch sử, `AdminAudit.jsx` = Nhật ký hệ thống)

- **Mặc định hiển thị NGÀY HÔM NAY**: khi admin mở trang, bộ lọc ngày đặt sẵn
  `[hôm nay, hôm nay]` (dùng `dayjs().startOf("day")`) → vào là thấy ngay log trong
  ngày, không đổ hết lịch sử. Nút **"Về hôm nay"** đưa bộ lọc về mặc định này.
- **Kích thước trang mặc định = 20** (`perPage = 20`). `pageSizeOptions` cho tăng lên.
- **Lọc theo khoảng ngày**: dùng AntD `RangePicker` (`DatePicker.RangePicker`), gửi
  2 tham số `from`/`to` (định dạng `YYYY-MM-DD`) lên API. Backend lọc bằng
  `date(created_at) >= date(?)` và `<= date(?)`. Vẫn giữ tham số `date` (1 ngày) cho
  tương thích cũ — chỉ áp dụng khi **không** có `from`/`to`.
  - Endpoint: `GET /api/admin/logs` và `GET /api/admin/audit-logs` đều nhận
    `from`, `to`, `page`, `per_page` (+ bộ lọc riêng: `username` / `event`,`actor`,`status`,`q`).
- **Không để bảng tràn ra ngoài gây scroll toàn trang** — dùng **layout flexbox** +
  đo chiều cao thật, KHÔNG dùng hằng số cứng (`calc(100vh - 330px)`) và KHÔNG đo
  `window.innerHeight` (dễ sai do vị trí cuộn):
  - `AdminLayout`: Layout ngoài `height: 100vh; overflow: hidden` (window không bao
    giờ cuộn); `Content` là flex column, `overflow: auto`, `minHeight: 0`.
  - Trang có bảng: `Card` `height: 100%` + flex column; **body** `padding: 0; flex: 1;
    minHeight: 0; overflow: hidden; display: flex; flexDirection: column` (bỏ padding
    mặc định của Card cho bảng to tối đa); **hàng lọc** `Space` `margin: 12px 12px 16px`
    và **ô chứa `<Table>`** là `div` `flex: 1; minHeight: 0; padding: 0 12px 12px`
    (căn lề thay cho padding body).
  - `scroll={{ x, y }}` với **`y`** = hook `utils/useTableScrollY.js` đo **`clientHeight`
    của ô chứa bảng** (chiều cao do flex cấp) − `reserve` (mặc định **96**: header cột +
    phân trang + thanh cuộn ngang + `padding-bottom: 12px` của ô chứa), tự tính lại qua
    `ResizeObserver` + resize.
  - Kết quả: **thanh cuộn chỉ nằm TRONG bảng**, header cột cố định, không có scroll
    toàn trang. Áp cho **mọi trang có bảng danh sách dài**: `AdminLogs` (Lịch sử),
    `AdminAudit` (Nhật ký hệ thống) và `AdminUsers` (Người dùng). Trang không có bảng
    (Dashboard thẻ thống kê, Settings form) để nguyên — tự cuộn trong `<Content>` khi cần.
- **Lưu bộ lọc để quay lại không mất**: state lọc (khoảng ngày, event/actor/status/
  từ khóa/username, perPage) lưu vào **localStorage** qua `utils/filterStore.js`
  (`admin.logs.filters`, `admin.audit.filters`), khôi phục khi mở lại; lần đầu chưa có
  → mặc định HÔM NAY. **Chỉ lưu state giao diện của bộ lọc — KHÔNG lưu kết quả log,
  token, OTP hay bất kỳ dữ liệu nhạy cảm nào** vào localStorage.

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
