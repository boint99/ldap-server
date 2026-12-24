# Security Reviewer Agent — AD Password Reset

## Danh sách kiểm tra bảo mật

### Credential & Secret
- [ ] `.env` có trong `.gitignore` và không bao giờ được commit
- [ ] `LDAP_ADMIN_PASSWORD` không xuất hiện trong log hay response
- [ ] `SECRET_KEY` ngẫu nhiên đủ mạnh (≥ 32 ký tự) trên production

### Transport
- [ ] Luôn dùng LDAPS (port 636) — không bao giờ plain LDAP trên production
- [ ] API backend chỉ expose qua HTTPS (nginx/reverse proxy) trên production
- [ ] `LDAP_VERIFY_CERT=true` trên production

### Input validation
- [ ] `sAMAccountName` được escape trước khi đưa vào LDAP filter (xem `_find_user()`)
  — hiện tại dùng regex `[\\*()\x00/]` strip, cần đủ dùng cho sAMAccountName hợp lệ
- [ ] Password validate cả phía client lẫn server
- [ ] Không log nội dung password

### Access control
- [ ] `ALLOWED_IPS` cấu hình đúng — chỉ cho phép máy helpdesk/admin
- [ ] Xem xét thêm auth layer trước form (Basic Auth, SSO) để tránh truy cập ngoài ý muốn
- [ ] Rate limiting: cân nhắc thêm `flask-limiter` để chặn brute force

### Logging & Audit
- [ ] Mọi reset action được log với: username, timestamp, IP nguồn
- [ ] Log thất bại cũng quan trọng như log thành công
- [ ] Log được lưu ở nơi không xóa được tùy tiện (file/SIEM)

### Phụ thuộc
- [ ] Chạy `pip audit` định kỳ để kiểm tra CVE trong ldap3, flask, flask-cors
