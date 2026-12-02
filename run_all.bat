@echo off
setlocal
cd /d "%~dp0\UNIFIED_BAG_COUNTER_PYTHON"

if exist "venv\Scripts\activate.bat" (
    call "venv\Scripts\activate.bat"
) else if exist "..\venv\Scripts\activate.bat" (
    call "..\venv\Scripts\activate.bat"
)

python run_all.py %*
