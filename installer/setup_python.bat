@echo off
REM ── DocSync HVAC — Post-install Python environment setup ──────────────────
REM This runs once after Inno Setup copies all files.
REM Enables site-packages in the bundled Python embeddable, installs
REM all dependencies from the bundled wheels/ directory (no internet needed).

setlocal
set "INSTALL_DIR=%~dp0"
set "PYTHON=%INSTALL_DIR%python\python.exe"
set "WHEELS=%INSTALL_DIR%wheels"

echo [1/3] Enabling site-packages in bundled Python...
REM Uncomment "import site" in the Python path config file
powershell -NonInteractive -Command ^
    "(Get-Content '%INSTALL_DIR%python\python313._pth') -replace '#import site','import site' | Set-Content '%INSTALL_DIR%python\python313._pth'"

echo [2/3] Bootstrapping pip from bundled wheel...
REM pip wheel is included in the wheels/ directory
"%PYTHON%" -m ensurepip --upgrade --default-pip 2>nul
if %errorlevel% neq 0 (
    for /f "delims=" %%w in ('dir /b "%WHEELS%\pip-*.whl" 2^>nul') do (
        "%PYTHON%" "%%WHEELS%%\%%w\pip" install --no-index --find-links="%WHEELS%" pip wheel setuptools
        goto pip_done
    )
)
:pip_done

echo [3/3] Installing application dependencies from bundled wheels...
"%PYTHON%" -m pip install ^
    --no-index ^
    --find-links="%WHEELS%" ^
    --no-warn-script-location ^
    --quiet ^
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
    echo ERROR: Dependency installation failed. See above for details.
    pause
    exit /b 1
)

echo.
echo Setup complete. DocSync HVAC is ready to launch.
endlocal
