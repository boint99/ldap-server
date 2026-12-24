# Frontend Agent — AD Password Reset

## Nhiệm vụ
Build và debug `index.html` — giao diện 3 bước reset password, single file, không build step.
File nằm ở root project: `C:\Project\ldap-server\index.html`

## Luồng 3 bước

```
Bước 1: Nhập username → GET /api/check-user → hiện tên + nút "Gửi OTP" (nếu có email)
Bước 2: Nhập OTP    → POST /api/verify-otp → chuyển bước 3 (OTP chưa bị tiêu thụ)
Bước 3: Nhập mật khẩu mới → POST /api/reset-password (OTP + password)
```

**Không có nút Quay lại** ở bước 2 và 3.

## API Base URL

```js
// Tự động đúng mọi môi trường
const API = window.location.port === "5000"
  ? window.location.origin
  : `${window.location.protocol}//${window.location.hostname}:5000`;
```

Khi truy cập qua IIS port 80 → API gọi đến `hostname:5000` (Flask).
Khi truy cập thẳng Flask port 5000 → dùng origin.

## UI / Style

- Logo: `<img src="images/logo.png">`
- Background: `url("images/background.jpg")` cover fixed
- Card: `background: #ffffff`, `color: #111928`
- Input: `--input-bg: #ffffff`, `--border: #1a56db` (xanh)
- Accent: `--accent: #1a56db` định nghĩa trong `:root`
- Tooltip "?" rules mật khẩu: CSS-only hover, màu accent

## Password validation client-side

```js
// Mirror backend _validate_password() — phải đồng bộ
const _WEAK = ["1234","12345","123456","abcd","password","qwerty",...];
function _hasSeq(s, min=4) { /* kiểm tra chuỗi liên tiếp */ }
function validatePw(pw, username, email, displayName) { /* trả về error string hoặc null */ }
```

Validate real-time sau khi nhập ≥ 8 ký tự.

## Quy tắc code
- Không dùng framework CSS/JS bên ngoài — CSS thuần + vanilla JS
- Responsive, gutter 16px trên mobile
- Hỗ trợ dark mode — nhưng card và input giữ màu trắng (không override theo dark mode)
- Không dùng emoji trong code trừ khi user yêu cầu

## Lỗi thường gặp
- **`--accent` undefined** → thêm vào `:root { --accent: #1a56db; }`
- **API gọi port 80 thay vì 5000** → kiểm tra logic `const API`
- **Font lỗi Vietnamese** → file phải UTF-8, không dùng PowerShell Set-Content để sửa
