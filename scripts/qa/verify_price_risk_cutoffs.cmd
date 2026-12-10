@echo off
setlocal EnableExtensions
REM Read-only October/November VeR validation in institutional PREVIEW.
REM No upload, cache invalidation, source rewrite, or manual source selection.
cd /d "%~dp0..\.."
if not exist "src\aip\" (
    echo ERROR: ruta local AIP incorrecta.
    exit /b 2
)
set "AIP_EXECUTION_MODE=CONFIGURED"
set "AIP_DEMO_MODE_ENABLED=false"
set "PYTHONPATH=%CD%\src"
call "scripts\launch\load_existing_institutional_runtime.cmd"
if errorlevel 1 (
    echo ERROR: no se pudo cargar la configuracion privada.
    exit /b 2
)
if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" "scripts\qa\verify_price_risk_cutoffs.py"
) else (
    python "scripts\qa\verify_price_risk_cutoffs.py"
)
set "AIP_VERIFY_EXIT=%errorlevel%"
endlocal & exit /b %AIP_VERIFY_EXIT%
