# Optional: build a standalone Oculus.exe with PyInstaller on Windows
$ErrorActionPreference = 'Stop'
$Root = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
Set-Location $Root
$VenvPy = Join-Path $Root '.venv\Scripts\python.exe'
if (-not (Test-Path $VenvPy)) { throw 'Run Install_Oculus.bat or install.bat first.' }
& $VenvPy -m pip install --upgrade pyinstaller -q
& $VenvPy -m PyInstaller --noconfirm --windowed --name Oculus `
    --icon "assets\brand\oculus-icon.ico" `
    --add-data "assets;assets" `
    --add-data "tasks;tasks" `
    main.py
Write-Host 'Built dist\Oculus\Oculus.exe'
