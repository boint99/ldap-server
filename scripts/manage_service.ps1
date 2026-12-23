<#
.SYNOPSIS
    Quản lý AD Password Reset Service: start | stop | restart | status | logs

.USAGE
    PowerShell -ExecutionPolicy Bypass -File manage_service.ps1 restart
    PowerShell -ExecutionPolicy Bypass -File manage_service.ps1 logs
#>

# Tự leo quyền Administrator nếu chưa có (cần cho start/stop/restart)
if (-not ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]"Administrator")) {
    Write-Host "Yeu cau quyen Administrator — dang tu khoi dong lai voi quyen cao hon..." -ForegroundColor Yellow
    Start-Process powershell.exe -ArgumentList "-ExecutionPolicy Bypass -File `"$PSCommandPath`" $args" -Verb RunAs
    exit
}

$SERVICE_NAME = "ADPasswordReset"
$LOG_DIR      = "C:\inetpub\ldap-server\logs"
$FLASK_PORT   = 5000
$Action       = if ($args[0]) { $args[0].ToLower() } else { "status" }

function Show-Status {
    $svc = Get-Service -Name $SERVICE_NAME -ErrorAction SilentlyContinue
    if (-not $svc) {
        Write-Host "[!!] Service '$SERVICE_NAME' chưa được cài." -ForegroundColor Yellow
        Write-Host "     Chạy install_service.ps1 để cài đặt." -ForegroundColor Yellow
        return
    }
    $color = if ($svc.Status -eq "Running") { "Green" } else { "Red" }
    Write-Host ""
    Write-Host "  Service : $SERVICE_NAME" -ForegroundColor White
    Write-Host "  Trạng thái: $($svc.Status)" -ForegroundColor $color
    Write-Host "  StartType : $($svc.StartType)" -ForegroundColor White

    # Kiểm tra Flask
    try {
        $resp = Invoke-WebRequest -Uri "http://127.0.0.1:$FLASK_PORT/api/health" `
                    -UseBasicParsing -TimeoutSec 5
        $json = $resp.Content | ConvertFrom-Json
        Write-Host "  Flask API : OK — $($json.timestamp)" -ForegroundColor Green
    } catch {
        Write-Host "  Flask API : Không phản hồi" -ForegroundColor Red
    }
    Write-Host ""
}

switch ($Action) {
    "start" {
        Write-Host "Đang khởi động $SERVICE_NAME..." -ForegroundColor Cyan
        Start-Service -Name $SERVICE_NAME
        Start-Sleep -Seconds 2
        Show-Status
    }
    "stop" {
        Write-Host "Đang dừng $SERVICE_NAME..." -ForegroundColor Cyan
        Stop-Service -Name $SERVICE_NAME -Force
        Show-Status
    }
    "restart" {
        Write-Host "Đang khởi động lại $SERVICE_NAME..." -ForegroundColor Cyan
        Stop-Service -Name $SERVICE_NAME -Force -ErrorAction SilentlyContinue
        Start-Sleep -Seconds 2
        Start-Service -Name $SERVICE_NAME
        Start-Sleep -Seconds 2
        Show-Status
    }
    "status" {
        Show-Status
    }
    "logs" {
        $lines = if ($args[1]) { [int]$args[1] } else { 50 }
        Write-Host "=== stdout (cuoi $lines dong) ===" -ForegroundColor Cyan
        if (Test-Path "$LOG_DIR\service_stdout.log") {
            Get-Content "$LOG_DIR\service_stdout.log" -Tail $lines
        } else {
            Write-Host "  (chua co log)"
        }
        Write-Host ""
        Write-Host "=== stderr (cuoi $lines dong) ===" -ForegroundColor Yellow
        if (Test-Path "$LOG_DIR\service_stderr.log") {
            Get-Content "$LOG_DIR\service_stderr.log" -Tail $lines
        } else {
            Write-Host "  (chua co log)"
        }
    }
    "uninstall" {
        Write-Host "Gỡ cài đặt $SERVICE_NAME..." -ForegroundColor Red
        Stop-Service -Name $SERVICE_NAME -Force -ErrorAction SilentlyContinue
        Start-Sleep -Seconds 2
        $nssm = "C:\tools\nssm\win64\nssm.exe"
        if (Test-Path $nssm) {
            & $nssm remove $SERVICE_NAME confirm
            Write-Host "Đã gỡ service." -ForegroundColor Green
        } else {
            sc.exe delete $SERVICE_NAME
        }
    }
    default {
        Write-Host "Dùng: manage_service.ps1 [start|stop|restart|status|logs|uninstall]" -ForegroundColor Yellow
    }
}
