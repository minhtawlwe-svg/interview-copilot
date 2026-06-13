@echo off
setlocal
REM ============================================================
REM  Interview Copilot launcher  --  RELAY route (no VPN!)
REM  All Gemini traffic goes through your Vercel relay, which calls
REM  Gemini from a US IP. No ExpressVPN, no Shadowsocks, no Privoxy.
REM  Secrets (RELAY_URL / RELAY_SECRET) come from config.local.bat.
REM ============================================================

if not exist "%~dp0config.local.bat" (
    echo [!] Missing config.local.bat
    echo     Copy config.local.bat.example to config.local.bat and fill in
    echo     RELAY_URL and RELAY_SECRET first.
    pause
    exit /b 1
)
call "%~dp0config.local.bat"

REM --- Relay route: no proxy, no local key needed ---
set PROXY=
set GEMINI_API_KEY=

python "%~dp0interview_copilot.py"
pause
