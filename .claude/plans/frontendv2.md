# Frontend v2 — React Migration Plan

> **Trạng thái (2026-12-25):** Toàn bộ backend + frontend React v2 đã dựng xong trong `view/` và build production xanh. Public page (3 bước + reset-link) port sát v1; admin panel (login, dashboard, users, logs, settings) bằng Ant Design. Còn lại: kiểm thử tích hợp thực tế + deploy IIS (SPA fallback cho BrowserRouter).

## Mục tiêu

Xây dựng lại giao diện bằng React (Vite), giữ nguyên UI/UX hiện tại (logo, background, white card, blue accent `#1a56db`), bổ sung các tính năng nâng cao mà single HTML file không làm được tốt.

---

## Rà soát backend hiện tại (đã kiểm tra với code)

Những điểm cần nhớ khi triển khai — đã đối chiếu với `app.py`, `config.py`, `mailer.py`, `otp_store.py`:

| Điểm              | Hiện trạng                                                                  | Việc cần làm cho v2                                                              |
| ----------------- | --------------------------------------------------------------------------- | -------------------------------------------------------------------------------- |
| Giới hạn truy cập | `@require_internal_ip` (theo `ALLOWED_IPS` trong `.env`) đã có              | Áp dụng cho endpoint public mới; viết thêm `@require_admin` cho admin            |
| `_find_user`      | Đã trả `dn, display_name, mail, uac`                                        | Thêm `pwdLastSet` vào `attributes` để tính expiry; `uac` dùng cho check disabled |
| OTP store         | `generate/check/verify/seconds_remaining/cleanup_expired`, `threading.Lock` | `token_store.py` copy đúng pattern này                                           |
| Mailer            | **Chỉ có `send_otp()`**                                                     | Thêm `send_reset_link()`, `send_expiry_reminder()` cùng file                     |
| CORS              | `CORS(app)` mở tất cả — **không chạy với cookie**                           | Đổi sang `supports_credentials=True` + origin cụ thể                             |
| Session           | Chưa có; chỉ có `SECRET_KEY`                                                | Thêm Flask session + cấu hình cookie (8h, HttpOnly, SameSite)                    |
| Khởi động         | `_check_ldap_on_startup()` rồi `app.run()`                                  | Thêm `init_db()` + `start_scheduler()` trước khi serve                           |
| Python            | 3.14 trên server                                                            | `datetime.utcfromtimestamp` đã deprecated → dùng `fromtimestamp(ts, tz=utc)`     |

---

## Stack

| Thành phần | Lựa chọn                                          | Lý do                                                                                |
| ---------- | ------------------------------------------------- | ------------------------------------------------------------------------------------ |
| Bundler    | **Vite 5**                                        | Nhanh, HMR tốt, build nhỏ                                                            |
| Framework  | **React 18 (latest)**                             | Component-based, ecosystem lớn                                                       |
| UI Library | **Ant Design 5**                                  | Dùng cho trang Admin (Table, Form, Badge, Notification) — trang public giữ CSS thuần |
| Routing    | **React Router v6 (latest)**                      | Phân biệt public / private routes                                                    |
| Form       | **react-hook-form**                               | Validation nhẹ, hiệu năng cao                                                        |
| State      | **Redux Toolkit (latest)**                        | Quản lý auth session, user state, admin data                                         |
| HTTP       | **fetch** (native)                                | Không cần thêm dependency                                                            |
| Styling    | **CSS Modules** (public) + **Ant Design** (admin) | Hai vùng UI khác nhau                                                                |

---

## Phân chia trang

### Public — `/` (người dùng cuối)

Giữ nguyên luồng 3 bước, UI như v1 (white card, logo, background):

- Bước 1: Nhập username → tra cứu AD
- Bước 2: Nhận + nhập OTP
- Bước 3: Đặt mật khẩu mới

### Private — `/admin/*` (helpdesk / IT admin)

Yêu cầu đăng nhập. Session lưu server-side (Flask session hoặc JWT):

| Route              | Trang                                   |
| ------------------ | --------------------------------------- |
| `/admin/login`     | Đăng nhập admin                         |
| `/admin/dashboard` | Thống kê tổng quan                      |
| `/admin/users`     | Danh sách user AD + trạng thái mật khẩu |
| `/admin/logs`      | Lịch sử reset password                  |
| `/admin/settings`  | Cài đặt thông báo email                 |

---

## Tính năng chi tiết

### 1. OTP Countdown Timer — cải tiến

- v1: text đơn giản
- v2: vòng tròn SVG đếm ngược 5 phút, đổi màu khi < 60s (vàng → đỏ)

### 2. Password Strength Meter — trực quan hơn

