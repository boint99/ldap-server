# Hướng dẫn cài đặt Production — Windows Server 2016

## Tổng quan kiến trúc

```
[Trình duyệt người dùng]
        │ HTTPS :443
        ▼
  [IIS — Reverse Proxy]        ← Chứng chỉ SSL, bảo vệ port
        │ HTTP :5000 (nội bộ)
        ▼
  [Waitress — WSGI Server]     ← Thay thế Flask dev server
        │
        ▼
  [Flask app.py]
        │ LDAPS :636
        ▼
  [Active Directory DC]
```

---

## Bước 1 — Chuẩn bị môi trường

### 1.1 Cài Python

Tải Python 3.11+ từ https://python.org  
Khi cài chọn **"Add Python to PATH"** và **"Install for all users"**

Kiểm tra:
```cmd
python --version
pip --version
```

### 1.2 Clone source code

```cmd
cd C:\inetpub
git clone https://github.com/boint99/ldap-server.git
cd ldap-server
```

### 1.3 Cài thư viện

```cmd
cd C:\inetpub\ldap-server\ldap
pip install -r requirements.txt
pip install waitress
```

---

## Bước 2 — Cấu hình ứng dụng

### 2.1 Tạo file `.env`

> ⚠️ **Windows Explorer không cho đặt tên file bắt đầu bằng dấu `.`**  
> Dùng **Command Prompt** hoặc **PowerShell** thay thế:

**Cách 1 — Command Prompt (cmd):**
```cmd
copy C:\inetpub\ldap-server\.env.example C:\inetpub\ldap-server\.env
notepad C:\inetpub\ldap-server\.env
```

**Cách 2 — PowerShell:**
```powershell
Copy-Item "C:\inetpub\ldap-server\.env.example" "C:\inetpub\ldap-server\.env"
notepad "C:\inetpub\ldap-server\.env"
```

**Cách 3 — Tạo mới bằng Notepad:**
1. Mở Notepad
2. Dán nội dung cấu hình vào
3. **File → Save As**
4. Chọn thư mục `C:\inetpub\ldap-server\`
5. Đặt tên: **`.env`** (có dấu chấm ở đầu)
6. Mục **Save as type**: chọn **All Files (\*.\*)**
7. Nhấn Save

Chỉnh sửa các giá trị sau (quan trọng cho production):

```env
LDAP_SERVER=ldaps://192.168.1.231
LDAP_PORT=636
LDAP_USE_SSL=true
LDAP_VERIFY_CERT=false          # Đổi thành true nếu có cert hợp lệ
LDAP_BASE_DN=DC=student,DC=local
LDAP_ADMIN_DN=administrator@student.local
LDAP_ADMIN_PASSWORD=Mat_Khau_Manh_O_Day!

SECRET_KEY=Thay_Bang_Chuoi_Ngau_Nhien_32_Ky_Tu_Tro_Len!
FLASK_DEBUG=false               # QUAN TRỌNG: false trên production
FLASK_HOST=127.0.0.1            # Chỉ lắng nghe nội bộ, IIS sẽ làm proxy
FLASK_PORT=5000
ALLOWED_IPS=                    # Để trống hoặc giới hạn IP helpdesk

SMTP_HOST=mail.company.vn
SMTP_PORT=465
SMTP_USER=noreply@company.vn
SMTP_PASSWORD=Mat_Khau_SMTP
SMTP_FROM=noreply@company.vn
SMTP_USE_SSL=true
```

### 2.2 Sinh SECRET_KEY ngẫu nhiên

```cmd
python -c "import secrets; print(secrets.token_hex(32))"
```

Dán kết quả vào `SECRET_KEY=` trong `.env`

### 2.3 Kiểm tra kết nối AD

```cmd
cd C:\inetpub\ldap-server\ldap
python test_connection.py
```

---

## Bước 3 — Chạy như Windows Service (dùng NSSM)

### 3.1 Tải NSSM

Tải từ https://nssm.cc/download → giải nén vào `C:\tools\nssm\`

### 3.2 Tạo file khởi động

Tạo file `C:\inetpub\ldap-server\start.bat`:

```bat
@echo off
cd /d C:\inetpub\ldap-server\ldap
python -m waitress --host=127.0.0.1 --port=5000 --threads=4 app:app
```

### 3.3 Đăng ký Service

Mở **Command Prompt** với quyền **Administrator**:

```cmd
C:\tools\nssm\win64\nssm.exe install ADPasswordReset
```

Trong cửa sổ NSSM hiện ra, điền:

| Tab | Trường | Giá trị |
|---|---|---|
| Application | Path | `C:\Windows\System32\cmd.exe` |
| Application | Arguments | `/c C:\inetpub\ldap-server\start.bat` |
| Application | Startup directory | `C:\inetpub\ldap-server\ldap` |
| Details | Display name | `AD Password Reset Service` |
| Details | Description | `Self-service AD password reset tool` |
| Log on | Log on as | `Local System` hoặc tài khoản service riêng |

Hoặc dùng lệnh (không cần GUI):

```cmd
C:\tools\nssm\win64\nssm.exe install ADPasswordReset "C:\inetpub\ldap-server\start.bat"
C:\tools\nssm\win64\nssm.exe set ADPasswordReset AppDirectory C:\inetpub\ldap-server\ldap
C:\tools\nssm\win64\nssm.exe set ADPasswordReset DisplayName "AD Password Reset Service"
C:\tools\nssm\win64\nssm.exe set ADPasswordReset Start SERVICE_AUTO_START
```

### 3.4 Khởi động Service

```cmd
net start ADPasswordReset
```

Kiểm tra:
```cmd
sc query ADPasswordReset
curl http://127.0.0.1:5000/api/health
```

---

## Bước 4 — Cài IIS làm Reverse Proxy (HTTPS)

### 4.1 Bật tính năng IIS

Mở **Server Manager → Add Roles and Features**:
- ✅ Web Server (IIS)
- ✅ Application Development → CGI

Hoặc PowerShell:
```powershell
Install-WindowsFeature -Name Web-Server, Web-CGI -IncludeManagementTools
```

### 4.2 Cài Application Request Routing (ARR)

Tải và cài từ: https://www.iis.net/downloads/microsoft/application-request-routing

Sau khi cài, bật proxy trong IIS Manager:
- Mở **IIS Manager** → chọn **Server node** → **Application Request Routing Cache**
- Click **Server Proxy Settings** → tích **Enable proxy** → Apply

### 4.3 Tạo Website trong IIS

```powershell
# Tạo thư mục web root
New-Item -ItemType Directory -Path "C:\inetpub\pwreset" -Force

