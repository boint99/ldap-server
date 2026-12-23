---
name: ad-password-reset
description: >
  Skill cho dự án Reset Mật Khẩu Active Directory (AD) của PROJECT ACT — LDAP.
  Dùng khi người dùng muốn: build/sửa backend Python/LDAP3, sửa frontend HTML
  reset password, cấu hình kết nối AD/LDAP, xử lý lỗi LDAP, hoặc bất kỳ thao tác
  nào liên quan đến project này. Trigger ngay khi nhắc đến: reset password, AD,
  LDAP, ldap3, unicodePwd, sAMAccountName, hoặc bất cứ thứ gì liên quan đến
  quản lý user trên Active Directory.
---

# Skill: AD Password Reset — PROJECT ACT / LDAP

## Tổng quan dự án

Tool web nội bộ để reset mật khẩu Active Directory. Helpdesk/admin dùng giao diện HTML để nhập tên đăng nhập (sAMAccountName) và mật khẩu mới; backend Python gọi LDAP3 để thực hiện reset trên AD.

```
LDAP/
├── backend/
│   ├── app.py          # Flask app — API endpoint chính
│   ├── config.py       # Đọc biến môi trường, cấu hình LDAP
│   └── requirements.txt
├── frontend/
│   └── index.html      # Giao diện reset password
├── .env.example        # Mẫu biến môi trường (không commit .env thật)
└── .claude/
    ├── skills/ad-password-reset/SKILL.md  ← file này
    └── agent/          # Hướng dẫn cho từng sub-agent
```

## Backend — Python + LDAP3

### Yêu cầu bắt buộc với AD

| Điểm quan trọng | Chi tiết |
|---|---|
| Giao thức | LDAPS (port 636) hoặc STARTTLS — AD **từ chối** đổi password qua plain LDAP |
| Attribute | `unicodePwd` — không phải `userPassword` |
| Encoding | `'"<password>"'.encode('utf-16-le')` — dấu ngoặc kép là bắt buộc |
| Quyền | Account admin phải có quyền "Reset Password" trên OU chứa user |
| Operation | `MODIFY_REPLACE` — không dùng `MODIFY_ADD` |

### Cấu trúc Flask app

`app.py` có hai endpoint:

```
GET  /api/health           → kiểm tra service sống
GET  /api/check-user?username=X → tìm DN của user (trả về displayName, mail)
POST /api/reset-password   → reset password
     Body: { "username": "jdoe", "new_password": "P@ssw0rd123" }
```

### Core — đoạn reset password

```python
from ldap3 import MODIFY_REPLACE

def reset_ad_password(conn, user_dn: str, new_password: str) -> bool:
    # Phải encode UTF-16-LE, bọc trong dấu ngoặc kép
    unicode_pass = f'"{new_password}"'.encode('utf-16-le')
    success = conn.modify(
        user_dn,
        {'unicodePwd': [(MODIFY_REPLACE, [unicode_pass])]}
    )
    return success
```

### Cấu hình LDAP (đọc từ .env)

```python
LDAP_SERVER   = "ldaps://dc.company.local"   # dùng ldaps:// — bắt buộc
LDAP_PORT     = 636
LDAP_BASE_DN  = "DC=company,DC=local"
LDAP_ADMIN_DN = "CN=svc-ldap,OU=Service Accounts,DC=company,DC=local"
LDAP_ADMIN_PASSWORD = "<secret>"
LDAP_USE_SSL  = True
# Nếu cert tự ký: LDAP_VERIFY_CERT=false (chỉ dùng trong môi trường dev/test)
```

### Xử lý lỗi LDAP thường gặp

| Mã lỗi LDAP | Nguyên nhân | Xử lý |
|---|---|---|
| `49` (invalidCredentials) | Admin DN/password sai | Kiểm tra .env |
| `53` (unwillingToPerform) | Dùng plain LDAP (không SSL) | Chuyển sang LDAPS |
| `19` (constraintViolation) | Password không đủ độ phức tạp theo policy AD | Thông báo lại cho user |
| `32` (noSuchObject) | User không tồn tại hoặc sai Base DN | Kiểm tra search DN |

Luôn đọc `conn.result` sau mỗi thao tác để lấy mô tả lỗi chi tiết.

### Validate password phía backend

Trước khi gửi lên AD, kiểm tra tối thiểu:
- Độ dài ≥ 8 ký tự (thường AD yêu cầu ≥ 8, nhiều tổ chức ≥ 12)
- Có chữ hoa, chữ thường, số, ký tự đặc biệt (theo policy AD)
- Không chứa tên đăng nhập (sAMAccountName)

---

## Frontend — HTML

`frontend/index.html` là file duy nhất, **không cần build**, chạy trực tiếp trên browser.

### Yêu cầu UI

- Form: `username` (text), `new_password` (password), `confirm_password` (password)
- Validate trên client trước khi gửi: password khớp nhau, độ dài, hiển thị strength meter
- Gọi API backend qua `fetch()` đến `http://localhost:5000/api/reset-password`
- Hiển thị kết quả rõ ràng: thành công (xanh) / lỗi (đỏ) với message từ backend
- Toggle show/hide password
- Responsive, dùng CSS thuần — không cần framework

### Luồng UX

```
[Nhập username] → [Tab] → [Nhập password mới] → [Xác nhận password]
      → [Click Reset] → [Loading spinner] → [Thành công / Lỗi]
```

---

## Agent sub-tasks

| File | Nhiệm vụ |
|---|---|
| `.claude/agent/backend.md` | Build/debug Flask + LDAP3 |
| `.claude/agent/frontend.md` | Build/debug HTML/CSS/JS |
| `.claude/agent/tester.md` | Viết test, kiểm tra kết nối LDAP |
| `.claude/agent/security-reviewer.md` | Review bảo mật (credential exposure, injection) |

---

## Checklist trước khi deploy

- [ ] `.env` không được commit vào git (đã có trong `.gitignore`)
- [ ] Dùng LDAPS — không bao giờ plain LDAP trên production
- [ ] Log mọi reset action (username, thời gian, IP) nhưng **không log password**
- [ ] Giới hạn IP có thể gọi API (chỉ nội bộ)
- [ ] Cân nhắc thêm xác thực trước khi cho phép reset (OTP, verify employee ID...)