- v1: text thông báo
- v2: thanh progress 4 màu (đỏ → cam → vàng → xanh) + checklist rule tick real-time

### 3. Toast Notification (Ant Design Message)

- v1: inline error/success trong card
- v2: `antd message.success/error/warning` góc phải, tự đóng sau 4s

### 4. Session Authentication (admin)

**Cơ chế đăng nhập — bind bằng chính tài khoản AD của admin (KHÔNG dùng service account):**

1. Admin nhập username + password của mình → `POST /api/admin/login`
2. Backend **bind LDAP bằng credentials vừa nhập** (không phải `LDAP_ADMIN_DN`) → xác thực đúng mật khẩu
3. Sau khi bind thành công → kiểm tra user có thuộc **AD group quản trị** (cấu hình `ADMIN_GROUP` trong `.env`, ví dụ `CN=PwResetAdmins,...` hoặc `Domain Admins`) qua thuộc tính `memberOf`
4. Nếu đúng group → lưu `session["admin_user"] = username` (Flask session cookie ký bằng `SECRET_KEY`)
5. Nếu sai mật khẩu hoặc không thuộc group → trả 401

**Decorator `require_admin`** (mới, đặt trong `app.py`):

```python
from functools import wraps
from flask import session, jsonify

def require_admin(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        username = session.get("admin_user")
        if not username:
            return jsonify({"success": False, "message": "Chưa đăng nhập"}), 401
        # Kiểm tra lại UAC mỗi request — user bị disable trên AD → thu hồi ngay
        if _is_account_disabled(username):
            session.clear()
            return jsonify({"success": False, "message": "Tài khoản đã bị khóa"}), 403
        return f(*args, **kwargs)
    return decorated
```

- Redux lưu `{ isAuthenticated, user }` (không lưu password)
- **User bị disable trên AD → session bị thu hồi ngay** (`require_admin` check UAC bit `0x2 ACCOUNTDISABLE` mỗi request — dùng lại field `uac` từ `_find_user` đã có sẵn)
- Private Route component: redirect về `/admin/login` nếu `/api/admin/me` trả 401
- **Session config (`.env` + `app.py`):**
  ```python
  app.config.update(
      PERMANENT_SESSION_LIFETIME=timedelta(hours=8),   # timeout 8 giờ
      SESSION_COOKIE_HTTPONLY=True,
      SESSION_COOKIE_SAMESITE="Lax",
      # SESSION_COOKIE_SECURE=True khi chạy HTTPS
  )
  ```
- `.env` thêm: `ADMIN_GROUP=CN=PwResetAdmins,OU=Groups,DC=student,DC=local`

### 5. Admin Dashboard — tổng quan

Hiển thị bằng Ant Design Card + Statistic:

- Tổng số lần reset hôm nay / tuần này
- Số user sắp hết hạn mật khẩu (≤ 14 ngày)
- Số OTP đã gửi trong 24h
- Biểu đồ reset theo ngày (7 ngày gần nhất)

### 6. AD User Management — theo dõi mật khẩu

Ant Design Table với các cột:

| Cột                  | Nguồn dữ liệu                           |
| -------------------- | --------------------------------------- |
| Tên đăng nhập        | `sAMAccountName`                        |
| Họ tên               | `displayName`                           |
| Email                | `mail`                                  |
| Ngày đổi MK lần cuối | `pwdLastSet`                            |
| Ngày hết hạn         | `pwdLastSet + MaxPasswordAge`           |
| Trạng thái           | Còn X ngày / Đã hết hạn / Không hết hạn |
| Hành động            | Gửi nhắc / Reset ngay                   |

**Filter:** Tất cả / Sắp hết hạn (≤14 ngày) / Đã hết hạn / Không bao giờ hết hạn

### 7. Email Notification — nhắc hết hạn

Cấu hình trong `/admin/settings`:

- Bật/tắt tự động gửi email nhắc
- Số ngày trước khi hết hạn để gửi (mặc định: 14 ngày)
- Giờ gửi hàng ngày (mặc định: 08:00)
- Nút "Gửi ngay" để test
- Backend dùng `APScheduler` chạy nền trong Flask (chi tiết ở mục 11c)

**Nội dung email nhắc:**

```
Mật khẩu của bạn sẽ hết hạn vào [ngày].
Vui lòng đổi mật khẩu tại: http://server/
```

### 8. Reset History Log

- Hiển thị: username, IP, thời gian, kết quả (thành công/thất bại)
- Filter theo ngày, username
- Export CSV
- Backend cần ghi log vào file/DB (hiện chỉ log console)

### 9. Loading Skeleton

- v1: spinner đơn giản
- v2: Ant Design Skeleton khi load user list, dashboard

### 10. Responsive Mobile (public page)