# Tạo site
New-WebSite -Name "ADPasswordReset" -Port 80 -PhysicalPath "C:\inetpub\pwreset" -Force
```

### 4.4 Cấu hình web.config (Reverse Proxy)

Tạo file `C:\inetpub\pwreset\web.config`:

```xml
<?xml version="1.0" encoding="UTF-8"?>
<configuration>
  <system.webServer>
    <rewrite>
      <rules>
        <rule name="Proxy to Flask" stopProcessing="true">
          <match url="(.*)" />
          <action type="Rewrite" url="http://127.0.0.1:5000/{R:1}" />
        </rule>
      </rules>
    </rewrite>
    <security>
      <requestFiltering>
        <requestLimits maxAllowedContentLength="1048576" />
      </requestFiltering>
    </security>
  </system.webServer>
</configuration>
```

### 4.5 Cài chứng chỉ SSL và bật HTTPS

**Nếu có chứng chỉ từ CA nội bộ:**
```powershell
# Import cert vào store
Import-PfxCertificate -FilePath "C:\cert\company.pfx" `
    -CertStoreLocation "Cert:\LocalMachine\My" `
    -Password (ConvertTo-SecureString "pass" -AsPlainText -Force)
```

**Nếu dùng chứng chỉ tự ký (test nội bộ):**
```powershell
$cert = New-SelfSignedCertificate `
    -DnsName "pwreset.company.local" `
    -CertStoreLocation "Cert:\LocalMachine\My"
```

**Thêm HTTPS binding trong IIS:**
```powershell
New-WebBinding -Name "ADPasswordReset" -Protocol "https" -Port 443 `
    -SslFlags 0 -CertificateThumbprint $cert.Thumbprint `
    -CertStoreLocation "Cert:\LocalMachine\My"
```

**Chuyển hướng HTTP → HTTPS** (thêm vào `web.config`):
```xml
<rule name="HTTP to HTTPS" stopProcessing="true">
  <match url="(.*)" />
  <conditions>
    <add input="{HTTPS}" pattern="^OFF$" />
  </conditions>
  <action type="Redirect" url="https://{HTTP_HOST}/{R:1}" redirectType="Permanent" />
</rule>
```

---

## Bước 5 — Firewall

```powershell
# Mở HTTPS cho người dùng
New-NetFirewallRule -DisplayName "AD Password Reset HTTPS" `
    -Direction Inbound -Protocol TCP -LocalPort 443 -Action Allow

# Chặn port 5000 từ bên ngoài (Flask chỉ nội bộ)
New-NetFirewallRule -DisplayName "Block Flask Direct" `
    -Direction Inbound -Protocol TCP -LocalPort 5000 `
    -RemoteAddress Any -Action Block
```

---

## Bước 6 — Kiểm tra cuối

```cmd
:: Kiểm tra Service đang chạy
sc query ADPasswordReset

:: Kiểm tra Flask phản hồi
curl http://127.0.0.1:5000/api/health

:: Kiểm tra IIS proxy
curl https://pwreset.company.local/api/health -k
```

Mở trình duyệt: `https://pwreset.company.local`

---

## Quản lý Service

```cmd
:: Khởi động
net start ADPasswordReset

:: Dừng
net stop ADPasswordReset

:: Khởi động lại
net stop ADPasswordReset && net start ADPasswordReset

:: Xem log
C:\tools\nssm\win64\nssm.exe edit ADPasswordReset
```

---

## Checklist trước khi Go-live

- [ ] `FLASK_DEBUG=false` trong `.env`
- [ ] `SECRET_KEY` ngẫu nhiên ≥ 32 ký tự
- [ ] `LDAP_VERIFY_CERT=true` nếu có cert hợp lệ
- [ ] Port 5000 bị chặn từ ngoài (chỉ IIS truy cập nội bộ)
- [ ] HTTPS hoạt động với chứng chỉ hợp lệ
- [ ] Service tự khởi động sau khi reboot (`SERVICE_AUTO_START`)
- [ ] Test gửi OTP thật trước khi thông báo người dùng
- [ ] Giới hạn `ALLOWED_IPS` nếu chỉ dùng trong mạng nội bộ
