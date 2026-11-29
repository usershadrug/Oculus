$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
$PythonW = Join-Path $PSScriptRoot '.venv\Scripts\pythonw.exe'
$Python  = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
if (Test-Path $PythonW -and $args.Count -eq 0) {
    Start-Process -FilePath $PythonW -ArgumentList "`"$(Join-Path $PSScriptRoot 'Oculus.pyw')`"" -WorkingDirectory $PSScriptRoot
    exit 0
}
if (-not (Test-Path $Python)) { throw 'Run Install_Oculus.bat or install.bat first.' }
& $Python (Join-Path $PSScriptRoot 'main.py') @args
exit $LASTEXITCODE
