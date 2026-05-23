@echo off
REM ── DocSync HVAC — Build Preparation ─────────────────────────────────────
REM Run this ONCE before compiling the Inno Setup installer.
REM Requires: internet connection, Python 3.13 on PATH, Inno Setup 6 installed.
REM
REM What it does:
REM   1. Downloads Python 3.13 embeddable (Windows x64)
REM   2. Patches python313._pth to enable site-packages
REM   3. Bundles get-pip.py
REM   4. Downloads all app dependency wheels (no internet needed at install time)
REM   5. Creates build/output/ for the compiled installer

setlocal EnableDelayedExpansion

set "SCRIPT_DIR=%~dp0"
set "BUILD_DIR=%SCRIPT_DIR%build"
set "PYTHON_DIR=%BUILD_DIR%\python"
set "WHEELS_DIR=%BUILD_DIR%\wheels"

REM Python 3.13 embeddable download URL (Windows x64)
set "PY_VERSION=3.13.3"
set "PY_ZIP=python-%PY_VERSION%-embed-amd64.zip"
set "PY_URL=https://www.python.org/ftp/python/%PY_VERSION%/%PY_ZIP%"

echo ============================================================
echo  DocSync HVAC — Build Preparation
echo ============================================================
echo.

REM ── Create build directories ──────────────────────────────────────────────
echo [1/5] Creating build directories...
if not exist "%PYTHON_DIR%"     mkdir "%PYTHON_DIR%"
if not exist "%WHEELS_DIR%"     mkdir "%WHEELS_DIR%"
if not exist "%BUILD_DIR%\output" mkdir "%BUILD_DIR%\output"

REM ── Download Python embeddable ────────────────────────────────────────────
echo [2/5] Downloading Python %PY_VERSION% embeddable...
if exist "%BUILD_DIR%\%PY_ZIP%" (
    echo   Already downloaded, skipping.
) else (
    curl -L -o "%BUILD_DIR%\%PY_ZIP%" "%PY_URL%"
    if %errorlevel% neq 0 (
        echo ERROR: Failed to download Python embeddable. Check internet connection.
        pause & exit /b 1
    )
)

echo [3/5] Extracting Python embeddable...
powershell -NonInteractive -Command ^
    "Expand-Archive -Path '%BUILD_DIR%\%PY_ZIP%' -DestinationPath '%PYTHON_DIR%' -Force"

REM ── Patch python313._pth to enable site-packages ──────────────────────────
echo [4/5] Patching Python path config...
powershell -NonInteractive -Command ^
    "(Get-Content '%PYTHON_DIR%\python313._pth') -replace '#import site','import site' | Set-Content '%PYTHON_DIR%\python313._pth'"

REM Download get-pip.py
curl -L -o "%PYTHON_DIR%\get-pip.py" "https://bootstrap.pypa.io/get-pip.py"

REM Install pip into embeddable Python (needed to download wheels)
"%PYTHON_DIR%\python.exe" "%PYTHON_DIR%\get-pip.py" --no-warn-script-location --quiet

REM ── Download all dependency wheels ────────────────────────────────────────
echo [5/5] Downloading dependency wheels (this may take a few minutes)...
"%PYTHON_DIR%\python.exe" -m pip download ^
    --dest "%WHEELS_DIR%" ^
    --platform win_amd64 ^
    --python-version 3.13 ^
    --only-binary :all: ^
    streamlit ^
    sqlalchemy ^
    pydantic ^
    pandas ^
    pypdf ^
    rapidfuzz ^
    plotly ^
    python-json-logger ^
    python-docx

if %errorlevel% neq 0 (
    echo.
    echo WARNING: Some wheels could not be downloaded as pre-built binaries.
    echo Trying again without platform restriction...
    "%PYTHON_DIR%\python.exe" -m pip download ^
        --dest "%WHEELS_DIR%" ^
        streamlit sqlalchemy pydantic pandas pypdf rapidfuzz plotly ^
        python-json-logger python-docx
)

echo.
echo ============================================================
echo  Build preparation complete!
echo.
echo  Next steps:
echo  1. Add your icon to:  installer\assets\icon.ico
echo  2. Open Inno Setup 6 and compile:  installer\DocSync_HVAC.iss
echo     OR run:  "C:\Program Files (x86)\Inno Setup 6\ISCC.exe" DocSync_HVAC.iss
echo  3. Installer will be created in:   installer\build\output\
echo ============================================================
pause
endlocal
