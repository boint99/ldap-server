@echo off
setlocal EnableDelayedExpansion

:: ==============================================================
::  start.bat - Khoi dong Flask app voi bien moi truong tu .env
::  NSSM goi file nay khi start/restart service
:: ==============================================================

:: Duong dan project - chinh lai neu deploy o thu muc khac
set "BASE_DIR=C:\Project\ldap-server"
set "APP_DIR=%BASE_DIR%\ldap"
set "ENV_FILE=%BASE_DIR%\.env"
set "LOG_DIR=%BASE_DIR%\logs"

:: Tao thu muc log neu chua co
if not exist "%LOG_DIR%" mkdir "%LOG_DIR%"

echo [%DATE% %TIME%] Service starting... >> "%LOG_DIR%\startup.log"

:: Kiem tra file .env
if not exist "%ENV_FILE%" (
    echo [ERROR] Khong tim thay .env tai: %ENV_FILE% >> "%LOG_DIR%\startup.log"
    echo [ERROR] Khong tim thay .env tai: %ENV_FILE%
    exit /b 1
)

:: Doc .env va set bien moi truong
for /f "usebackq tokens=1,* delims==" %%A in ("%ENV_FILE%") do (
    set "line=%%A"
    if not "!line!"=="" (
        set "first=!line:~0,1!"
        if not "!first!"=="#" (
            set "%%A=%%B"
        )
    )
)

:: Tim Python full path (tranh loi PATH voi LocalSystem)
for /f "delims=" %%P in ('where python 2^>nul') do (
    set "PYTHON_EXE=%%P"
    goto :found_python
)

:: Neu where that bai, thu cac duong dan pho bien
if exist "C:\Python311\python.exe" set "PYTHON_EXE=C:\Python311\python.exe"
if exist "C:\Python310\python.exe" set "PYTHON_EXE=C:\Python310\python.exe"
if exist "C:\Program Files\Python311\python.exe" set "PYTHON_EXE=C:\Program Files\Python311\python.exe"
if exist "C:\Program Files\Python310\python.exe" set "PYTHON_EXE=C:\Program Files\Python310\python.exe"

:found_python
if not defined PYTHON_EXE (
    echo [ERROR] Khong tim thay python.exe >> "%LOG_DIR%\startup.log"
    echo [ERROR] Khong tim thay python.exe
    exit /b 1
)

echo [%DATE% %TIME%] Python: %PYTHON_EXE% >> "%LOG_DIR%\startup.log"
echo [%DATE% %TIME%] FLASK_PORT: %FLASK_PORT% >> "%LOG_DIR%\startup.log"

:: Chay waitress WSGI server
cd /d "%APP_DIR%"
echo [%DATE% %TIME%] Starting waitress on 127.0.0.1:%FLASK_PORT% >> "%LOG_DIR%\startup.log"

"%PYTHON_EXE%" -m waitress --host=127.0.0.1 --port=%FLASK_PORT% --threads=4 app:app
