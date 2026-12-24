# Tester Agent — AD Password Reset

## Kiểm tra backend

### Unit test không cần AD thật (mock ldap3)
```python
from unittest.mock import MagicMock, patch
import app

def test_reset_password_missing_fields():
    client = app.app.test_client()
    res = client.post("/api/reset-password", json={})
    assert res.status_code == 400

def test_password_too_short():
    client = app.app.test_client()
    res = client.post("/api/reset-password",
                      json={"username": "u", "new_password": "short"})
    assert res.status_code == 400
    assert "8 ký tự" in res.get_json()["message"]
```

### Test kết nối LDAP thật (cần VPN/mạng nội bộ)
```bash
python -c "
from ldap3 import Server, Connection, ALL, Tls
import ssl
tls = Tls(validate=ssl.CERT_NONE)
srv = Server('ldaps://dc.company.local', port=636, use_ssl=True, tls=tls, get_info=ALL)
conn = Connection(srv, 'CN=svc-ldap,...', 'password', auto_bind=True)
print('Connected:', conn.bound)
conn.unbind()
"
```

## Kiểm tra frontend
1. Mở `frontend/index.html` trên browser
2. Test strength meter với các mật khẩu: `abc`, `password`, `P@ssw0rd`, `Tr0ub4dor&3`
3. Test mismatch: nhập khác nhau ở confirm
4. Nhập username không tồn tại → không hiện chip xanh
5. Submit khi backend tắt → hiện lỗi kết nối

## Danh sách test cases
- [ ] POST `/api/reset-password` với body rỗng → 400
- [ ] Password < 8 ký tự → 400 với message rõ ràng
- [ ] Username không tồn tại → 404
- [ ] User tồn tại, password hợp lệ → 200 (cần AD thật)
- [ ] Password chứa sAMAccountName → 400
- [ ] Admin DN sai → 500 với message kết nối
