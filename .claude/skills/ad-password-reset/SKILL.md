---
name: project-act-tool
description: >
  Skill cho dự án Reset Mật Khẩu Active Directory (AD) của PROJECT ACT — LDAP.
  Dùng khi người dùng muốn: build/sửa backend Python (FastAPI/uvicorn/ldap3), sửa
  frontend React (thư mục frontend/), cấu hình kết nối AD/LDAP, xử lý lỗi LDAP,
  deploy Windows Service, cấu hình IIS, NSSM, hoặc bất kỳ thao tác nào liên quan.
  Trigger ngay khi nhắc đến: reset password, AD, LDAP, ldap3, unicodePwd,
  sAMAccountName, OTP, FastAPI, uvicorn, pydantic, Swagger /docs, NSSM, IIS,
  hoặc bất cứ thứ gì liên quan đến quản lý user trên Active Directory.
---

# Skill: AD Password Reset — PROJECT ACT / LDAP

## Tổng quan dự án

Tool web nội bộ tự phục vụ reset mật khẩu Active Directory:

- **Public**: nhập username → OTP qua email → đặt MK mới; HOẶC tự đổi MK (biết MK cũ);
  HOẶC nhận link đổi MK qua email (token).
- **Admin panel**: dashboard, danh sách user + hạn MK, nhật ký reset/kiểm toán,
  cấu hình nhắc email, gửi link reset cho user.

**Backend: FastAPI** (ASGI, chạy bằng **uvicorn**) — docs tương tác tại `/docs`
(Swagger UI) + `/redoc`, schema tự sinh từ **Pydantic**.
**Frontend: React + Vite + Ant Design** (thư mục `frontend/`).
**DB: SQLite** (`data/app.db`, WAL). **Scheduler: APScheduler**.

**GitHub:** https://github.com/boint99/ldap-server.git

### Quy ước định danh (username) — QUAN TRỌNG

- **`username` = phần LOCAL của email cá nhân** (phần TRƯỚC dấu `@`). Vd email
  `nguyenvana@vienthongact.vn` → username là `nguyenvana`.
- **Gợi ý cho người dùng cuối** ở trang public reset (`ResetPage.jsx`) và trong
  **email gửi đi** (`USERNAME_HINT` trong `src/templates/emails.py`). KHÔNG hiện ở
  trang đăng nhập admin.
- Backend tra cứu AD theo `sAMAccountName` = chuỗi username này.

### 2 service account (least-privilege) — QUAN TRỌNG

- **READ** (`LDAP_READ_DN`/`LDAP_READ_PASSWORD`): bind + tra cứu user + đọc policy.
  Không cần quyền ghi. Dùng cho mọi lookup/sync/dashboard.
- **RESET** (`LDAP_RESET_DN`/`LDAP_RESET_PASSWORD`): CHỈ `MODIFY_REPLACE unicodePwd`
  (quyền "Reset Password" trên OU user). Dùng bởi admin reset + link reset.
- Cả hai fallback về `LDAP_ADMIN_DN`/`LDAP_ADMIN_PASSWORD` nếu không set (tương thích cũ).
- Đăng nhập admin panel: bind bằng **chính tài khoản người thật**, phải thuộc
  `LDAP_ADMIN_GROUP` (khớp cả nested qua matching-rule-in-chain) hoặc `LDAP_ADMIN_USERS`.

### Email — tách template khỏi logic gửi

- `src/services/mailer.py` CHỈ lo SMTP (kết nối/login/sendmail). Nội dung + subject
  nằm ở `src/templates/emails.py`: `otp()`, `reset_link()`, `expiry_reminder()`, `wrap()`.
- KHÔNG log/lưu nội dung email (OTP/link chỉ trong mail gửi đi). Che email trong mọi
  log bằng `security.scrub()`; che hiển thị cho user bằng `security.mask_email()`.

## Cấu trúc thư mục (FastAPI, layered)

