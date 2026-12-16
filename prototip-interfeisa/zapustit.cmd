@echo off
setlocal
set "GAMEAI_PYTHON=%USERPROFILE%\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe"
if exist "%GAMEAI_PYTHON%" (
    "%GAMEAI_PYTHON%" "%~dp0app.py" --open
) else (
    py -3 "%~dp0app.py" --open
)
if errorlevel 1 pause
