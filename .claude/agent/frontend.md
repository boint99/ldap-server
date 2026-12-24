# Frontend Agent — AD Password Reset

## Nhiệm vụ

Build và debug `frontend/index.html` — giao diện reset password đơn file, không build step.

## Yêu cầu UI

- Form: `username` (text), `new_password` (password), `confirm_password` (password)
- Password strength meter (4 mức: yếu → mạnh)
- Real-time confirm password match
- Toggle show/hide password
- Debounce lookup user (GET `/api/check-user`) khi nhập username, hiện displayName nếu tìm thấy
- Gọi POST `/api/reset-password` khi submit
- Hiển thị thành công (xanh) / lỗi (đỏ) rõ ràng

## Quy tắc

- Không dùng framework CSS/JS bên ngoài — CSS thuần + vanilla JS
- API base URL đặt ở đầu script: `const API_BASE = "http://localhost:5000"`
- Responsive, gutter 16px trên mobile
- Hỗ trợ dark mode qua `prefers-color-scheme`

## Mở file

Mở thẳng `frontend/index.html` trên browser — không cần web server.
Nếu backend chạy khác port, sửa `API_BASE` trong script.
