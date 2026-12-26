---
name: session-token
description: >
  Chuẩn hóa cách xử lý SESSION và TOKEN trong dự án PROJECT ACT / LDAP (Flask +
  AD). Dùng ngay khi đụng tới: phiên đăng nhập admin (Flask session/cookie +
  bảng admin_sessions), token link đổi mật khẩu (token_store.py), mã OTP
  (otp_store.py), SECRET_KEY, thời hạn (TTL) / hết hạn, idle timeout, 1-phiên/user,
  thu hồi / dùng-một-lần (one-time), cooldown gửi lại, chống brute-force, cookie
  HttpOnly/SameSite/Secure, hoặc khi THÊM bất kỳ loại token/phiên mới (API token,
  refresh token, verify email, MFA...). Kích hoạt cả khi người dùng chỉ nói
  "token", "session", "phiên", "đăng nhập/đăng xuất", "link hết hạn", "xác thực"
  mà chưa nói chi tiết — mục tiêu là đảm bảo token luôn sinh an toàn, không lưu lộ
  ở bất kỳ đâu, có hạn dùng, và tiêu thụ đúng chỗ.
---

# Session & Token — Chuẩn dự án PROJECT ACT / LDAP

Mục tiêu: mỗi khi sửa/thêm phần xác thực tạm thời, hãy làm **giống nhau và an
toàn**. Các cơ chế dưới đây đã có sẵn — tái dùng đúng mẫu, đừng tự chế cách mới
trừ khi có lý do rõ ràng.

## Các cơ chế hiện có

| Cơ chế | File | Bản chất | Tồn tại qua restart? |
| --- | --- | --- | --- |
| **Phiên admin** | `app.py` (Flask `session`) **+ bảng `admin_sessions`** | Cookie *ký* bằng `SECRET_KEY` (client-side) **+ theo dõi server-side** | Cookie: có (nếu `SECRET_KEY` cố định); bảng server: có (SQLite) |
| **Token link reset** | `token_store.py` | Lưu **SHA-256** của token trong RAM | **Không** (mất khi restart) |
| **OTP** | `otp_store.py` | OTP trong RAM, TTL ngắn | **Không** |

> `token_store`/`otp_store` nằm trong RAM: **mất khi backend khởi động lại**, và
> chỉ chia sẻ trong **cùng một tiến trình**. Waitress chạy nhiều *thread* (chung
> bộ nhớ) nên hiện ổn; nếu sau này chạy nhiều *process* thì phải chuyển sang kho
> dùng chung (DB/Redis).
>
> Phiên admin thì khác: cookie được **ký**, đừng đổi `SECRET_KEY` bừa vì đổi là
> **đá văng toàn bộ phiên đang đăng nhập**. `SECRET_KEY` chỉ dùng để *ký cookie*
> — nó **không** thay thế token/OTP; mỗi lớp lo một việc.

## 7 nguyên tắc vàng (áp dụng cho MỌI token/phiên)

1. **Sinh bằng `secrets`, không bao giờ `random`.**
   Token/khóa an toàn phải khó đoán. Dùng `secrets.token_urlsafe(32)` (≈256 bit)
   hoặc `secrets.token_hex`. Module `random` dự đoán được → cấm dùng cho mọi thứ
   liên quan bảo mật.
   > ⚠️ Nợ kỹ thuật: `otp_store.py` hiện dùng `random.choices` cho OTP 6 số. Khi
   > sửa tới file này, nên đổi sang `secrets.choice`. OTP 6 số entropy vốn thấp —
   > chính `MAX_ATTEMPTS` + TTL mới là lớp bảo vệ, nên đừng nới lỏng chúng.

2. **Không lưu giá trị thô ở bất kỳ đâu.**
   - Token persist (sống lâu, có thể ghi ra ngoài) → lưu **hash** (`token_store`
     lưu `sha256(raw)`), so khớp bằng hash. Kẻ đọc được kho cũng không dùng lại được.
   - Không ghi token/OTP/mật khẩu vào **DB, log, hay response**. Log sự kiện qua
     `db.log_event(...)` (actor/ip/status/detail) nhưng **detail tuyệt đối không
     chứa giá trị bí mật** (dùng `_scrub()` trong `app.py` để che email trong lỗi).
   - Giá trị che (masked email...) chỉ xuất hiện trong **response tức thời cho
     người dùng**, không lưu lại.

