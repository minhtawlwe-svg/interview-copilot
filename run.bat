@echo off
setlocal
REM ============================================================
REM  Interview Copilot launcher  --  DIRECT route (ExpressVPN / proxy)
REM  Optional config.local.bat is for non-secret settings only.
REM  The Python app prompts with masked input if no process key is set.
REM ============================================================

if exist "%~dp0config.local.bat" call "%~dp0config.local.bat"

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
