# 🔐 AD Password Reset Tool

Công cụ **tự phục vụ reset mật khẩu Active Directory** dành cho người dùng nội bộ.
Người dùng xác thực qua mã OTP gửi về email, không cần liên hệ IT.

---

## Tính năng

- **Bước 1 — Nhập tên đăng nhập**: Tự động tra cứu tài khoản AD, hiển thị họ tên và email
- **Bước 2 — Xác thực OTP**: Gửi mã 6 chữ số đến email AD, hết hạn sau 5 phút
- **Bước 3 — Đặt mật khẩu mới**: Kiểm tra độ mạnh, áp dụng policy AD
- Kết nối **LDAPS (port 636)** — bảo mật, hỗ trợ tự ký chứng chỉ
- Giao diện **single-page HTML** — không cần build, chạy thẳng trên trình duyệt

---

## Cấu trúc thư mục

```
ldap-server/
├── app.py            # Flask API (endpoints chính)
├── config.py         # Đọc cấu hình từ .env
├── otp_store.py      # Lưu OTP in-memory, kiểm soát hết hạn & số lần thử
├── mailer.py         # Gửi email OTP qua SMTP
├── index.html        # Giao diện người dùng (3 bước)
├── images/
│   ├── logo.png
│   └── background.jpg
├── requirements.txt
├── scripts/
│   ├── install_service.ps1   # Cài Windows Service + IIS (chạy 1 lần)
│   └── manage_service.ps1    # Quản lý service hàng ngày
├── .env.example      # Mẫu cấu hình (copy → .env)
└── .env              # Cấu hình thực tế (không commit)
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

# Flask
SECRET_KEY=random-secret-key-32-chars-min
FLASK_DEBUG=false
FLASK_HOST=0.0.0.0
FLASK_PORT=5000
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

```bash
python app.py
```

Truy cập giao diện tại: **http://localhost:5000**

**Production (Windows Service):**
```powershell
PowerShell -ExecutionPolicy Bypass -File scripts\install_service.ps1
```

---

## API Endpoints

| Method | Endpoint                    | Mô tả                      |
| ------ | --------------------------- | -------------------------- |
| `GET`  | `/api/health`               | Kiểm tra trạng thái server |
| `GET`  | `/api/check-user?username=` | Tra cứu tài khoản AD       |
| `POST` | `/api/send-otp`             | Gửi mã OTP đến email       |
| `POST` | `/api/verify-otp`           | Xác minh mã OTP            |
| `POST` | `/api/reset-password`       | Reset mật khẩu AD          |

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
