---
name: project-act-tool
description: >
  Skill cho dự án Reset Mật Khẩu Active Directory (AD) của PROJECT ACT — LDAP.
  Dùng khi người dùng muốn: build/sửa backend Python/LDAP3, sửa frontend HTML
  reset password, cấu hình kết nối AD/LDAP, xử lý lỗi LDAP, deploy Windows Service,
  cấu hình IIS, NSSM, hoặc bất kỳ thao tác nào liên quan đến project này.
  Trigger ngay khi nhắc đến: reset password, AD, LDAP, ldap3, unicodePwd,
  sAMAccountName, OTP, NSSM, IIS, waitress, hoặc bất cứ thứ gì liên quan đến
  quản lý user trên Active Directory.
---

# Skill: AD Password Reset — PROJECT ACT / LDAP

## Tổng quan dự án

Tool web nội bộ để tự phục vụ reset mật khẩu Active Directory qua 3 bước:

1. Nhập username → tra cứu AD
2. Nhận OTP qua email → xác minh
3. Đặt mật khẩu mới → reset trên AD qua LDAPS

**GitHub:** https://github.com/boint99/ldap-server.git

### Quy ước định danh (username) — QUAN TRỌNG

- **`username` = phần LOCAL của email cá nhân** (phần TRƯỚC dấu `@`, KHÔNG gồm
  `@domain`). Vd email `nguyenvana@vienthongact.vn` → username là `nguyenvana`.
- **Gợi ý cho người dùng cuối** ở nơi họ nhập username trên **trang public reset**
  (`ResetPage.jsx`, class `.field-hint`) và trong **email gửi đi** (`USERNAME_HINT`
  trong `email_templates.py`). Mục tiêu: user khỏi nhập nhầm cả `@...`. KHÔNG hiện ở
  trang đăng nhập admin (admin đã biết tài khoản của mình).
- Backend vẫn tra cứu AD theo `sAMAccountName` = chuỗi username này.

### Email — tách template khỏi logic gửi

- `mailer.py` CHỈ lo SMTP (kết nối/login/sendmail). Nội dung + subject nằm ở
  `email_templates.py`, mỗi hàm trả `(subject, html)`: `otp()`, `reset_link()`,
  `expiry_reminder()`, khung chung `wrap()`.
- Giữ nguyên tắc bảo mật: KHÔNG log/lưu nội dung email (OTP/link chỉ trong mail gửi đi).

## Cấu trúc thư mục (hiện tại)

```
ldap-server/              ← root project (không còn subfolder ldap/)
├── app.py                # Flask API — tất cả endpoint
├── config.py             # Đọc .env → AppConfig, LDAPConfig
├── otp_store.py          # OTP in-memory, check()/verify()/generate()
├── mailer.py             # Logic gửi SMTP (kết nối/login/sendmail)
├── email_templates.py    # Template HTML + subject của email (TÁCH khỏi mailer)
├── index.html            # Giao diện 3 bước (single HTML)
├── images/
│   ├── logo.png
│   └── background.jpg
├── requirements.txt
├── scripts/
│   ├── install_service.ps1   # Cài NSSM service + IIS (chạy 1 lần, Admin)
│   ├── manage_service.ps1    # start/stop/restart/status/logs
│   └── start.bat             # NSSM gọi khi start service
├── .env                  # Cấu hình thật — KHÔNG commit
└── .env.example          # Mẫu — commit được
```

## Môi trường thực tế

| Thành phần            | Giá trị                                                             |
| --------------------- | ------------------------------------------------------------------- |
| AD Domain             | `student.local`                                                     |
| Domain Controller     | `AD-PRI.student.local` — `192.168.1.231`                            |
| LDAPS port            | 636, cert tự ký (`LDAP_VERIFY_CERT=false`)                          |
| Admin bind            | `administrator@student.local`                                       |
| SMTP                  | `mail.vienthongact.vn:465` SSL                                      |
| Python                | `C:\Users\boint\AppData\Local\Programs\Python\Python314\python.exe` |
| Project path (server) | `C:\Project\ldap-server`                                            |
| Service name          | `ADPasswordReset` (NSSM)                                            |

## Backend — Flask API

### Endpoints

```
GET  /api/health                     → ping
GET  /api/check-user?username=X      → tìm user AD (format lồng, xem dưới)
POST /api/send-otp    {username}     → gửi OTP đến email AD của user
POST /api/verify-otp  {username,otp} → check OTP (không tiêu thụ)
POST /api/reset-password {username,otp,new_password} → verify OTP + reset
GET  /api/otp-status?username=X      → seconds còn lại của OTP
```

### Format response `/api/check-user` (dạng LỒNG — dễ mở rộng về sau)

Cấu trúc `success` + `source` + `message` + `data.<đối_tượng>` (thay cờ phẳng cũ
`exists/has_email`). Mục đích: sau này thêm nguồn / loại đối tượng khác mà không phá
cấu trúc. Quy ước: **`success = true` chỉ khi tra cứu OK và CÓ user**; không tìm
thấy / thiếu tham số / lỗi LDAP → `success: false` + `data: {}` + `message` mô tả.

