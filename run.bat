@echo off
setlocal enabledelayedexpansion
cd /d "%~dp0"
title Apple Automation API Server

set "URL=http://127.0.0.1:8000"

echo ===================================================
echo       Launching Apple Automation API Server
echo ===================================================
echo.

rem 1. Find Python 3
set "SYS_PY="
python --version >nul 2>&1
if not errorlevel 1 set "SYS_PY=python"
if not defined SYS_PY (
    py -3 --version >nul 2>&1
    if not errorlevel 1 set "SYS_PY=py -3"
)
if not defined SYS_PY (
    echo [ERROR] Python 3 is not installed.
    echo Install Python 3.10 or newer from python.org and tick "Add Python to PATH".
    echo.
    pause
    exit /b 1
)

rem 2. Find a working virtual environment: venv, then .venv.
rem    A venv copied from another computer does not work, so it is rebuilt.
set "VENV_DIR="
for %%D in (venv .venv) do (
    if not defined VENV_DIR if exist "%%D\Scripts\python.exe" (
        "%%D\Scripts\python.exe" -m pip --version >nul 2>&1
        if not errorlevel 1 (
            set "VENV_DIR=%%D"
        ) else (
            echo [INFO] Virtual environment %%D is broken. Rebuilding it...
            rmdir /s /q "%%D"
        )
    )
)

if not defined VENV_DIR (
    echo [INFO] Creating virtual environment venv...
    %SYS_PY% -m venv venv
    if errorlevel 1 (
        echo [ERROR] Could not create the virtual environment.
        echo.
        pause
        exit /b 1
    )
    set "VENV_DIR=venv"
    echo [OK] Virtual environment created.
) else (
    echo [INFO] Using virtual environment: !VENV_DIR!
)

set "PY=%~dp0!VENV_DIR!\Scripts\python.exe"

rem 3. Install packages only when requirements.txt changed since the last install
if not exist "requirements.txt" (
    echo [ERROR] requirements.txt is missing from this folder.
    echo.
    pause
    exit /b 1
)

fc /b "requirements.txt" "!VENV_DIR!\requirements.installed" >nul 2>&1
if errorlevel 1 (
    echo [INFO] Installing packages - this can take a minute...
    "!PY!" -m pip install --upgrade pip --quiet
    "!PY!" -m pip install -r requirements.txt
    if errorlevel 1 (
        echo [ERROR] Could not install the required packages.
        echo Check the internet connection and try again.
        echo.
        pause
        exit /b 1
    )
    copy /y "requirements.txt" "!VENV_DIR!\requirements.installed" >nul
) else (
    echo [INFO] Packages are up to date.
)

rem 4. Make sure the browser Playwright needs is really installed.
rem    If it cannot be installed, use Google Chrome when it is present.
set "CHECK=import os,sys; from playwright.sync_api import sync_playwright; p=sync_playwright().start(); ok=os.path.exists(p.chromium.executable_path); p.stop(); sys.exit(0 if ok else 1)"

set "CHROME_FOUND="
if exist "%ProgramFiles%\Google\Chrome\Application\chrome.exe" set "CHROME_FOUND=1"
if exist "%ProgramFiles(x86)%\Google\Chrome\Application\chrome.exe" set "CHROME_FOUND=1"
if exist "%LocalAppData%\Google\Chrome\Application\chrome.exe" set "CHROME_FOUND=1"

set "BROWSER_OK=0"
"!PY!" -c "%CHECK%" >nul 2>&1
if not errorlevel 1 set "BROWSER_OK=1"

if "!BROWSER_OK!"=="1" (
    echo [INFO] Browser is installed.
) else (
    echo [INFO] Downloading the browser - first run only, about 150 MB...
    "!PY!" -m playwright install chromium
    "!PY!" -c "%CHECK%" >nul 2>&1
    if not errorlevel 1 set "BROWSER_OK=1"
    if "!BROWSER_OK!"=="0" (
        echo [INFO] Retrying the browser download...
        "!PY!" -m playwright install --force chromium
        "!PY!" -c "%CHECK%" >nul 2>&1
        if not errorlevel 1 set "BROWSER_OK=1"
    )
    if "!BROWSER_OK!"=="1" (
        echo [OK] Browser installed.
    ) else if defined CHROME_FOUND (
        echo [INFO] Using the installed Google Chrome instead.
        set "BROWSER_CHANNEL=chrome"
    ) else (
        echo [ERROR] The browser could not be installed.
        echo Check the internet connection, or install Google Chrome from google.com/chrome, then run this again.
        echo.
        pause
        exit /b 1
    )
)

rem 5. If the dashboard is already running, just open it
"!PY!" -c "import socket,sys; s=socket.socket(); s.settimeout(1); sys.exit(0 if s.connect_ex(('127.0.0.1',8000))==0 else 1)" >nul 2>&1
if not errorlevel 1 (
    echo.
    echo [INFO] The dashboard is already running. Opening it in your browser.
    start "" "%URL%"
    exit /b 0
)

echo.
echo ===================================================
echo   Starting - dashboard at %URL%
echo   Keep this window open. Press Ctrl+C to stop.
echo ===================================================
echo.

rem 6. Open the dashboard shortly after the server starts
start "" cmd /c "timeout /t 3 /nobreak >nul && start %URL%"

rem 7. Run the API server
"!PY!" api_server.py
set "CODE=%errorlevel%"

echo.
if not "%CODE%"=="0" (
    echo [ERROR] The server stopped with error code %CODE%.
) else (
    echo [INFO] Server stopped.
)

pause
endlocal