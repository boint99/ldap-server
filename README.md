# 🔐 AD Password Reset Tool

Công cụ **tự phục vụ reset mật khẩu Active Directory** dành cho người dùng nội bộ.
Người dùng xác thực qua mã OTP gửi về email, không cần liên hệ IT.

> **Backend: FastAPI** (ASGI, chạy bằng uvicorn) — có docs tương tác tại `/docs`
> (Swagger UI) và `/redoc`. **Frontend: React + Vite** (thư mục `frontend/`).

---

## Tính năng

- **Bước 1 — Nhập tên đăng nhập**: Tự động tra cứu tài khoản AD, hiển thị họ tên và email
- **Bước 2 — Xác thực OTP**: Gửi mã 6 chữ số đến email AD, hết hạn sau 5 phút
- **Bước 3 — Đặt mật khẩu mới**: Kiểm tra độ mạnh, áp dụng policy AD
- Kết nối **LDAPS (port 636)** — bảo mật, hỗ trợ tự ký chứng chỉ
- **2 service account** tách vai (least-privilege): 1 CHỈ-ĐỌC (tra cứu/policy), 1 CHỈ-RESET
- Trang **quản trị** (React + Ant Design): dashboard, danh sách user, nhật ký, cấu hình
- API **FastAPI** có docs tương tác (`/docs`) — tự sinh schema từ Pydantic

---

## Cấu trúc thư mục

```
ldap-portal/
├── src/                        # Backend FastAPI
│   ├── app.py                  # Tạo app, middleware (session+CORS), handler lỗi, lifespan, router
│   ├── core/
│   │   ├── config.py           # Đọc .env → LDAPConfig, AppConfig
│   │   ├── database.py         # SQLite (logs, cache user AD, phiên admin, settings)
│   │   └── security.py         # Validate mật khẩu, mã hóa unicodePwd, ánh xạ lỗi LDAP, APIError
│   ├── api/
│   │   ├── deps.py             # Dependency: require_internal_ip, require_admin
│   │   └── routers/
│   │       ├── password.py     # check-user, OTP, reset/đổi MK, link (self-service)
│   │       ├── auth.py         # admin login/logout/me
│   │       └── admin.py        # users, logs, audit, dashboard, settings, send-link
│   ├── schemas/                # Pydantic request models (sinh ra Swagger /docs)
│   ├── services/               # ldap_service, mailer, otp_service, token_service
│   ├── stores/                 # otp_store, token_store (in-memory, có TTL)
│   ├── jobs/scheduler.py       # APScheduler nhắc hết hạn
│   └── templates/emails.py     # Nội dung + subject email (tách khỏi SMTP)
├── frontend/                   # React + Vite (public page + admin panel)
├── scripts/                    # install_service.ps1, manage_service.ps1, start.bat
├── data/                       # SQLite app.db (KHÔNG commit)
├── main.py                     # Chạy trực tiếp: python main.py
├── requirements.txt
├── .env.example                # Mẫu cấu hình (copy → .env)
└── .env                        # Cấu hình thực tế (không commit)
```

---

## Yêu cầu hệ thống

| Thành phần       | Phiên bản                             |
| ---------------- | ------------------------------------- |
| Python           | ≥ 3.10                                |
| Active Directory | Windows Server 2016+                  |
| LDAPS            | Bật trên Domain Controller (port 636) |
| SMTP             | Hỗ trợ SSL/TLS (port 465 hoặc 587)    |

---

## Cài đặt

### 1. Clone repository

```bash
git clone https://github.com/boint99/ldap-server.git
cd ldap-server
```

### 2. Cài thư viện Python

```bash
pip install -r requirements.txt
```

### 3. Tạo file cấu hình

```bash
cp .env.example .env
```

Chỉnh sửa `.env` với thông tin thực tế:

```env
# Active Directory
LDAP_SERVER=ldaps://192.168.1.231
LDAP_PORT=636
LDAP_USE_SSL=true
LDAP_VERIFY_CERT=false
LDAP_BASE_DN=DC=student,DC=local
LDAP_ADMIN_DN=administrator@student.local
LDAP_ADMIN_PASSWORD=your-password

# Server (giữ tên biến FLASK_* để tương thích .env cũ)
SECRET_KEY=random-secret-key-32-chars-min
FLASK_DEBUG=false
FLASK_HOST=0.0.0.0              # host uvicorn bind
FLASK_PORT=5000                # port uvicorn bind
ALLOWED_IPS=                    # Để trống = cho phép tất cả

# SMTP Email
SMTP_HOST=mail.company.vn
SMTP_PORT=465
SMTP_USER=noreply@company.vn
SMTP_PASSWORD=your-smtp-password
SMTP_FROM=noreply@company.vn
SMTP_USE_SSL=true
```

