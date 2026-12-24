@echo off
setlocal
REM ============================================================
REM  Interview Copilot launcher  --  RELAY route (no VPN!)
REM  All Gemini traffic goes through your Vercel relay, which calls
REM  Gemini from a US IP. No ExpressVPN, no Shadowsocks, no Privoxy.
REM  Set RELAY_URL via optional config.local.bat or process environment.
REM  The Python app prompts with masked input if no secret is supplied.
REM ============================================================

if exist "%~dp0config.local.bat" call "%~dp0config.local.bat"
if not defined RELAY_URL (
    echo [!] Missing RELAY_URL. Copy config.local.bat.example to config.local.bat and set the HTTPS endpoint.
    pause
    exit /b 1
)

REM --- Relay route: no proxy, no local key needed ---
set PROXY=
set GEMINI_API_KEY=

python "%~dp0interview_copilot.py"
pause