```
ldap-portal/
├── src/                        # Backend FastAPI
│   ├── app.py                  # create app, middleware (SessionMiddleware+CORS), handler lỗi, lifespan, include_router
│   ├── core/
│   │   ├── config.py           # LDAPConfig, AppConfig (đọc .env; vẫn dùng tên FLASK_* cho host/port/secret)
│   │   ├── database.py         # SQLite: reset_logs, audit_logs, ad_users cache, admin_sessions, settings, user_handles(uuid v7)
│   │   └── security.py         # validate_password, encode_pw, map_ldap_error/map_change_error, bind_error_message, scrub, mask_email, is_disabled, APIError, hằng số phiên
│   ├── api/
│   │   ├── deps.py             # require_internal_ip, require_admin (trả username; raise APIError)
│   │   └── routers/
│   │       ├── password.py     # /api: check-user, send/verify-otp, reset-password, otp-status, change-password, request-reset-link, verify-reset-token, reset-with-token
│   │       ├── auth.py         # /api/admin: login, logout, me
│   │       └── admin.py        # /api/admin: users, logs, audit-logs, dashboard, refresh-cache, settings(GET/POST), notify-expiring-now, send-reset-link
│   ├── schemas/                # Pydantic: auth.py, password.py (trường default "" → router tự check "Thiếu…")
│   ├── services/
│   │   ├── ldap_service.py     # TẬP TRUNG mọi LDAP: get_connection/get_reset_connection, find_user, lookup_user, reset_ad_password, account_still_valid_live, authenticate_admin, refresh_cache, calc_expiry, policy
│   │   ├── mailer.py           # SMTP
│   │   ├── otp_service.py      # facade re-export stores/otp_store
│   │   └── token_service.py    # facade stores/token_store + reset_link_url()
│   ├── stores/                 # otp_store.py, token_store.py (in-memory, TTL, chống brute-force / SHA-256 token)
│   ├── jobs/scheduler.py       # APScheduler: notify_expiring_job, _daily_job, start_scheduler()
│   └── templates/emails.py     # nội dung + subject email
├── frontend/                   # React + Vite (đổi tên từ view/)
│   └── src/pages/ResetPage.jsx, pages/admin/*, utils/api.js (credentials:"include", base "")
├── scripts/                    # install_service.ps1, manage_service.ps1, start.bat
├── data/app.db                 # SQLite — KHÔNG commit
├── main.py                     # python main.py → uvicorn.run("src.app:app")
├── requirements.txt            # fastapi, uvicorn[standard], pydantic, itsdangerous, ldap3, python-dotenv, APScheduler
├── .env                        # secrets — KHÔNG commit
└── .env.example
```

## Môi trường thực tế (test hiện tại — có thể đổi)

| Thành phần        | Giá trị                                                            |
| ----------------- | ----------------------------------------------------------------- |
| AD Domain         | `actad1.local`                                                    |
| Domain Controller | `192.168.1.230`, LDAPS 636, cert tự ký (`LDAP_VERIFY_CERT=false`) |
| READ account      | `it@actad1.local` (lookup + policy)                               |
| RESET account     | `boint@actad1.local` (chỉ reset — production nên thay bằng svc account riêng) |
| Admin group       | `CN=BPHTCN,OU=BPHTCN,OU=BCNTTCDS,OU=HO,DC=actad1,DC=local`        |
| SMTP              | `mail.vienthongact.vn:465` SSL                                    |
| Python (dev)      | `venv/` Python 3.10 (`./venv/Scripts/python.exe`)                 |
| Project path (server) | `C:\Project\ldap-server`                                      |
| Service name      | `ADPasswordReset` (NSSM chạy uvicorn)                             |

## Backend — FastAPI

### Chạy / test

```bash
# dev
python main.py
python -m uvicorn src.app:app --host 0.0.0.0 --port 5000 --reload
# docs: http://localhost:5000/docs
# import-check nhanh (không bind port):
PYTHONUTF8=1 ./venv/Scripts/python.exe -c "import sys; sys.path.insert(0,'.'); import src.app"
```

> ⚠️ **BẮT BUỘC 1 worker uvicorn**: `otp_store`/`token_store` là in-memory + chỉ 1
> scheduler. Nhiều worker = OTP/token loạn + gửi mail trùng. Concurrency dựa vào
> thread pool của uvicorn (endpoint khai báo `def` sync → chạy trong threadpool,
> an toàn cho ldap3 blocking).