- v2: input lớn hơn trên touch screen, OTP input kiểu numpad

### 11. Bổ sung (public page)

#### 11a. Nút "Yêu cầu đổi mật khẩu" — gửi link qua email

Trên public page (bước 1), thêm link nhỏ dưới form lookup:

```
[ Nhập tên đăng nhập ]
                           Yêu cầu gửi link đổi mật khẩu →
```

**Luồng:**

1. User nhập username → click "Gửi link đổi mật khẩu"
2. Backend tra cứu AD → lấy email của user
3. Tạo **signed token** (HMAC-SHA256, hết hạn 30 phút) → gửi email chứa link:
   ```
   http://server/?token=xxxxxxxxxxxxxxxx
   ```
4. User mở link → frontend đọc `?token=...` → gọi `/api/verify-reset-token` → nếu hợp lệ → chuyển thẳng đến **bước 3** (đặt mật khẩu mới), bỏ qua OTP
5. Backend xóa token sau khi dùng (single-use)

**Nội dung email:**

```
Chủ đề: Yêu cầu đổi mật khẩu - student.local

Xin chào [displayName],

Bạn (hoặc ai đó) vừa yêu cầu đổi mật khẩu cho tài khoản [username].
Link này có hiệu lực trong 30 phút:

  http://server/?token=[token]

Nếu bạn không yêu cầu, hãy bỏ qua email này.
```

**Backend — endpoints mới:**

```
POST /api/request-reset-link  { username }         → gửi email chứa link
GET  /api/verify-reset-token  ?token=xxxx          → kiểm tra token → trả về username
POST /api/reset-with-token    { token, new_password } → reset + xóa token
```

**Lưu trữ token** (`token_store.py` — cùng pattern `threading.Lock` như `otp_store.py`):

```python
# token = secrets.token_urlsafe(32)         → gửi raw token trong link
# key   = sha256(token).hexdigest()         → chỉ lưu hash, không lưu raw
# _store[key] = { username, created_at, ttl }
#
# create(username, ttl=1800) -> raw_token   (ttl: user=1800s, admin=3600s)
# verify(raw_token) -> username | None       (check hết hạn, KHÔNG xóa — cho bước verify UI)
# consume(raw_token) -> username | None       (check + xóa — cho reset-with-token)
# cooldown(username) -> int giây còn phải chờ (chống spam mail, 60s như OTP RESEND_COOLDOWN)
```

> Endpoint `/api/request-reset-link` gọi `cooldown()` trước khi tạo token mới → tránh user bấm liên tục làm ngập hộp thư.

**Frontend — xử lý token khi mở trang:**

```js
// App.jsx — đọc ?token khi load
const params = new URLSearchParams(window.location.search);
const token = params.get("token");
if (token) {
  // gọi /api/verify-reset-token → nếu OK → dispatch(setStep(3))
  // lưu token vào Redux resetSlice để gửi kèm reset-with-token
}
```

---

#### 11b. Admin gửi mail đổi mật khẩu theo yêu cầu

Trong trang `/admin/users`, cột **Hành động** bổ sung nút:

```
[ Gửi nhắc hết hạn ]  [ Gửi link đổi MK ]  [ Reset ngay ]
```

**"Gửi link đổi MK":**

- Admin nhấn → hiện confirm dialog: _"Gửi link đổi mật khẩu đến [email của user]?"_
- Gọi `POST /api/admin/send-reset-link { username }`
- Backend tạo token 1 giờ (admin-initiated nên dài hơn) → gửi email cho user
- Hiển thị toast: _"Đã gửi link đến [email masked]"_
- Log hành động: `admin=[admin_user] sent reset-link to [username] at [timestamp]`

**Backend endpoint:**

```
POST /api/admin/send-reset-link  { username }  → tạo token + gửi email + ghi log
```

**Nội dung email (admin-initiated):**

```
Chủ đề: IT Helpdesk — Yêu cầu đổi mật khẩu

Xin chào [displayName],

Bộ phận IT đã gửi cho bạn link đổi mật khẩu theo yêu cầu.
Link này có hiệu lực trong 60 phút:

  http://server/?token=[token]

Liên hệ helpdesk nếu bạn chưa yêu cầu: [contact]
```

---

#### 11c. Script tự động nhắc nhở 3 lần trong 14 ngày

Mở rộng tính năng **Email Notification** (mục 7) với lịch gửi cụ thể:

| Thời điểm | Nội dung                                   |
| --------- | ------------------------------------------ |
| T-14 ngày | Nhắc lần 1 — mật khẩu sắp hết hạn          |
| T-7 ngày  | Nhắc lần 2 — còn 1 tuần                    |
| T-1 ngày  | Cảnh báo lần 3 — ngày mai hết hạn (urgent) |