> ⚠️ **Không commit file `.env`** — đã được thêm vào `.gitignore`

### 4. Bật LDAPS trên Domain Controller

Chạy lệnh sau trên máy chủ AD (PowerShell với quyền Admin):

```powershell
# Tạo chứng chỉ tự ký và bind vào LDAPS
$cert = New-SelfSignedCertificate `
    -DnsName $env:COMPUTERNAME `
    -CertStoreLocation "Cert:\LocalMachine\My" `
    -KeyUsage DigitalSignature, KeyEncipherment `
    -KeyAlgorithm RSA -KeyLength 2048

# Restart dịch vụ AD DS
Restart-Service "NTDS" -Force
```

---

## Khởi động

**Backend (dev):**
```bash
python main.py
# hoặc: python -m uvicorn src.app:app --host 0.0.0.0 --port 5000 --reload
```

- API: **http://localhost:5000/api/health**
- Swagger UI (thử API trực tiếp): **http://localhost:5000/docs**

**Frontend (dev):**
```bash
cd frontend
npm install
npm run dev      # http://localhost:5173 (proxy /api → :5000)
```

**Production (Windows Service):**
```powershell
PowerShell -ExecutionPolicy Bypass -File scripts\install_service.ps1
```

> ⚠️ Backend chạy **1 worker uvicorn** (otp_store/token_store là in-memory + 1 scheduler
> duy nhất). Không tăng số worker; cần thêm tải thì dùng thread pool mặc định của uvicorn.

---

## API Endpoints

> 📖 Danh sách đầy đủ + thử trực tiếp: **`/docs`** (Swagger UI).

| Method | Endpoint                    | Mô tả                           |
| ------ | --------------------------- | ------------------------------- |
| `GET`  | `/api/health`               | Kiểm tra trạng thái server      |
| `GET`  | `/api/check-user?username=` | Tra cứu tài khoản AD            |
| `POST` | `/api/send-otp`             | Gửi mã OTP đến email            |
| `POST` | `/api/verify-otp`           | Xác minh mã OTP                 |
| `POST` | `/api/reset-password`       | Reset mật khẩu AD (qua OTP)     |
| `POST` | `/api/change-password`      | Tự đổi mật khẩu (biết MK cũ)    |
| `POST` | `/api/request-reset-link`   | Gửi link đổi MK qua email       |
| `POST` | `/api/admin/login`          | Đăng nhập trang quản trị        |
| `GET`  | `/api/admin/users`          | Danh sách user + hạn mật khẩu   |

---

## Kiểm thử (test)

**Backend (pytest — mock LDAP, không đụng AD thật, DB tạm):**
```bash
pip install -r requirements-dev.txt
python -m pytest            # 85 test: security, stores, DB, API public + admin
```

**Frontend (Vitest — jsdom):**
```bash
cd frontend     # hiện tại là view/
npm install
npm run test               # 18 test: validators, strength, generatePassword, statusLabel
```

---

## Quy tắc mật khẩu

Mật khẩu mới phải đáp ứng **đồng thời** các điều kiện:

- ✅ Ít nhất **8 ký tự**
- ✅ Có chữ **HOA**, chữ **thường**, **số** và **ký tự đặc biệt**
- ❌ Không chứa chuỗi liên tiếp: `1234`, `abcd`, `4321`…
- ❌ Không chứa chuỗi phổ biến: `password`, `qwerty`, `123456`…
- ❌ Không chứa tên đăng nhập, email hoặc họ tên

Validation chạy **cả client lẫn server** — backend luôn kiểm tra lại.

---

## Bảo mật

| Mục          | Trạng thái                            |
| ------------ | ------------------------------------- |
| Kết nối AD   | LDAPS (TLS, port 636)                 |
| OTP          | Lưu server-side, không gửi về browser |
| Email        | Che giấu một phần: `bo***@company.vn` |
| Password log | Không ghi log nội dung mật khẩu       |
| `.env`       | Excluded khỏi git                     |

---

## Khắc phục sự cố

**Lỗi kết nối LDAPS (WinError 10054)**
→ LDAPS chưa được bật trên DC. Xem hướng dẫn bật LDAPS ở phần cài đặt.

**`strongerAuthRequired` trên port 389**
→ AD yêu cầu ký LDAP. Chuyển sang LDAPS (port 636).

**Không nhận được email OTP**
→ Kiểm tra cấu hình SMTP trong `.env`. Thử `SMTP_USE_SSL=false` với port 587.

---

## License

Internal use — ACT Telecommunications