### Hợp đồng API — giữ nguyên để FE không vỡ

- Mọi response giữ shape `{"success": bool, "message": str, ...}` (một số thêm
  `source`/`data`). FE (`frontend/src/utils/api.js`) đọc `data.success`/`data.message`
  và tự về `/admin/login` khi gặp 401.
- Lỗi từ dependency → raise `APIError(status, message)`; handler ở `src/app.py` trả
  `{success:false, message}` + đúng HTTP status. Lỗi trong route → `JSONResponse(...)`.
- `RequestValidationError` được map về `{success:false, message:"Dữ liệu gửi lên không hợp lệ"}`
  (400) thay cho body 422 mặc định.

### Endpoints

```
GET  /api/health
GET  /api/check-user?username=X          → {success,source,message,data.domain_user{...}}
POST /api/send-otp    {username}
POST /api/verify-otp  {username,otp}      → check (KHÔNG tiêu thụ)
POST /api/reset-password {username,otp,new_password} → verify OTP (tiêu thụ) + reset
GET  /api/otp-status?username=X
POST /api/change-password {username,old_password,new_password}   → bind MK cũ + MODIFY_DELETE/ADD
POST /api/request-reset-link {username}                           → token TTL 15'
GET  /api/verify-reset-token?token=
POST /api/reset-with-token {token,new_password}                  → consume (single-use) + reset
POST /api/admin/login {username,password}  | POST /api/admin/logout | GET /api/admin/me
GET  /api/admin/users | /logs | /audit-logs | /dashboard
POST /api/admin/refresh-cache | /settings | /notify-expiring-now | /send-reset-link {uuid}
GET  /api/admin/settings
```

### LDAP — điểm quan trọng

```python
# Reset (admin / link): account RESET — src/services/ldap_service.py
unicode_pass = f'"{new_password}"'.encode("utf-16-le")   # security.encode_pw
conn.modify(user_dn, {"unicodePwd": [(MODIFY_REPLACE, [unicode_pass])]})

# Tự đổi (biết MK cũ): bind bằng chính user rồi DELETE old + ADD new (tôn trọng history/age)
conn.modify(dn, {"unicodePwd": [(MODIFY_DELETE,[old]),(MODIFY_ADD,[new])]})
```

- "Reset Password" là **control access extended right** (GUID `00299570-...`), khác
  quyền ghi attribute thường. `allowedAttributesEffective` có thể gây hiểu lầm — muốn
  chắc phải đọc DACL thật (`nTSecurityDescriptor`, sdflags=0x04).
- `pwdLastSet`/`userAccountControl`/`maxPwdAge`: đọc **RAW** (`raw_values`) tránh ldap3
  tự format thành datetime → sai số (hỏng pre-check min-age + cache).
- Quyền admin nested: filter `memberOf:1.2.840.113556.1.4.1941:=<group DN>`.

### Phiên admin (server-side) — bảo mật

- Cookie ký bằng **Starlette SessionMiddleware** (`SECRET_KEY`, HttpOnly, SameSite=Lax,
  max_age=`SESSION_HOURS`h). Chỉ chứa `admin_user`/`sid`/`last_auth_check` — KHÔNG secret.
- Nguồn sự thật = bảng `admin_sessions`: ép **1 phiên/user** (first-wins), **idle
  timeout 15'**, **tái xác thực với AD** (throttle 60s) để thu hồi khi user bị
  disable / rớt quyền. Logic ở `src/api/deps.py:require_admin`.

### Password validation (`security.validate_password`)

- ≥ 8 ký tự (hoặc `minPwdLength` của AD, lấy max); đủ HOA/thường/số/ký tự đặc biệt.
- Không chuỗi liên tiếp ≥4 (1234/abcd), không chuỗi yếu (`_COMMON_WEAK`), không chứa
  username / local email / họ tên. Chạy **cả client lẫn server**.

## Frontend — React + Vite (`frontend/`)