**Triển khai: APScheduler (chạy trong Flask)**

Cài thêm package:

```
apscheduler>=3.10
```

> **Phụ thuộc — các hàm phải viết trước** (dùng chung cho scheduler + endpoints admin):
>
> - `ldap_service.get_all_users_expiry()` → trả list user (username, email, expiry_date, status) — query toàn bộ user AD, tính expiry bằng `calc_expiry` + `get_max_password_age`
> - `mailer.send_expiry_reminder(email, display_name, expiry_date, days_left, app_url)` → **mới trong mailer.py** (mailer.py hiện chỉ có `send_otp`)
> - `mailer.send_reset_link(email, display_name, link, by_admin=False)` → **mới trong mailer.py** (cho 11a/11b)
>
> Cả 2 hàm mail mới đặt cạnh `send_otp`, theo đúng pattern: đọc `SMTP_USE_SSL`, fallback DEV MODE khi thiếu `SMTP_HOST`, template HTML dùng accent `#1a56db`.

Tạo `scheduler.py` (file riêng, import vào `app.py`):

```python
# scheduler.py
import datetime
import logging
from apscheduler.schedulers.background import BackgroundScheduler

import ldap_service, mailer
from db import get_setting

logger = logging.getLogger(__name__)

def notify_expiring_job():
    """Chạy lúc 08:00 hàng ngày — kiểm tra expiry và gửi email nhắc"""
    if get_setting("notify_enabled") != "true":
        return 0
    remind_days = [int(d) for d in get_setting("notify_days").split(",") if d.strip()]
    app_url = get_setting("app_url")
    users = ldap_service.get_all_users_expiry()
    today = datetime.date.today()
    sent = 0
    for u in users:
        if u["status"] != "active" or not u["email"]:
            continue
        days_left = (u["expiry_date"] - today).days
        if days_left in remind_days:
            ok, _ = mailer.send_expiry_reminder(
                u["email"], u["display_name"], u["expiry_date"], days_left, app_url)
            if ok:
                sent += 1
                # ghi notify_logs để tránh gửi trùng khi service restart trong ngày
    logger.info("notify_expiring_job: gửi %d email (ngày %s)", sent, today)
    return sent

def start_scheduler(app=None):
    # giờ gửi đọc từ settings (mặc định 8); không cần app_context vì job chỉ gọi LDAP + SMTP
    hour = int(get_setting("notify_hour") or 8)
    scheduler = BackgroundScheduler(timezone="Asia/Ho_Chi_Minh")
    scheduler.add_job(
        notify_expiring_job,
        trigger="cron",
        hour=hour, minute=0,
        id="notify_expiring",
        replace_existing=True,
    )
    scheduler.start()
    logger.info("APScheduler started — notify_expiring chạy lúc %02d:00 hàng ngày", hour)
    return scheduler
```

Khởi động trong `app.py`:

```python
# app.py — sau khi tạo Flask app
from scheduler import start_scheduler

if __name__ == "__main__":
    _check_ldap_on_startup()
    _scheduler = start_scheduler(app)   # chạy background thread
    app.run(...)
# Với waitress (production):
# _scheduler = start_scheduler(app)
# serve(app, ...)
```

Endpoint trigger thủ công (admin test):

```python
@app.post("/api/admin/notify-expiring-now")
@require_admin
def notify_expiring_now():
    from scheduler import notify_expiring_job
    sent = notify_expiring_job()
    return jsonify({"success": True, "sent": sent})
```

**Cấu hình trong `/admin/settings`:**

- Bật/tắt tự động gửi nhắc (toggle)
- Ngày nhắc: danh sách tùy chỉnh (mặc định: 14, 7, 1)
- Giờ gửi hàng ngày (mặc định: 08:00)
- URL trang đổi mật khẩu (điền vào email: `APP_URL`)

**Backend endpoint bổ sung:**

```
POST /api/admin/notify-expiring-now  → chạy job ngay (test), trả về số email đã gửi
```

**Lộ trình (bổ sung vào bảng Giai đoạn):**

| Giai đoạn | Việc cần làm                                               | Ưu tiên    |
| --------- | ---------------------------------------------------------- | ---------- |
| **11a**   | Token store + request-reset-link endpoint + UI public page | Trung bình |
| **11b**   | Admin "Gửi link đổi MK" button + endpoint                  | Trung bình |
| **11c**   | scheduler.py + APScheduler + notify_logs chống gửi trùng   | Thấp       |

---

## Cấu trúc thư mục

