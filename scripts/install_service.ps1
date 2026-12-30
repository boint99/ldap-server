<#
.SYNOPSIS
    Cai dat AD Password Reset lam Windows Service + cau hinh IIS Reverse Proxy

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
# CAU HINH - chinh lai neu can
# ==============================================================================
$BASE_DIR     = "C:\Project\ldap-server"       # Thu muc goc project
$SCRIPTS_DIR  = "$BASE_DIR\scripts"
$ENV_FILE     = "$BASE_DIR\.env"
$NSSM_EXE     = "C:\tools\nssm\win64\nssm.exe"
$SERVICE_NAME = "ADPasswordReset"
$IIS_SITE     = "ADPasswordReset"
$IIS_ROOT     = "C:\Project\pwreset"
$LOG_DIR      = "$BASE_DIR\logs"
$FLASK_PORT   = 5000
$HOST_SERVER  = "0.0.0.0"  # Thay bang IP Server hoac hostname cua server

# Python - duong dan chinh xac den python.exe thuc su
$PYTHON_EXE = "C:\Users\boint\AppData\Local\Programs\Python\Python314\python.exe"

function Write-Step { param($m) Write-Host "`n[STEP] $m" -ForegroundColor Cyan }
function Write-Ok   { param($m) Write-Host "  [OK] $m"   -ForegroundColor Green }
function Write-Warn { param($m) Write-Host "  [!!] $m"   -ForegroundColor Yellow }
function Write-Fail { param($m) Write-Host " [ERR] $m"   -ForegroundColor Red }

# ==============================================================================
# BUOC 1 - Kiem tra dieu kien tien quyet
# ==============================================================================
Write-Step "BUOC 1 - Kiem tra dieu kien tien quyet"

if (-not (Test-Path $PYTHON_EXE)) {
    Write-Fail "Khong tim thay Python tai: $PYTHON_EXE"
    Write-Fail "Cap nhat bien PYTHON_EXE trong script nay."
    exit 1
}
$pyVer = & $PYTHON_EXE --version 2>&1
Write-Ok "Python: $pyVer tai $PYTHON_EXE"

& $PYTHON_EXE -c "import uvicorn" 2>&1 | Out-Null
if ($LASTEXITCODE -ne 0) {
    Write-Warn "uvicorn chua cai - dang cai..."
    & $PYTHON_EXE -m pip install -r "$BASE_DIR\requirements.txt"
}
Write-Ok "uvicorn san sang"

& $PYTHON_EXE -c "import fastapi" 2>&1 | Out-Null
if ($LASTEXITCODE -ne 0) {
    Write-Warn "fastapi chua cai - dang cai..."
    & $PYTHON_EXE -m pip install -r "$BASE_DIR\requirements.txt"
}
Write-Ok "fastapi san sang"

if (-not (Test-Path $ENV_FILE)) {
    Write-Fail "Khong tim thay .env tai: $ENV_FILE"
    exit 1
}
Write-Ok "File .env ton tai"

if (-not (Test-Path $NSSM_EXE)) {
    Write-Fail "NSSM khong tim thay tai: $NSSM_EXE"
    Write-Fail "Tai tu https://nssm.cc/download, giai nen vao C:\tools\nssm\"
    exit 1
}
Write-Ok "NSSM ton tai"

# ==============================================================================
# BUOC 2 - Set System Environment Variables tu .env
# ==============================================================================
Write-Step "BUOC 2 - Set System Environment Variables"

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
Write-Step "BUOC 3 - Cai Windows Service"

$svc = Get-Service -Name $SERVICE_NAME -ErrorAction SilentlyContinue
if ($svc) {
    Write-Warn "Service da ton tai - xoa va cai lai..."
    Stop-Service -Name $SERVICE_NAME -Force -ErrorAction SilentlyContinue
    Start-Sleep -Seconds 2
    & $NSSM_EXE remove $SERVICE_NAME confirm
}

if (-not (Test-Path $LOG_DIR)) {
    New-Item -ItemType Directory -Path $LOG_DIR -Force | Out-Null
}

# Chay Python truc tiep voi uvicorn (ASGI). BAT BUOC 1 worker:
# otp_store/token_store la in-memory + chi 1 scheduler duy nhat.
& $NSSM_EXE install $SERVICE_NAME $PYTHON_EXE
& $NSSM_EXE set $SERVICE_NAME AppParameters "-m uvicorn src.app:app --host $HOST_SERVER --port $FLASK_PORT --workers 1"
& $NSSM_EXE set $SERVICE_NAME AppDirectory $BASE_DIR
& $NSSM_EXE set $SERVICE_NAME DisplayName "AD Password Reset Service"
& $NSSM_EXE set $SERVICE_NAME Description "Self-service AD password reset - ACT Telecommunications"
& $NSSM_EXE set $SERVICE_NAME Start SERVICE_AUTO_START
& $NSSM_EXE set $SERVICE_NAME ObjectName LocalSystem
& $NSSM_EXE set $SERVICE_NAME AppStdout "$LOG_DIR\stdout.log"
& $NSSM_EXE set $SERVICE_NAME AppStderr "$LOG_DIR\stderr.log"
& $NSSM_EXE set $SERVICE_NAME AppRotateFiles 1
& $NSSM_EXE set $SERVICE_NAME AppRotateBytes 10485760