3. **Luôn có hạn dùng (TTL) + dọn rác.**
   Mọi entry có `expires_at`/`created_at`, hết hạn sau TTL. Gọi `cleanup_expired()`
   ở đầu các endpoint liên quan để kho không phình. **TTL chuẩn hiện tại:**

   | Đối tượng | TTL |
   | --- | --- |
   | OTP | 5 phút |
   | Link reset — user tự yêu cầu | **15 phút** |
   | Link reset — admin gửi | **30 phút** |
   | Phiên admin — idle timeout | **15 phút** (xem #6) |

4. **Phân biệt "kiểm tra" và "tiêu thụ".**
   Mẫu quan trọng nhất của dự án:
   - `verify()` / `check()` = kiểm tra **không xóa** → dùng khi *mở trang / xác
     nhận trước* (có thể gọi nhiều lần).
   - `consume()` (token) / `verify()` (otp) = kiểm tra **và xóa** → gọi **đúng một
     lần**, tại hành động thay đổi trạng thái thật (đổi mật khẩu).
   Hệ quả: thao tác đổi mật khẩu phải đi qua đường *tiêu thụ*, nếu không token/OTP
   dùng lại được.

5. **Chống lạm dụng: cooldown gửi lại + giới hạn số lần thử.**
   - Gửi lại: `RESEND_COOLDOWN_SECONDS = 60` (chặn spam email/OTP).
   - Thử sai: `otp_store.MAX_ATTEMPTS = 5` rồi hủy mã. Khi thêm cơ chế mới luôn kèm
     2 lớp này — thiếu là mở cửa cho dò mã.
   - Gửi email/OTP thất bại (vd `SMTP_HOST` chưa cấu hình): log **cảnh báo** và ghi
     audit, nhưng **không in OTP/link/email** ra log (đã làm trong `mailer.py` +
     `_scrub`). Admin xem nguyên nhân qua trang **Nhật ký hệ thống**, không qua giá
     trị bí mật trong log.

6. **Phiên admin: cookie đúng cờ + server-side (idle 15′ + 1-phiên/user).**
   - Cookie: `SESSION_COOKIE_HTTPONLY=True`, `SESSION_COOKIE_SAMESITE="Lax"`,
     `PERMANENT_SESSION_LIFETIME`. **Lên HTTPS phải bật `SESSION_COOKIE_SECURE=True`**
     (dòng này đang comment trong `app.py`).
   - **Server-side (`admin_sessions`)**: mỗi đăng nhập tạo `session_id` ngẫu nhiên,
     lưu `{username, session_id, created_at, last_seen}`. `@require_admin` mỗi
     request: đối chiếu `session_id` + kiểm tra `last_seen`, rồi *trượt* mốc nhàn rỗi.
   - **Idle timeout = `ADMIN_IDLE_TIMEOUT_SECONDS` (15′)**: không hoạt động quá 15
     phút → xóa phiên, trả 401, FE tự về màn đăng nhập (xử lý 401 trong `api.js`).
   - **1 phiên/user (first-wins)**: đang có phiên còn hạn mà đăng nhập chỗ khác →
     **từ chối (409)**, người đến trước giữ phiên. Đăng xuất (`session.clear()` +
     `db.delete_admin_session`) giải phóng để đăng nhập lại ngay.
   - Mỗi request bảo vệ vẫn **tái kiểm tra** tài khoản (còn bị khóa không) — đừng
     chỉ tin cookie.

7. **`SECRET_KEY` mạnh, từ `.env`, ổn định.**
   Ký cookie phụ thuộc hoàn toàn vào nó. Ngẫu nhiên ≥ 32 ký tự
   (`python -c "import secrets; print(secrets.token_hex(32))"`), đặt trong `.env`
   (KHÔNG commit), **không đổi** trừ khi cố ý vô hiệu mọi phiên. Nếu thiếu,
   `config.py` sinh tạm `os.urandom(24)` → **mỗi lần restart logout sạch**;
   production bắt buộc khai báo cố định.

## Mẫu code chuẩn (bám theo `token_store.py`)

```python
import hashlib, secrets
from datetime import datetime, timedelta
from threading import Lock

_store: dict[str, dict] = {}        # key = sha256(raw) → {username, expires_at, ...}
_lock = Lock()                       # bắt buộc: nhiều thread waitress truy cập chung

def _hash(raw): return hashlib.sha256(raw.encode()).hexdigest()

def create(username, ttl_seconds=900) -> str:
    raw = secrets.token_urlsafe(32)                      # (1) sinh an toàn
    with _lock:
        _store[_hash(raw)] = {                           # (2) chỉ lưu hash
            "username": username,
            "expires_at": datetime.utcnow() + timedelta(seconds=ttl_seconds),  # (3) TTL
        }
    return raw                                           # raw chỉ trả về, không lưu

def verify(raw) -> str | None:                           # (4) kiểm tra, KHÔNG xóa
    with _lock:
        e = _store.get(_hash(raw))
        if not e or datetime.utcnow() > e["expires_at"]:
            _store.pop(_hash(raw), None)
            return None
        return e["username"]

def consume(raw) -> str | None:                          # (4) kiểm tra VÀ xóa (one-time)
    with _lock:
        e = _store.pop(_hash(raw), None)
        if not e or datetime.utcnow() > e["expires_at"]:
            return None
        return e["username"]
```

## Khi THÊM một loại token/phiên mới — checklist

- [ ] Sinh bằng `secrets` (≥ 32 byte cho token URL).
- [ ] Lưu **hash**, không lưu raw; raw chỉ trả về nơi gửi đi.
- [ ] Có `expires_at` (TTL) + `cleanup_expired()`.
- [ ] Tách rõ đường *kiểm tra* (không xóa) và *tiêu thụ* (xóa một lần).
- [ ] Có cooldown gửi lại + giới hạn số lần thử (nếu người dùng nhập/đoán được).
- [ ] Truy cập kho qua `Lock` (an toàn đa luồng).
- [ ] Ghi sự kiện qua `db.log_event()` — **không** kèm giá trị token/OTP/mật khẩu.
- [ ] Cần sống qua restart / chạy đa tiến trình → lưu ở DB (hash), không RAM.
- [ ] Nếu là phiên admin → đi qua `admin_sessions` (idle + 1-phiên/user) và FE phải
      xử lý 401 để chuyển về đăng nhập.

## Bẫy thường gặp

| Triệu chứng | Nguyên nhân | Cách đúng |
| --- | --- | --- |
| Link/OTP "hết hạn" ngay sau restart | Kho RAM mất khi backend khởi động lại | Bình thường với RAM; cần bền → DB |
| Đổi mật khẩu xong vẫn dùng lại được link | Dùng `verify()` thay vì `consume()` ở bước đổi thật | Hành động đổi/hết hạn phải *tiêu thụ* |
| Mọi admin bị đăng xuất sau deploy | `SECRET_KEY` đổi (hoặc không đặt → sinh ngẫu nhiên mỗi lần); hoặc bảng `admin_sessions` mới (lần đầu phải đăng nhập lại) | Đặt `SECRET_KEY` cố định trong `.env` |
| "Đang đăng nhập ở nơi khác" (409) | 1-phiên/user: phiên cũ còn hạn | Đăng xuất phiên cũ, hoặc chờ qua 15′ idle |
| Đang thao tác bỗng bị đá ra đăng nhập | Idle > 15′ hoặc bị đăng nhập nơi khác thay thế | Đúng thiết kế; đăng nhập lại |
| Token đoán được | Dùng `random`/thời gian/đếm tăng | `secrets.token_urlsafe` |
| Cookie bị JS đọc / gửi cross-site | Thiếu HttpOnly/SameSite/Secure | Đặt đủ cờ; bật Secure khi HTTPS |

## Bí danh UUID v7 (không lộ Id nội bộ ra FE)

Ngoài token/OTP/phiên, dự án còn che **định danh record** bằng UUID v7 — xem chi
tiết trong skill [[security-rules]] (mục "Không lộ định danh nội bộ"). Tóm tắt:

- `db.uuid7()` sinh UUID v7 (RFC 9562) — có timestamp, tối ưu index, khó dò tuần tự.
- `user_handles` (uuid↔username, ổn định) + cột `uuid` trong `reset_logs`/`audit_logs`.
- FE chỉ cầm `uuid`; thao tác gửi `uuid`, server resolve → Id thật → query.
- Dùng `uuid7()` này cho MỌI bí danh mới thay vì tạo cơ chế riêng.

## Dự kiến (chưa làm)

- **MFA cho đăng nhập admin** (xác thực nhiều yếu tố, vd OTP email bước 2 sau khi
  đúng tài khoản AD). Đã thống nhất làm **sau**. Khi làm: tái dùng `otp_store`,
  thêm bước xác thực trước khi tạo phiên `admin_sessions`, và vẫn giữ 1-phiên/user.
