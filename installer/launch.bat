@echo off
setlocal EnableDelayedExpansion

REM ── DocSync HVAC Launcher ──────────────────────────────────────────────────
REM Sets data paths to user's AppData (survives updates), starts Streamlit,
REM then opens the browser. If already running, just opens the browser.

set "INSTALL_DIR=%~dp0"
set "APPDATA_DIR=%APPDATA%\DocSync HVAC"
set "DATA_DIR=%APPDATA_DIR%\data"
set "OUTPUTS_DIR=%APPDATA_DIR%\outputs"
set "DB_PATH=%APPDATA_DIR%\data\db\docsync.sqlite"
set "PYTHON=%INSTALL_DIR%python\python.exe"
set "APP=%INSTALL_DIR%app\app.py"
set "PORT=8501"
set "URL=http://localhost:%PORT%"

REM ── Ensure data directories exist ─────────────────────────────────────────
if not exist "%DATA_DIR%\db"       mkdir "%DATA_DIR%\db"
if not exist "%DATA_DIR%\uploads"  mkdir "%DATA_DIR%\uploads"
if not exist "%DATA_DIR%\library"  mkdir "%DATA_DIR%\library"
if not exist "%DATA_DIR%\logs"     mkdir "%DATA_DIR%\logs"
if not exist "%OUTPUTS_DIR%"       mkdir "%OUTPUTS_DIR%"

REM ── If Streamlit already running, just open browser ───────────────────────
netstat -an 2>nul | findstr ":%PORT% " | findstr "LISTENING" >nul 2>&1
if %errorlevel% == 0 (
    start "" "%URL%"
    exit /b 0
)

REM ── Start Streamlit (minimised console window) ───────────────────────────
set DATA_DIR=%DATA_DIR%
set DB_PATH=%DB_PATH%
set OUTPUTS_DIR=%OUTPUTS_DIR%
set LOCAL_AI_ENABLED=true
set LOCAL_AI_BASE_URL=http://localhost:11434
set APP_ENV=production
set LOG_LEVEL=WARNING
set DEMO_MODE=false

start /min "DocSync HVAC" "%PYTHON%" -m streamlit run "%APP%" ^
    --server.headless true ^
    --server.port %PORT% ^
    --server.address localhost ^
    --browser.gatherUsageStats false ^
    --logger.level warning

REM ── Wait for server (up to 20 seconds) ───────────────────────────────────
set /a tries=0
:wait_loop
timeout /t 1 /nobreak >nul
netstat -an 2>nul | findstr ":%PORT% " | findstr "LISTENING" >nul 2>&1
if %errorlevel% == 0 goto :ready
set /a tries+=1
if %tries% lss 20 goto :wait_loop
echo Warning: server did not start within 20 seconds. Opening browser anyway.

:ready
start "" "%URL%"
endlocal