```jsonc
// Tìm thấy — HTTP 200:
{
  "success": true,
  "source": "active_directory",
  "message": "OK",
  "data": {
    "domain_user": {
      "exists": true,
      "display_name": "Luu Minh Triet",
      "username": "trietlm1",              // = sAMAccountName
      "email": "trietlm1@vienthongact.vn",
      "department": "IT",
      "title": "IT Support",
      "enabled": true                      // not (uac & ACCOUNTDISABLE)
    }
  }
}
// Không tìm thấy — HTTP 404:
{ "success": false, "source": "active_directory", "message": "User not found", "data": {} }
// Thiếu username — HTTP 400 / Lỗi LDAP — HTTP 500: như trên, message tương ứng, data {}
```

- Backend: `check_user` query **live** (`_find_user`) để có `department`/`title`/
  `enabled` mới nhất; `_find_user` đã thêm attribute `department`, `title`.
- FE kiểm `data.success` + đọc `data.data.domain_user` (xem `ResetPage.jsx` →
  `lookupUser`). **Khi đổi format API phải sửa luôn FE** kẻo vỡ luồng nhập username.

### LDAP — điểm quan trọng

```python
# Reset password — bắt buộc LDAPS + encode UTF-16-LE
unicode_pass = f'"{new_password}"'.encode("utf-16-le")
conn.modify(user_dn, {"unicodePwd": [(MODIFY_REPLACE, [unicode_pass])]})
```

### OTP Store — 2 hàm phân biệt

```python
otp_store.check(username, otp)   # kiểm tra KHÔNG tiêu thụ → dùng ở verify-otp
otp_store.verify(username, otp)  # kiểm tra VÀ xóa      → dùng ở reset-password
```

### Password validation (`_validate_password`)

- Tối thiểu 8 ký tự
- Có HOA, thường, số, ký tự đặc biệt
- Không chứa chuỗi liên tiếp ≥ 4 ký tự (1234, abcd...)
- Không chứa chuỗi yếu (`_COMMON_WEAK` list)
- Không chứa username, local email, họ/tên
- **Chạy cả client lẫn server** — backend luôn kiểm tra lại

### Startup check

```python
# Khi chạy python app.py, kiểm tra LDAPS trước khi serve
def _check_ldap_on_startup():
    ...  # SystemExit(1) nếu không kết nối được
```

## Frontend — index.html

- **API base:** `window.location.origin` nếu truy cập qua port 5000, hoặc `hostname:5000` nếu truy cập qua port 80
- **3 bước:** lookup user → OTP → new password
- **Không có nút Quay lại** ở bước 2 và 3
- **Validate client-side** trước khi gửi (mirror backend `_validate_password`)
- **Logo:** `images/logo.png`, background: `images/background.jpg`
- **Màu accent:** `#1a56db` (xanh)

## Deploy Production (Windows Server 2016)

```powershell
# 1. Clone
git clone https://github.com/boint99/ldap-server.git C:\Project\ldap-server

# 2. Cài packages cho đúng Python
"C:\Users\...\python.exe" -m pip install -r requirements.txt

# 3. Tạo .env từ .env.example, điền thông tin thật

# 4. Cài service + IIS (1 lần)
PowerShell -ExecutionPolicy Bypass -File scripts\install_service.ps1

# 5. Quản lý hàng ngày
PowerShell -ExecutionPolicy Bypass -File scripts\manage_service.ps1 status
```

### Lưu ý deploy quan trọng

- **Python path:** PyManager không phải Python thật — dùng full path đến `python.exe` thật
- **FLASK_HOST phải là `0.0.0.0`** để nhận request từ ngoài (không phải `127.0.0.1`)
- **NSSM AppParameters** phải có `--host=0.0.0.0` nếu không dùng start.bat
- **ARR (IIS):** cần cài riêng để proxy port 80 → 5000. Nếu chưa cài, mở firewall port 5000 trực tiếp
- **Port 5000 firewall:** `New-NetFirewallRule -DisplayName "Flask" -Direction Inbound -Protocol TCP -LocalPort 5000 -Action Allow`

## Lỗi thường gặp

| Lỗi                                            | Nguyên nhân                      | Fix                                                |
| ---------------------------------------------- | -------------------------------- | -------------------------------------------------- |
| `ModuleNotFoundError: No module named 'flask'` | Sai Python executable            | Dùng full path python.exe                          |
| Service PAUSED ngay sau start                  | Python crash — packages chưa cài | `python.exe -m pip install -r requirements.txt`    |
| `ERR_CONNECTION_REFUSED :5000`                 | Flask bind 127.0.0.1             | `FLASK_HOST=0.0.0.0` + nssm set `--host=0.0.0.0`   |
| IIS 404                                        | ARR chưa cài                     | Mở port 5000 trực tiếp hoặc cài ARR                |
| `index.lock exists`                            | Git process cũ                   | `rm -f .git/index.lock`                            |
| OTP font lỗi (Ä'Ã£)                            | File UTF-8 không BOM             | Dùng Write tool, không dùng PowerShell Set-Content |

## Checklist deploy

- [ ] `.env` không commit — đã có trong `.gitignore`
- [ ] `FLASK_DEBUG=false` trên production
- [ ] `SECRET_KEY` ngẫu nhiên ≥ 32 ký tự (`python -c "import secrets; print(secrets.token_hex(32))"`)
- [ ] LDAPS — không plain LDAP
- [ ] `FLASK_HOST=0.0.0.0` để nhận request từ mạng
- [ ] Firewall mở port 5000 (hoặc dùng IIS ARR proxy port 80)
- [ ] Test gửi OTP thật trước khi thông báo người dùng