# Inject bien moi truong tu .env vao service
$envLines = Get-Content $ENV_FILE | Where-Object { $_.Trim() -and $_.Trim()[0] -ne '#' }
& $NSSM_EXE set $SERVICE_NAME AppEnvironmentExtra ($envLines -join "`n")

Write-Ok "Da cau hinh NSSM"

Start-Service -Name $SERVICE_NAME
Start-Sleep -Seconds 4

$svc = Get-Service -Name $SERVICE_NAME
if ($svc.Status -eq 'Running') {
    Write-Ok "Service dang chay"
} else {
    Write-Fail "Service khong chay duoc - xem: $LOG_DIR\stderr.log"
    exit 1
}

try {
    $resp = Invoke-WebRequest -Uri "http://$HOST_SERVER:$FLASK_PORT/api/health" -UseBasicParsing -TimeoutSec 10
    Write-Ok "Backend phan hoi OK: $($resp.StatusCode)"
} catch {
    Write-Warn "Backend chua phan hoi - kiem tra sau: curl http://$HOST_SERVER:$FLASK_PORT/api/health"
}

# ==============================================================================
# BUOC 4 - IIS Reverse Proxy
# ==============================================================================
Write-Step "BUOC 4 - Cau hinh IIS Reverse Proxy"

$iis = Get-WindowsFeature -Name Web-Server -ErrorAction SilentlyContinue
if ($iis -and (-not $iis.Installed)) {
    Install-WindowsFeature -Name Web-Server, Web-CGI -IncludeManagementTools
    Write-Ok "Da cai IIS"
} else {
    Write-Ok "IIS da san sang"
}

Import-Module WebAdministration -ErrorAction SilentlyContinue

$arrCheck = Get-WebConfiguration "system.webServer/proxy" -PSPath "MACHINE/WEBROOT/APPHOST" -ErrorAction SilentlyContinue
if (-not $arrCheck) {
    Write-Warn "ARR chua cai - tai tu: https://www.iis.net/downloads/microsoft/application-request-routing"
    Write-Warn "Sau khi cai ARR xong, chay lai script nay."
    exit 1
}

Set-WebConfiguration "system.webServer/proxy" -PSPath "MACHINE/WEBROOT/APPHOST" -Value @{enabled=$true} -ErrorAction SilentlyContinue
Write-Ok "ARR proxy da bat"

if (-not (Test-Path $IIS_ROOT)) {
    New-Item -ItemType Directory -Path $IIS_ROOT -Force | Out-Null
}

$oldSite = Get-Website -Name $IIS_SITE -ErrorAction SilentlyContinue
if ($oldSite) { Remove-Website -Name $IIS_SITE }

New-Website -Name $IIS_SITE -Port 80 -PhysicalPath $IIS_ROOT -Force | Out-Null
Write-Ok "Da tao IIS site tren port 80"

$webCfg = '<?xml version="1.0" encoding="UTF-8"?>' + "`r`n"
$webCfg += '<configuration><system.webServer><rewrite><rules>' + "`r`n"
$webCfg += '  <rule name="Proxy to Flask" stopProcessing="true">' + "`r`n"
$webCfg += '    <match url="(.*)" />' + "`r`n"
$webCfg += "    <action type=`"Rewrite`" url=`"http://$HOST_SERVER:$FLASK_PORT/{R:1}`" />" + "`r`n"
$webCfg += '  </rule>' + "`r`n"
$webCfg += '</rules></rewrite><httpErrors existingResponse="PassThrough" /></system.webServer></configuration>'

[System.IO.File]::WriteAllText("$IIS_ROOT\web.config", $webCfg, [System.Text.Encoding]::UTF8)
Write-Ok "Da tao web.config"

iisreset /restart 2>&1 | Out-Null
Write-Ok "Da restart IIS"

# ==============================================================================
# BUOC 5 - Firewall
# ==============================================================================
Write-Step "BUOC 5 - Firewall"

if (-not (Get-NetFirewallRule -DisplayName "AD PwReset HTTP" -ErrorAction SilentlyContinue)) {
    New-NetFirewallRule -DisplayName "AD PwReset HTTP" -Direction Inbound -Protocol TCP -LocalPort 80 -Action Allow | Out-Null
    Write-Ok "Mo port 80"
} else { Write-Ok "Port 80 da mo" }

if (-not (Get-NetFirewallRule -DisplayName "AD PwReset HTTPS" -ErrorAction SilentlyContinue)) {
    New-NetFirewallRule -DisplayName "AD PwReset HTTPS" -Direction Inbound -Protocol TCP -LocalPort 443 -Action Allow | Out-Null
    Write-Ok "Mo port 443"
} else { Write-Ok "Port 443 da mo" }

if (-not (Get-NetFirewallRule -DisplayName "Block Flask Direct" -ErrorAction SilentlyContinue)) {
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
Write-Host "  Truy cap:        http://$HOST_SERVER"                        -ForegroundColor White
Write-Host "  Kiem tra API:    curl http://$HOST_SERVER:$FLASK_PORT/api/health" -ForegroundColor White
Write-Host "  Swagger docs:    http://$HOST_SERVER:$FLASK_PORT/docs"            -ForegroundColor White
Write-Host "  Xem log:         $LOG_DIR\"                                 -ForegroundColor White
Write-Host "  Quan ly service: .\manage_service.ps1 status"              -ForegroundColor White
Write-Host ""
Write-Host "  Tiep theo: Cai chung chi SSL va bind HTTPS vao IIS"        -ForegroundColor Yellow
Write-Host ""