```
view/
├── public/
│   └── images/               ← copy từ v1 (logo.png, background.jpg)
├── src/
│   ├── components/
│   │   ├── public/
│   │   │   ├── StepLookup/   ← Bước 1 (+ link "Gửi link đổi MK" — 11a)
│   │   │   ├── StepOtp/      ← Bước 2 + OtpCountdown
│   │   │   ├── StepPassword/ ← Bước 3 + PasswordStrength
│   │   │   └── ToastMessage/ ← antd message wrapper
│   │   └── admin/
│   │       ├── Layout/       ← Sidebar + Header (Ant Design Layout)
│   │       ├── UserTable/    ← Bảng AD users + expiry + nút "Gửi link đổi MK" (11b)
│   │       ├── LogTable/     ← Lịch sử reset
│   │       ├── DashboardCards/
│   │       └── SettingsForm/ ← bao gồm cài đặt nhắc 3 lần (11c)
│   ├── pages/
│   │   ├── ResetPage.jsx     ← public: 3 bước + xử lý ?token= (11a)
│   │   ├── AdminLogin.jsx
│   │   ├── AdminDashboard.jsx
│   │   ├── AdminUsers.jsx
│   │   ├── AdminLogs.jsx
│   │   └── AdminSettings.jsx
│   ├── routes/
│   │   ├── PublicRoute.jsx
│   │   └── PrivateRoute.jsx  ← redirect nếu chưa auth
│   ├── store/
│   │   ├── index.js          ← Redux store
│   │   ├── authSlice.js      ← session, isAuthenticated
│   │   ├── resetSlice.js     ← step, username, otp state, resetToken (11a)
│   │   └── adminSlice.js     ← users, logs, settings
│   ├── hooks/
│   │   ├── useOtpTimer.js
│   │   └── usePasswordCheck.js
│   ├── utils/
│   │   ├── api.js            ← fetch wrapper + base URL logic
│   │   ├── validators.js     ← mirror backend validatePw
│   │   └── passwordExpiry.js ← tính ngày hết hạn từ pwdLastSet
│   ├── styles/
│   │   ├── variables.css     ← --accent: #1a56db, --border...
│   │   ├── global.css
│   │   └── reset-page.module.css
│   ├── App.jsx
│   └── main.jsx
├── index.html
├── vite.config.js
└── package.json

# Backend (ldap-server root)
├── app.py                    ← ✅ cache-first lookup; THÊM: require_admin, endpoints admin, session, CORS creds
├── mailer.py                 ← THÊM hàm: send_reset_link(), send_expiry_reminder() (hiện chỉ có send_otp)
├── config.py                 ← THÊM: ADMIN_GROUP, APP_URL
├── db.py                     ← ✅ ĐÃ CÓ — SQLite: init_db, log_reset, get/set_setting, cache ad_users
├── ldap_service.py           ← ✅ ĐÃ CÓ — refresh_cache() (sync toàn bộ user); THÊM sau: get_max_password_age, calc_expiry
├── token_store.py            ← MỚI — signed token in-memory (11a, 11b) + cooldown
├── scheduler.py              ← MỚI — APScheduler: notify_expiring_job 08:00 hàng ngày (11c)
└── data/
    └── app.db                ← SQLite database (đã vào .gitignore) — ✅ ĐÃ CÓ
```

---

## Backend — endpoints cần thêm cho Admin

> **Decorator:** endpoint `@require_admin` yêu cầu session admin. Endpoint public (`/api/...`) dùng `@require_internal_ip` **đã có sẵn** trong `app.py` (giới hạn theo `ALLOWED_IPS` trong `.env`) — áp dụng cho cả 3 endpoint reset-link mới.

```
# Admin (@require_admin)
POST /api/admin/login               { username, password } → bind LDAP + check group → session
POST /api/admin/logout              → session.clear()
GET  /api/admin/me                  → kiểm tra session còn hiệu lực
GET  /api/admin/dashboard           → stats (resets hôm nay, user sắp hết hạn...)
GET  /api/admin/users               → danh sách user AD + pwdLastSet + expiry
POST /api/admin/notify-expiring     → gửi email nhắc ngay cho user sắp hết hạn
POST /api/admin/send-reset-link     { username } → gửi link đổi MK cho user (admin-initiated)
POST /api/admin/notify-expiring-now → chạy job nhắc hết hạn ngay (test)
GET  /api/admin/logs                → lịch sử reset (đọc từ SQLite reset_logs, filter + phân trang)
GET  /api/admin/settings            → cấu hình thông báo
POST /api/admin/settings            → lưu cấu hình

# Public (@require_internal_ip — không cần đăng nhập, giới hạn theo ALLOWED_IPS)
POST /api/request-reset-link        { username } → gửi link đổi MK cho user tự yêu cầu (có cooldown)
GET  /api/verify-reset-token        ?token=xxxx → kiểm tra token
POST /api/reset-with-token          { token, new_password } → reset + xóa token

# Lưu ý: /api/admin/login KHÔNG gắn @require_admin (chưa có session) — nhưng nên gắn @require_internal_ip
```

