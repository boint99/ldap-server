<#
.SYNOPSIS
    Cài đặt AD Password Reset làm Windows Service + cấu hình IIS Reverse Proxy
    Chạy một lần trên Windows Server 2016

.USAGE
    PowerShell -ExecutionPolicy Bypass -File install_service.ps1
#>

# Tự leo quyền Administrator nếu chưa có
if (-not ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]"Administrator")) {
    Write-Host "Yeu cau quyen Administrator — dang tu khoi dong lai voi quyen cao hon..." -ForegroundColor Yellow
    Start-Process powershell.exe -ArgumentList "-ExecutionPolicy Bypass -File `"$PSCommandPath`" $args" -Verb RunAs
    exit
}

$ErrorActionPreference = "Stop"

# ── Cấu hình đường dẫn ────────────────────────────────────────────────────────
$BASE_DIR    = "C:\inetpub\ldap-server"
$APP_DIR     = "$BASE_DIR\ldap"
$SCRIPTS_DIR = "$BASE_DIR\scripts"
$ENV_FILE    = "$BASE_DIR\.env"
$NSSM_DIR    = "C:\tools\nssm\win64"
$NSSM_EXE   = "$NSSM_DIR\nssm.exe"
$SERVICE_NAME = "ADPasswordReset"
$IIS_SITE_NAME = "ADPasswordReset"
$IIS_WEBROOT   = "C:\inetpub\pwreset"
$FLASK_PORT    = 5000

# ── Màu sắc output ────────────────────────────────────────────────────────────
function Write-Step  { param($msg) Write-Host "`n[STEP] $msg" -ForegroundColor Cyan }
function Write-Ok    { param($msg) Write-Host "  [OK] $msg"   -ForegroundColor Green }
function Write-Warn  { param($msg) Write-Host "  [!!] $msg"   -ForegroundColor Yellow }
function Write-Fail  { param($msg) Write-Host " [ERR] $msg"   -ForegroundColor Red }

# ══════════════════════════════════════════════════════════════════════════════
# BƯỚC 1 — Kiểm tra điều kiện tiên quyết
# ══════════════════════════════════════════════════════════════════════════════
Write-Step "Kiểm tra điều kiện tiên quyết"

# Python
try {
    $pyVersion = python --version 2>&1
    Write-Ok "Python: $pyVersion"
} catch {
    Write-Fail "Python chưa được cài hoặc chưa thêm vào PATH"
    exit 1
}

# waitress
$waitressCheck = python -c "import waitress; print(waitress.__version__)" 2>&1
if ($LASTEXITCODE -ne 0) {
    Write-Warn "waitress chưa cài — đang cài..."
    pip install waitress
    Write-Ok "Đã cài waitress"
} else {
    Write-Ok "waitress: $waitressCheck"
}

# File .env
if (-not (Test-Path $ENV_FILE)) {
    Write-Fail "Không tìm thấy .env tại $ENV_FILE"
    Write-Fail "Tạo file trước: copy $BASE_DIR\.env.example $ENV_FILE"
    exit 1
}
Write-Ok "File .env tồn tại"

# File start.bat
if (-not (Test-Path "$SCRIPTS_DIR\start.bat")) {
    Write-Fail "Không tìm thấy $SCRIPTS_DIR\start.bat"
    exit 1
}
Write-Ok "start.bat tồn tại"

# ══════════════════════════════════════════════════════════════════════════════
# BƯỚC 2 — Đọc .env và set System Environment Variables (toàn máy)
# ══════════════════════════════════════════════════════════════════════════════
Write-Step "Đọc .env và set System Environment Variables"

$envVars = @{}
Get-Content $ENV_FILE | ForEach-Object {
    $line = $_.Trim()
    if ($line -and -not $line.StartsWith("#")) {
        $idx = $line.IndexOf("=")
        if ($idx -gt 0) {
            $key   = $line.Substring(0, $idx).Trim()
            $value = $line.Substring($idx + 1).Trim()
            # Bỏ dấu nháy bao quanh nếu có
            $value = $value -replace '^[''"]|[''"]$', ''
            $envVars[$key] = $value
        }
    }
}

foreach ($kv in $envVars.GetEnumerator()) {
    [System.Environment]::SetEnvironmentVariable($kv.Key, $kv.Value, "Machine")
    Write-Ok "Set $($kv.Key) = $(if ($kv.Key -match 'PASSWORD|SECRET') { '***' } else { $kv.Value })"
}

# ══════════════════════════════════════════════════════════════════════════════
# BƯỚC 3 — Cài NSSM Windows Service
# ══════════════════════════════════════════════════════════════════════════════
Write-Step "Cài đặt Windows Service qua NSSM"

if (-not (Test-Path $NSSM_EXE)) {
    Write-Warn "NSSM không tìm thấy tại $NSSM_EXE"
    Write-Warn "Tải NSSM từ https://nssm.cc/download, giải nén vào $NSSM_DIR"
    Write-Warn "Sau đó chạy lại script này"
    exit 1
}

# Dừng + xóa service cũ nếu tồn tại
$svcExists = Get-Service -Name $SERVICE_NAME -ErrorAction SilentlyContinue
if ($svcExists) {
    Write-Warn "Service $SERVICE_NAME đã tồn tại — xóa và cài lại"
    Stop-Service -Name $SERVICE_NAME -Force -ErrorAction SilentlyContinue
    Start-Sleep -Seconds 2
    & $NSSM_EXE remove $SERVICE_NAME confirm
}

# Đăng ký service mới
& $NSSM_EXE install $SERVICE_NAME "C:\Windows\System32\cmd.exe"
& $NSSM_EXE set $SERVICE_NAME AppParameters "/c `"$SCRIPTS_DIR\start.bat`""
& $NSSM_EXE set $SERVICE_NAME AppDirectory $APP_DIR
& $NSSM_EXE set $SERVICE_NAME DisplayName "AD Password Reset Service"
& $NSSM_EXE set $SERVICE_NAME Description "Self-service AD password reset - ACT Telecommunications"
& $NSSM_EXE set $SERVICE_NAME Start SERVICE_AUTO_START
& $NSSM_EXE set $SERVICE_NAME ObjectName LocalSystem

# Log file
$logDir = "$BASE_DIR\logs"
if (-not (Test-Path $logDir)) { New-Item -ItemType Directory -Path $logDir -Force | Out-Null }
& $NSSM_EXE set $SERVICE_NAME AppStdout "$logDir\service_stdout.log"
& $NSSM_EXE set $SERVICE_NAME AppStderr "$logDir\service_stderr.log"
& $NSSM_EXE set $SERVICE_NAME AppRotateFiles 1
& $NSSM_EXE set $SERVICE_NAME AppRotateBytes 10485760

# Khởi động service
Start-Service -Name $SERVICE_NAME
Start-Sleep -Seconds 3

$svc = Get-Service -Name $SERVICE_NAME
if ($svc.Status -eq "Running") {
    Write-Ok "Service $SERVICE_NAME đang chạy"
} else {
    Write-Fail "Service không khởi động được — xem log tại $logDir"
    exit 1
}

# Kiểm tra Flask phản hồi
Start-Sleep -Seconds 2
try {
    $resp = Invoke-WebRequest -Uri "http://127.0.0.1:$FLASK_PORT/api/health" -UseBasicParsing -TimeoutSec 10
    Write-Ok "Flask phản hồi: $($resp.StatusCode) — $($resp.Content)"
} catch {
    Write-Warn "Flask chưa phản hồi (có thể đang khởi động) — kiểm tra sau: curl http://127.0.0.1:$FLASK_PORT/api/health"
}

# ══════════════════════════════════════════════════════════════════════════════
# BƯỚC 4 — Cài IIS + ARR + Reverse Proxy
# ══════════════════════════════════════════════════════════════════════════════
Write-Step "Cài đặt IIS và cấu hình Reverse Proxy"

# Bật IIS nếu chưa có
$iisFeature = Get-WindowsFeature -Name Web-Server
if (-not $iisFeature.Installed) {
    Write-Warn "IIS chưa được cài — đang cài..."
    Install-WindowsFeature -Name Web-Server, Web-CGI, Web-Url-Auth -IncludeManagementTools
    Write-Ok "Đã cài IIS"
} else {
    Write-Ok "IIS đã được cài"
}

# Kiểm tra ARR (Application Request Routing)
$arrCheck = Get-WebConfiguration "system.webServer/proxy" -PSPath "MACHINE/WEBROOT/APPHOST" -ErrorAction SilentlyContinue
if (-not $arrCheck) {
    Write-Warn "ARR (Application Request Routing) chưa được cài."
    Write-Warn "Tải và cài từ: https://www.iis.net/downloads/microsoft/application-request-routing"
    Write-Warn "Sau đó chạy lại script này."
    exit 1
}

# Bật proxy trong ARR
Set-WebConfiguration "system.webServer/proxy" -PSPath "MACHINE/WEBROOT/APPHOST" `
    -Value @{enabled=$true} -ErrorAction SilentlyContinue
Write-Ok "Đã bật ARR proxy"

# Tạo thư mục web root IIS
if (-not (Test-Path $IIS_WEBROOT)) {
    New-Item -ItemType Directory -Path $IIS_WEBROOT -Force | Out-Null
}

# Xóa site cũ nếu tồn tại
Import-Module WebAdministration -ErrorAction SilentlyContinue
$existingSite = Get-Website -Name $IIS_SITE_NAME -ErrorAction SilentlyContinue
if ($existingSite) {
    Remove-Website -Name $IIS_SITE_NAME
    Write-Warn "Đã xóa site IIS cũ: $IIS_SITE_NAME"
}

# Tạo site mới
New-Website -Name $IIS_SITE_NAME -Port 80 -PhysicalPath $IIS_WEBROOT -Force | Out-Null
Write-Ok "Đã tạo IIS site: $IIS_SITE_NAME trên port 80"

# Viết web.config reverse proxy
$webConfig = @"
<?xml version="1.0" encoding="UTF-8"?>
<configuration>
  <system.webServer>
    <rewrite>
      <rules>
        <rule name="HTTP to HTTPS" stopProcessing="true">
          <match url="(.*)" />
          <conditions>
            <add input="{HTTPS}" pattern="^OFF$" />
          </conditions>
          <action type="Redirect" url="https://{HTTP_HOST}/{R:1}" redirectType="Permanent" />
        </rule>
        <rule name="Proxy to Flask" stopProcessing="true">
          <match url="(.*)" />
          <action type="Rewrite" url="http://127.0.0.1:$FLASK_PORT/{R:1}" />
        </rule>
      </rules>
    </rewrite>
    <security>
      <requestFiltering>
        <requestLimits maxAllowedContentLength="1048576" />
      </requestFiltering>
    </security>
    <httpErrors existingResponse="PassThrough" />
  </system.webServer>
</configuration>
"@

$webConfig | Out-File -FilePath "$IIS_WEBROOT\web.config" -Encoding UTF8
Write-Ok "Đã tạo web.config tại $IIS_WEBROOT"

# Khởi động lại IIS
iisreset /restart | Out-Null
Write-Ok "Đã restart IIS"

# ══════════════════════════════════════════════════════════════════════════════
# BƯỚC 5 — Cấu hình Firewall
# ══════════════════════════════════════════════════════════════════════════════
Write-Step "Cấu hình Windows Firewall"

# Mở port 80 HTTP
$rule80 = Get-NetFirewallRule -DisplayName "AD Password Reset HTTP" -ErrorAction SilentlyContinue
if (-not $rule80) {
    New-NetFirewallRule -DisplayName "AD Password Reset HTTP" `
        -Direction Inbound -Protocol TCP -LocalPort 80 -Action Allow | Out-Null
    Write-Ok "Đã mở firewall port 80 (HTTP)"
} else {
    Write-Ok "Firewall port 80 đã mở"
}

# Mở port 443 HTTPS
$rule443 = Get-NetFirewallRule -DisplayName "AD Password Reset HTTPS" -ErrorAction SilentlyContinue
if (-not $rule443) {
    New-NetFirewallRule -DisplayName "AD Password Reset HTTPS" `
        -Direction Inbound -Protocol TCP -LocalPort 443 -Action Allow | Out-Null
    Write-Ok "Đã mở firewall port 443 (HTTPS)"
} else {
    Write-Ok "Firewall port 443 đã mở"
}

# Chặn truy cập trực tiếp vào Flask từ bên ngoài
$rule5000 = Get-NetFirewallRule -DisplayName "Block Flask Direct" -ErrorAction SilentlyContinue
if (-not $rule5000) {
    New-NetFirewallRule -DisplayName "Block Flask Direct" `
        -Direction Inbound -Protocol TCP -LocalPort $FLASK_PORT `
        -RemoteAddress Any -Action Block | Out-Null
    Write-Ok "Đã chặn truy cập trực tiếp port $FLASK_PORT từ ngoài"
} else {
    Write-Ok "Đã có rule chặn port $FLASK_PORT"
}

# ══════════════════════════════════════════════════════════════════════════════
# HOÀN THÀNH
# ══════════════════════════════════════════════════════════════════════════════
Write-Host ""
Write-Host "════════════════════════════════════════════════════" -ForegroundColor Green
Write-Host "  Cài đặt hoàn tất!" -ForegroundColor Green
Write-Host "════════════════════════════════════════════════════" -ForegroundColor Green
Write-Host ""
Write-Host "  Truy cập thử:   http://<IP-Server>" -ForegroundColor White
Write-Host "  Kiểm tra Flask: curl http://127.0.0.1:$FLASK_PORT/api/health" -ForegroundColor White
Write-Host "  Xem log:        $logDir\" -ForegroundColor White
Write-Host "  Quản lý svc:    sc query $SERVICE_NAME" -ForegroundColor White
Write-Host ""
Write-Host "  Tiếp theo: Cài chứng chỉ SSL và bind HTTPS vào IIS" -ForegroundColor Yellow
Write-Host "  Xem hướng dẫn: DEPLOY.md > Bước 4.5" -ForegroundColor Yellow
Write-Host ""
