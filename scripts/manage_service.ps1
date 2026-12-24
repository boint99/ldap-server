<#
.SYNOPSIS
    Quan ly AD Password Reset Service: start | stop | restart | status | logs | uninstall
.USAGE
    PowerShell -ExecutionPolicy Bypass -File manage_service.ps1 restart
#>

$currentUser = [Security.Principal.WindowsIdentity]::GetCurrent()
$isAdmin     = ([Security.Principal.WindowsPrincipal]$currentUser).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)

if (-not $isAdmin) {
    Start-Process powershell.exe -ArgumentList "-ExecutionPolicy Bypass -File `"$PSCommandPath`" $args" -Verb RunAs
    exit
}

$SERVICE_NAME = "ADPasswordReset"
$LOG_DIR      = "C:\Project\ldap-server\logs"
$FLASK_PORT   = 5000
$Action       = if ($args[0]) { $args[0].ToLower() } else { "status" }
$HOST_SERVER  = "0.0.0.0"  # Thay bang IP Server hoac hostname cua server

function Show-Status {
    $svc = Get-Service -Name $SERVICE_NAME -ErrorAction SilentlyContinue
    if (-not $svc) {
        Write-Host "[!!] Service '$SERVICE_NAME' chua duoc cai." -ForegroundColor Yellow
        return
    }
    $color = if ($svc.Status -eq "Running") { "Green" } else { "Red" }
    Write-Host ""
    Write-Host "  Service    : $SERVICE_NAME" -ForegroundColor White
    Write-Host "  Trang thai : $($svc.Status)" -ForegroundColor $color
    Write-Host "  StartType  : $($svc.StartType)" -ForegroundColor White
    try {
        $resp = Invoke-WebRequest -Uri "http://$HOST_SERVER:$FLASK_PORT/api/health" -UseBasicParsing -TimeoutSec 5
        Write-Host "  Flask API  : OK" -ForegroundColor Green
    } catch {
        Write-Host "  Flask API  : Khong phan hoi" -ForegroundColor Red
    }
    Write-Host ""
}

switch ($Action) {
    "start"   { Start-Service -Name $SERVICE_NAME; Start-Sleep 2; Show-Status }
    "stop"    { Stop-Service -Name $SERVICE_NAME -Force; Show-Status }
    "restart" {
        Stop-Service -Name $SERVICE_NAME -Force -ErrorAction SilentlyContinue
        Start-Sleep -Seconds 2
        Start-Service -Name $SERVICE_NAME
        Start-Sleep -Seconds 2
        Show-Status
    }
    "status"  { Show-Status }
    "logs" {
        $n = if ($args[1]) { [int]$args[1] } else { 50 }
        Write-Host "=== stdout (cuoi $n dong) ===" -ForegroundColor Cyan
        if (Test-Path "$LOG_DIR\stdout.log") { Get-Content "$LOG_DIR\stdout.log" -Tail $n } else { Write-Host "  (chua co log)" }
        Write-Host ""
        Write-Host "=== stderr (cuoi $n dong) ===" -ForegroundColor Yellow
        if (Test-Path "$LOG_DIR\stderr.log") { Get-Content "$LOG_DIR\stderr.log" -Tail $n } else { Write-Host "  (chua co log)" }
    }
    "uninstall" {
        Stop-Service -Name $SERVICE_NAME -Force -ErrorAction SilentlyContinue
        Start-Sleep 2
        $nssm = "C:\tools\nssm\win64\nssm.exe"
        if (Test-Path $nssm) { & $nssm remove $SERVICE_NAME confirm } else { sc.exe delete $SERVICE_NAME }
        Write-Host "Da go service." -ForegroundColor Green
    }
    default { Write-Host "Dung: manage_service.ps1 [start|stop|restart|status|logs|uninstall]" -ForegroundColor Yellow }
}