- Dev: `cd frontend && npm run dev` (http://localhost:5173, proxy `/api` → `:5000`).
- `utils/api.js`: `credentials:"include"`, base `""` (same-origin qua IIS ở prod).
- Public: `ResetPage.jsx` (view="home" ở `/`, view="token" ở `/dat-lai-mat-khau`).
- Admin: `pages/admin/*` (AntD). Ngày hiển thị **dd-MM-YYYY** (dayjs), tham số API vẫn ISO.

## Deploy Production (Windows Server) — NSSM + IIS

```powershell
git clone https://github.com/boint99/ldap-server.git C:\Project\ldap-server
"C:\...\python.exe" -m pip install -r requirements.txt
# tạo .env từ .env.example
PowerShell -ExecutionPolicy Bypass -File scripts\install_service.ps1
PowerShell -ExecutionPolicy Bypass -File scripts\manage_service.ps1 status
```

- NSSM chạy: `python -m uvicorn src.app:app --host 0.0.0.0 --port 5000 --workers 1`.
- `FLASK_HOST=0.0.0.0` (tên biến giữ nguyên) để nhận request từ ngoài.
- IIS ARR proxy port 80 → 5000; nếu chưa có ARR thì mở firewall port 5000.
- Frontend build: `cd frontend && npm run build` → copy `dist/` vào site IIS (SPA
  fallback cho BrowserRouter).

## Kiểm thử (test)

- **Backend**: `tests/` (pytest + FastAPI `TestClient`). Mock LDAP bằng
  `monkeypatch.setattr(ldap_service, "find_user"/"reset_ad_password"/..., ...)` và
  SMTP bằng `mailer.send_otp/send_reset_link`. DB ép sang thư mục tạm qua env
  `BASE_DIR` (đặt TRƯỚC khi import `src`) — xem `tests/conftest.py`. `client`
  fixture KHÔNG chạy lifespan (tránh warm-cache + scheduler đụng AD).
  Chạy: `pip install -r requirements-dev.txt && python -m pytest`.
- **Frontend**: Vitest (jsdom) cho hàm thuần — `src/utils/*.test.js`
  (`validators.js`, `passwordExpiry.js`). Chạy: `cd frontend && npm run test`.
- Khi SỬA `security.validate_password` thì PHẢI sửa song song `utils/validators.js`
  (mirror) + cập nhật cả 2 bộ test.

## Lỗi thường gặp

| Lỗi                                              | Nguyên nhân                         | Fix                                              |
| ------------------------------------------------ | ----------------------------------- | ------------------------------------------------ |
| `ModuleNotFoundError: No module named 'fastapi'` | Sai Python executable               | Dùng full path python.exe + `pip install -r`     |
| `Error loading ASGI app. ... 'src.app'`          | Chạy uvicorn sai thư mục            | Chạy từ root project (có thư mục `src/`)         |
| Service PAUSED ngay sau start                    | Python crash — thiếu package        | `python.exe -m pip install -r requirements.txt`  |
| OTP/token "mất" ngẫu nhiên                       | Chạy >1 worker uvicorn              | Dùng `--workers 1` (bắt buộc)                    |
| `ERR_CONNECTION_REFUSED :5000`                   | bind 127.0.0.1                      | `FLASK_HOST=0.0.0.0` + `--host 0.0.0.0`          |
| 401 lặp ở admin panel                            | SECRET_KEY đổi / cookie cũ          | Đăng nhập lại (đổi framework = logout 1 lần)     |
| Font tiếng Việt lỗi khi ghi file                 | UTF-8 không BOM qua PowerShell      | Dùng Write tool, không Set-Content               |

## Checklist deploy

- [ ] `.env` không commit (đã có trong `.gitignore`); `data/` không commit
- [ ] `FLASK_DEBUG=false`; `SECRET_KEY` ngẫu nhiên ≥32 ký tự
- [ ] LDAPS (không plain LDAP); 2 account READ/RESET đúng quyền
- [ ] `FLASK_HOST=0.0.0.0`; uvicorn `--workers 1`
- [ ] Firewall mở 5000 (hoặc IIS ARR proxy 80→5000)
- [ ] `frontend/` đã `npm run build` + copy `dist/` vào IIS site
- [ ] Test gửi OTP + reset thật trước khi thông báo người dùng
