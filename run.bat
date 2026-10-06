@echo off
setlocal
cd /d "%~dp0"
title Apple Automation API Server

echo ===================================================
echo       Launching Apple Automation API Server
echo ===================================================
echo.

rem 1. Verify Python is available
python --version >nul 2>&1
if errorlevel 1 (
    echo [ERROR] Python is not installed or not added to PATH.
    echo Install Python 3.10 or newer and tick "Add Python to PATH".
    echo.
    pause
    exit /b 1
)

rem 2. Find the virtual environment. Prefer an existing "venv", then ".venv".
set "VENV_DIR="
if exist "venv\Scripts\python.exe" set "VENV_DIR=venv"
if not defined VENV_DIR if exist ".venv\Scripts\python.exe" set "VENV_DIR=.venv"

if not defined VENV_DIR (
    echo [INFO] No virtual environment found. Creating "venv"...
    python -m venv venv
    if errorlevel 1 (
        echo [ERROR] Failed to create the virtual environment.
        pause
        exit /b 1
    )
    set "VENV_DIR=venv"
    echo [OK] Virtual environment created.
) else (
    echo [INFO] Using virtual environment: %VENV_DIR%
)

set "PY=%~dp0%VENV_DIR%\Scripts\python.exe"

rem 3. Install dependencies only when requirements.txt changed since last install
if exist "requirements.txt" (
    fc /b "requirements.txt" "%VENV_DIR%\requirements.installed" >nul 2>&1
    if errorlevel 1 (
        echo [INFO] Installing dependencies from requirements.txt...
        "%PY%" -m pip install --upgrade pip --quiet
        "%PY%" -m pip install -r requirements.txt
        if errorlevel 1 (
            echo [ERROR] Failed to install dependencies.
            pause
            exit /b 1
        )
        echo [INFO] Installing Playwright Chromium...
        "%PY%" -m playwright install chromium
        if errorlevel 1 echo [WARNING] Playwright browser install failed or Playwright is not in requirements.txt.
        copy /y "requirements.txt" "%VENV_DIR%\requirements.installed" >nul
    ) else (
        echo [INFO] Dependencies are up to date.
    )
) else (
    echo [WARNING] requirements.txt not found. Skipping package installation.
)

echo.
echo ===================================================
echo   Starting API server - dashboard at http://127.0.0.1:8000
echo   Press Ctrl+C in this window to stop it.
echo ===================================================
echo.

rem 4. Open the dashboard in the browser after a short delay
start "" cmd /c "timeout /t 3 /nobreak >nul && start http://127.0.0.1:8000"

rem 5. Run the API server
"%PY%" api_server.py
set "CODE=%errorlevel%"

echo.
if not "%CODE%"=="0" (
    echo [ERROR] Application exited with error code %CODE%.
) else (
    echo [INFO] Server stopped.
)

pause
endlocal