**Tính ngày hết hạn mật khẩu** (`passwordExpiry.py` — backend):

```python
import datetime

# pwdLastSet là Windows FILETIME: số khoảng 100 nano-giây tính từ 1601-01-01 UTC.
# 116444736000000000 = số khoảng 100ns giữa 1601-01-01 và 1970-01-01 (Unix epoch).
EPOCH_DIFF = 116444736000000000

UAC_ACCOUNTDISABLE     = 0x0002
UAC_DONT_EXPIRE_PASSWD = 0x10000

def calc_expiry(pwd_last_set: int, max_age_days: int, uac: int = 0):
    """Trả về (status, expiry_date):
       status ∈ {'must_change','never','active'}; expiry_date=None nếu không áp dụng."""
    if uac & UAC_DONT_EXPIRE_PASSWD:
        return "never", None            # cờ 'Password never expires'
    if pwd_last_set == 0:
        return "must_change", None      # phải đổi ở lần đăng nhập đầu
    if not max_age_days:
        return "never", None            # domain policy không giới hạn tuổi MK
    ts = (pwd_last_set - EPOCH_DIFF) / 10_000_000
    changed = datetime.datetime.fromtimestamp(ts, datetime.timezone.utc)   # Py 3.12+ (utcfromtimestamp đã deprecated)
    return "active", (changed + datetime.timedelta(days=max_age_days)).date()
```

**Đọc MaxPasswordAge từ Domain Policy** (một lần, cache lại):

```python
def get_max_password_age(conn) -> int:
    """maxPwdAge là FILETIME ÂM (khoảng 100ns). Trả về số ngày, 0 = không giới hạn."""
    conn.search(LDAPConfig.BASE_DN, "(objectClass=domainDNS)", attributes=["maxPwdAge"])
    raw = int(conn.entries[0].maxPwdAge.value)   # ví dụ -36288000000000
    if raw == 0:
        return 0
    return abs(raw) // 10_000_000 // 86400        # → ngày
```

> `_find_user` hiện đã trả `uac` — dùng lại cho `calc_expiry`. Chỉ cần thêm `pwdLastSet` vào danh sách `attributes` khi query user.

---

## Database — SQLite

### Lý do chọn SQLite

| Tiêu chí         | SQLite                                     |
| ---------------- | ------------------------------------------ |
| Cài đặt          | Không cần — Python built-in `sqlite3`      |
| File database    | `data\app.db` — backup chỉ cần copy 1 file |
| Phù hợp Windows  | File NTFS, không cần service, không port   |
| Hiệu năng        | Đủ cho < 10.000 bản ghi / ngày             |
| Thay thế bằng gì | Không cần MySQL/PostgreSQL/Redis           |

### Phân chia lưu trữ

| Dữ liệu                                                 | Lưu ở đâu                                                      |
| ------------------------------------------------------- | -------------------------------------------------------------- |
| **Cache user AD** (username, dn, mail, uac, pwdLastSet) | **SQLite `ad_users`** — sync định kỳ, tránh query AD nhiều lần |
| OTP (5 phút)                                            | In-memory `otp_store`                                          |
| Reset token (30-60 phút)                                | In-memory `token_store`                                        |
| **Lịch sử reset**                                       | **SQLite `reset_logs`**                                        |
| **Cài đặt admin**                                       | **SQLite `settings`**                                          |
| Admin session                                           | Flask session cookie                                           |
| Đổi mật khẩu (ghi)                                      | **Luôn bind AD live** — không dùng cache cho đường ghi         |

### Cache user AD (`ad_users`) — đã triển khai

Mục tiêu: các luồng **đọc** (check-user, send-otp, danh sách admin, dashboard) đọc từ cache SQLite thay vì query LDAP mỗi lần.

- **`ldap_service.refresh_cache()`** — 1 query phân trang (paged_search 500/lần) kéo **toàn bộ** user AD → `db.bulk_sync_users()` (upsert + xóa user đã biến mất khỏi AD)
- **Warm cache lúc khởi động** — chạy trong thread nền (`daemon=True`), non-fatal: AD lỗi thì log warning, app vẫn chạy
- **Lazy fallback** — `_lookup_user()`: cache hit → trả ngay; miss → query AD 1 lần + nạp cache
- **Đường ghi (`reset-password`)** vẫn bind AD live để lấy DN mới nhất + modify, sau đó refresh lại cache entry
- **Sync định kỳ** — scheduler (mục 11c) gọi `refresh_cache()` hằng ngày trước job nhắc hết hạn
- **Bảo mật:** chỉ cache thông tin không nhạy cảm (KHÔNG cache mật khẩu). `uac` được cache để lọc tài khoản disabled ở trang admin; check disabled thời-gian-thực cho session admin vẫn nên query live khi cần.

