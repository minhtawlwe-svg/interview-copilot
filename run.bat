@echo off
setlocal
REM ============================================================
REM  Interview Copilot launcher  --  DIRECT route (ExpressVPN / proxy)
REM  Secrets come from config.local.bat (git-ignored). Copy
REM  config.local.bat.example -> config.local.bat and fill it in first.
REM ============================================================

if not exist "%~dp0config.local.bat" (
    echo [!] Missing config.local.bat
    echo     Copy config.local.bat.example to config.local.bat and add your key.
    pause
    exit /b 1
)
call "%~dp0config.local.bat"

REM --- Direct route: ignore any relay, let ExpressVPN handle the geo-block ---
set RELAY_URL=
set PROXY=

REM --- Make sure ExpressVPN is connected before launching ---
set CTL=C:\Program Files\ExpressVPN\expressvpnctl.exe
if exist "%CTL%" (
    for /f "delims=" %%S in ('"%CTL%" get connectionstate 2^>nul') do set VPNSTATE=%%S
    echo ExpressVPN state: %VPNSTATE%
    if /i not "%VPNSTATE%"=="Connected" (
        echo Connecting ExpressVPN...
        "%CTL%" connect
        timeout /t 8 >nul
    )
)

python "%~dp0interview_copilot.py"
pause
