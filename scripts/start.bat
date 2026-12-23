@echo off
:: ============================================================
::  start.bat — Khởi động Flask app với biến môi trường từ .env
::  NSSM gọi file này khi start/restart service
:: ============================================================

setlocal EnableDelayedExpansion

:: Đường dẫn gốc project (thay đổi nếu deploy ở thư mục khác)
set "BASE_DIR=C:\inetpub\ldap-server"
set "APP_DIR=%BASE_DIR%\ldap"
set "ENV_FILE=%BASE_DIR%\.env"

:: ── Đọc .env và set từng biến môi trường ──────────────────
if not exist "%ENV_FILE%" (
    echo [ERROR] Khong tim thay file .env tai: %ENV_FILE%
    echo         Tao file tu .env.example roi chay lai.
    exit /b 1
)

for /f "usebackq tokens=1,* delims==" %%A in ("%ENV_FILE%") do (
    set "line=%%A"
    :: Bỏ qua dòng comment (#) và dòng trống
    if not "!line!"=="" (
        set "first=!line:~0,1!"
        if not "!first!"=="#" (
            set "%%A=%%B"
        )
    )
)

:: ── Chạy waitress (production WSGI) ───────────────────────
cd /d "%APP_DIR%"
python -m waitress --host=127.0.0.1 --port=%FLASK_PORT% --threads=4 app:app
