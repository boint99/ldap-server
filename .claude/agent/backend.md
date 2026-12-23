# Backend Agent — AD Password Reset

## Nhiệm vụ
Build và debug Flask API tại `backend/app.py` và `backend/config.py`.

## Stack
- **Python 3.11+** | **Flask 3.x** | **ldap3 2.9.x**
- Cấu hình qua `.env` (đọc bởi `python-dotenv`)

## Điểm quan trọng khi làm việc với AD + ldap3

1. **Bắt buộc LDAPS** — AD từ chối `unicodePwd` modify qua plain LDAP (port 389).
   Luôn dùng `ldaps://` (port 636) hoặc `STARTTLS`.

2. **Encoding password**:
   ```python
   unicode_pass = f'"{new_password}"'.encode("utf-16-le")
   conn.modify(user_dn, {"unicodePwd": [(MODIFY_REPLACE, [unicode_pass])]})
   ```
   Dấu ngoặc kép bên trong chuỗi là bắt buộc — thiếu là lỗi ngay.

3. **Đọc kết quả**: Sau mỗi `conn.modify()`, kiểm tra `conn.result["description"]`
   để xác định lỗi cụ thể (constraintViolation, insufficientAccessRights...).

4. **Không log password** — chỉ log username, timestamp, IP.

## Cách chạy local
```bash
cd backend
pip install -r requirements.txt
cp ../.env.example ../.env   # điền thông tin thật vào .env
python app.py
```

## Test nhanh
```bash
curl -X POST http://localhost:5000/api/reset-password \
  -H "Content-Type: application/json" \
  -d '{"username":"test.user","new_password":"P@ssw0rd123!"}'
```