### File `db.py`

```python
# db.py — dùng sqlite3 built-in, không cài thêm package
import sqlite3
import pathlib
import os

# Đường dẫn tuyệt đối → tránh lỗi khi NSSM chạy từ thư mục khác
_BASE = pathlib.Path(os.getenv("BASE_DIR", pathlib.Path(__file__).parent))
DB_PATH = _BASE / "data" / "app.db"

def get_db() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(DB_PATH, check_same_thread=False)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA journal_mode=WAL")   # an toàn khi nhiều thread đọc/ghi đồng thời
    con.execute("PRAGMA foreign_keys=ON")
    return con

def init_db() -> None:
    """Gọi 1 lần khi app khởi động — tạo bảng nếu chưa có"""
    with get_db() as con:
        con.executescript("""
        CREATE TABLE IF NOT EXISTS reset_logs (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            username    TEXT    NOT NULL,
            ip          TEXT,
            status      TEXT    NOT NULL,   -- 'success' | 'fail'
            reason      TEXT,               -- lý do thất bại (nếu có)
            created_at  TEXT    DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now', 'localtime'))
        );

        CREATE INDEX IF NOT EXISTS idx_reset_logs_username ON reset_logs(username);
        CREATE INDEX IF NOT EXISTS idx_reset_logs_created  ON reset_logs(created_at);

        CREATE TABLE IF NOT EXISTS settings (
            key     TEXT PRIMARY KEY,
            value   TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS notify_logs (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            username    TEXT    NOT NULL,
            email       TEXT,
            days_left   INTEGER,            -- còn bao nhiêu ngày khi gửi
            sent_at     TEXT    DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now', 'localtime'))
        );
        """)
```

### Tích hợp vào `app.py`

```python
# app.py — gọi init_db() khi khởi động
from db import init_db

def _check_ldap_on_startup():
    ...  # như cũ

if __name__ == "__main__":
    _check_ldap_on_startup()
    init_db()                   # tạo data\app.db nếu chưa có
    _scheduler = start_scheduler(app)
    app.run(...)
```

### Ghi log reset (thay thế console log)

```python
# Trong endpoint /api/reset-password
from db import get_db

def _log_reset(username: str, ip: str, status: str, reason: str = None):
    with get_db() as con:
        con.execute(
            "INSERT INTO reset_logs (username, ip, status, reason) VALUES (?,?,?,?)",
            (username, ip, status, reason)
        )

# Dùng:
_log_reset(username, request.remote_addr, "success")
_log_reset(username, request.remote_addr, "fail", reason="OTP sai")
```

### Đọc logs cho admin

```python
@app.get("/api/admin/logs")
@require_admin
def admin_logs():
    page     = int(request.args.get("page", 1))
    per_page = int(request.args.get("per_page", 50))
    username = request.args.get("username", "")
    date     = request.args.get("date", "")     # YYYY-MM-DD

    where, params = [], []
    if username:
        where.append("username LIKE ?"); params.append(f"%{username}%")
    if date:
        where.append("created_at LIKE ?"); params.append(f"{date}%")

    sql_where = ("WHERE " + " AND ".join(where)) if where else ""
    offset    = (page - 1) * per_page

    with get_db() as con:
        total = con.execute(f"SELECT COUNT(*) FROM reset_logs {sql_where}", params).fetchone()[0]
        rows  = con.execute(
            f"SELECT * FROM reset_logs {sql_where} ORDER BY created_at DESC LIMIT ? OFFSET ?",
            params + [per_page, offset]
        ).fetchall()

    return jsonify({
        "total": total, "page": page, "per_page": per_page,
        "logs": [dict(r) for r in rows]
    })
```

### Lưu/đọc settings

```python
# Mặc định settings khi chưa có trong DB
SETTING_DEFAULTS = {
    "notify_enabled": "true",
    "notify_days":    "14,7,1",    # danh sách ngày nhắc, cách nhau dấu phẩy
    "notify_hour":    "8",
    "app_url":        "http://localhost",
}

def get_setting(key: str) -> str:
    with get_db() as con:
        row = con.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
    return row["value"] if row else SETTING_DEFAULTS.get(key, "")

def set_setting(key: str, value: str) -> None:
    with get_db() as con:
        con.execute("INSERT OR REPLACE INTO settings (key, value) VALUES (?,?)", (key, value))
```

### Lưu ý Windows Server 2016

