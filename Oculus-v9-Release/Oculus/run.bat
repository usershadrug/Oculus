@echo off
if "%~1"=="" (
    if exist "%~dp0.venv\Scripts\pythonw.exe" (
        start "" "%~dp0.venv\Scripts\pythonw.exe" "%~dp0Oculus.pyw"
        exit /b 0
    )
)
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0run.ps1" %*
exit /b %errorlevel%
