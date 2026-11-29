@echo off
powershell.exe -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File "%~dp0installer\OculusInstaller.ps1" %*
exit /b %errorlevel%
