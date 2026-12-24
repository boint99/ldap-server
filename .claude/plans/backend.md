# Backend Agent — AD Password Reset

## Nhiệm vụ
Build và debug Flask API tại `app.py`, `config.py`, `otp_store.py`, `mailer.py`.
**Lưu ý:** Tất cả file nằm ở root project (không còn subfolder `ldap/` hay `backend/`).

## Stack
- **Python 3.14** (path thực tế: `C:\Users\boint\AppData\Local\Programs\Python\Python314\python.exe`)
- **Flask 3.x** | **ldap3** | **waitress** (production WSGI)
- Cấu hình qua `.env` tại root project

## Cách chạy local
```bash
cd C:\Project\ldap-server
python app.py
# Hoặc production:
python -m waitress --host=0.0.0.0 --port=5000 --threads=4 app:app
```

## Điểm quan trọng

### LDAP reset password
```python
unicode_pass = f'"{new_password}"'.encode("utf-16-le")
conn.modify(user_dn, {"unicodePwd": [(MODIFY_REPLACE, [unicode_pass])]})
```

### OTP — 2 hàm phân biệt
```python
otp_store.check(username, otp)   # check KHÔNG xóa → endpoint /api/verify-otp
otp_store.verify(username, otp)  # check VÀ xóa   → endpoint /api/reset-password
```

### Import path
```python
import otp_store       # local import — không phải ldap.otp_store
import mailer
from config import AppConfig, LDAPConfig
```

### Startup check
`_check_ldap_on_startup()` chạy trước khi Flask serve — kiểm tra LDAPS, thoát nếu fail.
Chỉ chạy khi `python app.py` (không chạy khi waitress import `app:app`).

## Lỗi hay gặp
- **ModuleNotFoundError**: Chạy sai Python. Dùng full path python.exe
- **Font lỗi Vietnamese**: Không dùng PowerShell `Set-Content` — dùng Python `open(encoding='utf-8')` hoặc Write tool
- **Service PAUSED**: Python crash do thiếu package hoặc LDAP fail

## Test endpoint
```bash
curl http://127.0.0.1:5000/api/health
curl "http://127.0.0.1:5000/api/check-user?username=boint"
curl -X POST http://127.0.0.1:5000/api/send-otp -H "Content-Type: application/json" -d '{"username":"boint"}'
```