- **Đường dẫn file:** dùng `pathlib.Path` + biến môi trường `BASE_DIR` → tránh lỗi relative path khi NSSM chạy service
- **Thêm `.gitignore`:**
  ```
  data/
  *.db
  ```
- **Backup:** copy `data\app.db` định kỳ — 1 file duy nhất chứa toàn bộ dữ liệu
- **WAL mode:** `PRAGMA journal_mode=WAL` cho phép Flask (multi-thread waitress) đọc/ghi đồng thời an toàn
- **Không cần cài thêm gì:** `sqlite3` đã có sẵn trong Python 3.x, không cần `pip install`

### Cập nhật `requirements.txt`

```
flask
flask-cors
ldap3
python-dotenv
waitress
apscheduler>=3.10
# sqlite3 — built-in, không cần thêm
```

---

## State — Redux Toolkit

```js
// authSlice.js
{ isAuthenticated: false, user: null, loading: false }

// resetSlice.js (public page)
{ step: 1, username: "", displayName: "", maskedEmail: "", otp: "" }

// adminSlice.js
{ users: [], logs: [], settings: {}, stats: {} }
```

---

## API base URL (giữ nguyên)

```js
// src/utils/api.js
const BASE =
  window.location.port === "5000"
    ? window.location.origin
    : `${window.location.protocol}//${window.location.hostname}:5000`;

export const api = {
  get: (path) => fetch(`${BASE}${path}`, { credentials: "include" }),
  post: (path, body) =>
    fetch(`${BASE}${path}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
      credentials: "include", // gửi session cookie
    }),
};
```

### CORS — bắt buộc sửa khi dùng session cookie

Code hiện tại `CORS(app)` mở tất cả origin — **không gửi được cookie** qua cross-origin (không thể dùng `*` cùng `credentials`). Khi làm admin session phải sửa:

```python
# app.py
CORS(app, supports_credentials=True, origins=[
    "http://localhost:5173",   # Vite dev
    "http://localhost",        # IIS production (port 80)
    # thêm IP/hostname server thật
])
```

- **Dev:** Vite (`:5173`) → API (`:5000`) là cross-origin → bắt buộc có `supports_credentials` + origin cụ thể. Nên cấu hình Vite proxy `/api → :5000` để tránh CORS hẳn.
- **Production:** IIS ARR proxy port 80 → 5000 nên frontend và API **cùng origin** → cookie hoạt động tự nhiên, CORS gần như không cần.

---

## Lộ trình triển khai

| Giai đoạn | Việc cần làm                                                                                                           | Ưu tiên      |
| --------- | ---------------------------------------------------------------------------------------------------------------------- | ------------ |
| **0**     | ✅ db.py + SQLite (reset_logs/settings) + cache ad_users + ldap_service.refresh_cache + tích hợp app.py                | Xong         |
| **1**     | Setup Vite + React + Ant Design + Redux Toolkit                                                                        | Bắt buộc     |
| **2**     | Public page: port 3 bước từ v1 (giữ nguyên CSS)                                                                        | Bắt buộc     |
| **3**     | OtpCountdown SVG + PasswordStrength bar                                                                                | Cao          |
| **4**     | ✅ Backend admin: login (bind+group)/logout/me + require_admin + session + CORS creds                                  | Xong         |
| **5**     | Admin login page + PrivateRoute (React)                                                                                | Cao          |
| **6**     | ✅ Backend: /api/admin/dashboard (stats) — còn phần React                                                              | Backend xong |
| **7**     | ✅ Backend: /api/admin/users (cache + expiry) + refresh-cache — còn React                                              | Backend xong |
| **8**     | ✅ Backend: /api/admin/settings GET/POST + mailer.send_expiry_reminder — còn React form                                | Backend xong |
| **9**     | ✅ Backend: /api/admin/logs (filter + phân trang) — còn React + export CSV                                             | Backend xong |
| **10**    | ✅ Mobile UX: public.css media queries (chống iOS zoom, touch target, OTP numpad), admin hamburger + responsive layout | Xong         |
| **11a**   | ✅ Backend: token_store + request/verify/reset-with-token — còn UI "Quên MK?"                                          | Backend xong |
| **11b**   | ✅ Backend: /api/admin/send-reset-link — còn nút React                                                                 | Backend xong |
| **11c**   | ✅ scheduler.py + APScheduler + notify_logs chống gửi trùng                                                            | Xong         |

---

## Những thứ KHÔNG thay đổi

- Logic validation `validatePw` — copy nguyên sang `utils/validators.js`
- UI public page: màu `#1a56db`, white card, background image, logo
- Luồng 3 bước, không có nút Quay lại
- Backend `app.py` hiện tại — chỉ **thêm** endpoints admin mới
