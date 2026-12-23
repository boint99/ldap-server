<#
.SYNOPSIS
    Cai dat AD Password Reset lam Windows Service + cau hinh IIS Reverse Proxy
    Chay mot lan tren Windows Server 2016

.USAGE
    PowerShell -ExecutionPolicy Bypass -File install_service.ps1
#>

# Tu leo quyen Administrator neu chua co
$currentUser = [Security.Principal.WindowsIdentity]::GetCurrent()
$principal   = [Security.Principal.WindowsPrincipal]$currentUser
$isAdmin     = $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)

if (-not $isAdmin) {
    Write-Host "Can quyen Administrator - dang tu khoi dong lai..." -ForegroundColor Yellow
    Start-Process powershell.exe -ArgumentList "-ExecutionPolicy Bypass -File `"$PSCommandPath`"" -Verb RunAs
    exit
}

$ErrorActionPreference = "Stop"

# ==============================================================================
# CAU HINH DUONG DAN
# ==============================================================================
$BASE_DIR     = "C:\Project\ldap-server"
$APP_DIR      = "$BASE_DIR\ldap"
$SCRIPTS_DIR  = "$BASE_DIR\scripts"
$ENV_FILE     = "$BASE_DIR\.env"
$NSSM_EXE     = "C:\tools\nssm\win64\nssm.exe"
$SERVICE_NAME = "ADPasswordReset"
$IIS_SITE     = "ADPasswordReset"
$IIS_ROOT     = "C:\inetpub\pwreset"
$FLASK_PORT   = 5000
$LOG_DIR      = "$BASE_DIR\logs"

function Write-Step { param($m) Write-Host "`n[STEP] $m" -ForegroundColor Cyan }
function Write-Ok   { param($m) Write-Host "  [OK] $m"   -ForegroundColor Green }
function Write-Warn { param($m) Write-Host "  [!!] $m"   -ForegroundColor Yellow }
function Write-Fail { param($m) Write-Host " [ERR] $m"   -ForegroundColor Red }

# ==============================================================================
# BUOC 1 - Kiem tra dieu kien tien quyet
# ==============================================================================
Write-Step "BUOC 1 - Kiem tra dieu kien tien quyet"

# Python
try {
    $py = python --version 2>&1
    Write-Ok "Python: $py"
} catch {
    Write-Fail "Python chua cai hoac chua them vao PATH"
    exit 1
}

# waitress
python -c "import waitress" 2>&1 | Out-Null
if ($LASTEXITCODE -ne 0) {
    Write-Warn "waitress chua cai - dang cai..."
    pip install waitress
}
Write-Ok "waitress san sang"

# File .env
if (-not (Test-Path $ENV_FILE)) {
    Write-Fail "Khong tim thay .env tai: $ENV_FILE"
    Write-Fail "Tao file truoc: copy $BASE_DIR\.env.example $ENV_FILE"
    exit 1
}
Write-Ok "File .env ton tai"

# start.bat
if (-not (Test-Path "$SCRIPTS_DIR\start.bat")) {
    Write-Fail "Khong tim thay $SCRIPTS_DIR\start.bat"
    exit 1
}
Write-Ok "start.bat ton tai"

# ==============================================================================
# BUOC 2 - Doc .env va set System Environment Variables
# ==============================================================================
Write-Step "BUOC 2 - Set System Environment Variables tu .env"

Get-Content $ENV_FILE | ForEach-Object {
    $line = $_.Trim()
    if ($line -and ($line[0] -ne '#')) {
        $idx = $line.IndexOf('=')
        if ($idx -gt 0) {
            $key   = $line.Substring(0, $idx).Trim()
            $value = $line.Substring($idx + 1).Trim().Trim('"').Trim("'")
            [System.Environment]::SetEnvironmentVariable($key, $value, 'Machine')
            if ($key -match 'PASSWORD|SECRET') {
                Write-Ok "Set $key = ***"
            } else {
                Write-Ok "Set $key = $value"
            }
        }
    }
}

# ==============================================================================
# BUOC 3 - Cai NSSM Windows Service
# ==============================================================================
Write-Step "BUOC 3 - Cai Windows Service qua NSSM"

if (-not (Test-Path $NSSM_EXE)) {
    Write-Fail "NSSM khong tim thay tai: $NSSM_EXE"
    Write-Fail "Tai tu https://nssm.cc/download, giai nen vao C:\tools\nssm\"
    exit 1
}

# Xoa service cu neu co
$svc = Get-Service -Name $SERVICE_NAME -ErrorAction SilentlyContinue
if ($svc) {
    Write-Warn "Service da ton tai - xoa va cai lai..."
    Stop-Service -Name $SERVICE_NAME -Force -ErrorAction SilentlyContinue
    Start-Sleep -Seconds 2
    & $NSSM_EXE remove $SERVICE_NAME confirm
}

# Tao thu muc log
if (-not (Test-Path $LOG_DIR)) {
    New-Item -ItemType Directory -Path $LOG_DIR -Force | Out-Null
}

# Dang ky service moi
& $NSSM_EXE install $SERVICE_NAME "C:\Windows\System32\cmd.exe"
& $NSSM_EXE set $SERVICE_NAME AppParameters "/c `"$SCRIPTS_DIR\start.bat`""
& $NSSM_EXE set $SERVICE_NAME AppDirectory $APP_DIR
& $NSSM_EXE set $SERVICE_NAME DisplayName "AD Password Reset Service"
& $NSSM_EXE set $SERVICE_NAME Description "Self-service AD password reset - ACT Telecommunications"
& $NSSM_EXE set $SERVICE_NAME Start SERVICE_AUTO_START
& $NSSM_EXE set $SERVICE_NAME ObjectName LocalSystem
& $NSSM_EXE set $SERVICE_NAME AppStdout "$LOG_DIR\stdout.log"
& $NSSM_EXE set $SERVICE_NAME AppStderr "$LOG_DIR\stderr.log"
& $NSSM_EXE set $SERVICE_NAME AppRotateFiles 1
& $NSSM_EXE set $SERVICE_NAME AppRotateBytes 10485760

# Khoi dong service
Write-Warn "Dang khoi dong service..."
Start-Service -Name $SERVICE_NAME
Start-Sleep -Seconds 4

$svc = Get-Service -Name $SERVICE_NAME
if ($svc.Status -eq 'Running') {
    Write-Ok "Service dang chay"
} else {
    Write-Fail "Service khong khoi dong duoc - xem log tai $LOG_DIR"
    exit 1
}

# Kiem tra Flask
Start-Sleep -Seconds 2
try {
    $resp = Invoke-WebRequest -Uri "http://127.0.0.1:$FLASK_PORT/api/health" -UseBasicParsing -TimeoutSec 10
    Write-Ok "Flask phan hoi OK: $($resp.StatusCode)"
} catch {
    Write-Warn "Flask chua phan hoi - kiem tra sau: curl http://127.0.0.1:$FLASK_PORT/api/health"
}

# ==============================================================================
# BUOC 4 - Cau hinh IIS Reverse Proxy
# ==============================================================================
Write-Step "BUOC 4 - Cau hinh IIS Reverse Proxy"

# Bat IIS neu chua co
$iis = Get-WindowsFeature -Name Web-Server -ErrorAction SilentlyContinue
if ($iis -and (-not $iis.Installed)) {
    Write-Warn "IIS chua cai - dang cai..."
    Install-WindowsFeature -Name Web-Server, Web-CGI -IncludeManagementTools
    Write-Ok "Da cai IIS"
} else {
    Write-Ok "IIS da san sang"
}

# Import module WebAdministration
Import-Module WebAdministration -ErrorAction SilentlyContinue

# Kiem tra ARR
$arrCheck = Get-WebConfiguration "system.webServer/proxy" -PSPath "MACHINE/WEBROOT/APPHOST" -ErrorAction SilentlyContinue
if (-not $arrCheck) {
    Write-Warn "ARR chua cai - tai tu: https://www.iis.net/downloads/microsoft/application-request-routing"
    Write-Warn "Sau khi cai ARR xong, chay lai script nay."
    exit 1
}

# Bat proxy ARR
Set-WebConfiguration "system.webServer/proxy" -PSPath "MACHINE/WEBROOT/APPHOST" -Value @{enabled=$true} -ErrorAction SilentlyContinue
Write-Ok "ARR proxy da bat"

# Tao thu muc web root
if (-not (Test-Path $IIS_ROOT)) {
    New-Item -ItemType Directory -Path $IIS_ROOT -Force | Out-Null
}

# Xoa IIS site cu
$oldSite = Get-Website -Name $IIS_SITE -ErrorAction SilentlyContinue
if ($oldSite) {
    Remove-Website -Name $IIS_SITE
    Write-Warn "Da xoa site IIS cu: $IIS_SITE"
}

# Tao IIS site moi tren port 80
New-Website -Name $IIS_SITE -Port 80 -PhysicalPath $IIS_ROOT -Force | Out-Null
Write-Ok "Da tao IIS site: $IIS_SITE tren port 80"

# Viet web.config
$webCfg = '<?xml version="1.0" encoding="UTF-8"?>' + "`r`n"
$webCfg += '<configuration><system.webServer><rewrite><rules>' + "`r`n"
$webCfg += '  <rule name="Proxy to Flask" stopProcessing="true">' + "`r`n"
$webCfg += '    <match url="(.*)" />' + "`r`n"
$webCfg += "    <action type=`"Rewrite`" url=`"http://127.0.0.1:$FLASK_PORT/{R:1}`" />" + "`r`n"
$webCfg += '  </rule>' + "`r`n"
$webCfg += '</rules></rewrite>' + "`r`n"
$webCfg += '<httpErrors existingResponse="PassThrough" />' + "`r`n"
$webCfg += '</system.webServer></configuration>'

[System.IO.File]::WriteAllText("$IIS_ROOT\web.config", $webCfg, [System.Text.Encoding]::UTF8)
Write-Ok "Da tao web.config tai $IIS_ROOT"

iisreset /restart 2>&1 | Out-Null
Write-Ok "Da restart IIS"

# ==============================================================================
# BUOC 5 - Firewall
# ==============================================================================
Write-Step "BUOC 5 - Cau hinh Firewall"

$fw80 = Get-NetFirewallRule -DisplayName "AD PwReset HTTP" -ErrorAction SilentlyContinue
if (-not $fw80) {
    New-NetFirewallRule -DisplayName "AD PwReset HTTP" -Direction Inbound -Protocol TCP -LocalPort 80 -Action Allow | Out-Null
    Write-Ok "Mo port 80"
} else { Write-Ok "Port 80 da mo" }

$fw443 = Get-NetFirewallRule -DisplayName "AD PwReset HTTPS" -ErrorAction SilentlyContinue
if (-not $fw443) {
    New-NetFirewallRule -DisplayName "AD PwReset HTTPS" -Direction Inbound -Protocol TCP -LocalPort 443 -Action Allow | Out-Null
    Write-Ok "Mo port 443"
} else { Write-Ok "Port 443 da mo" }

$fw5k = Get-NetFirewallRule -DisplayName "Block Flask Direct" -ErrorAction SilentlyContinue
if (-not $fw5k) {
    New-NetFirewallRule -DisplayName "Block Flask Direct" -Direction Inbound -Protocol TCP -LocalPort $FLASK_PORT -Action Block | Out-Null
    Write-Ok "Chan port $FLASK_PORT tu ngoai"
} else { Write-Ok "Port $FLASK_PORT da chan" }

# ==============================================================================
# HOAN THANH
# ==============================================================================
Write-Host ""
Write-Host "============================================================" -ForegroundColor Green
Write-Host "  Cai dat hoan tat!" -ForegroundColor Green
Write-Host "============================================================" -ForegroundColor Green
Write-Host "  Truy cap:       http://<IP-Server>"        -ForegroundColor White
Write-Host "  Kiem tra Flask: curl http://127.0.0.1:$FLASK_PORT/api/health" -ForegroundColor White
Write-Host "  Xem log:        $LOG_DIR\"                  -ForegroundColor White
Write-Host "  Quan ly svc:    .\manage_service.ps1 status" -ForegroundColor White
Write-Host ""
Write-Host "  Tiep theo: Cai chung chi SSL va bind HTTPS vao IIS" -ForegroundColor Yellow
Write-Host ""
