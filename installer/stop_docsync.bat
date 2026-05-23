@echo off
REM ── Stop DocSync HVAC ──────────────────────────────────────────────────────
echo Stopping DocSync HVAC...

REM Kill any streamlit process running our app
for /f "tokens=5" %%a in ('netstat -aon 2^>nul ^| findstr ":8501 " ^| findstr "LISTENING"') do (
    taskkill /PID %%a /F >nul 2>&1
)

REM Also kill by name in case port changed
taskkill /IM python.exe /FI "WINDOWTITLE eq DocSync HVAC" /F >nul 2>&1

echo DocSync HVAC stopped.
timeout /t 2 /nobreak >nul
