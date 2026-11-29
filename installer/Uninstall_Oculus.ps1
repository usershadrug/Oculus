# Uninstall Oculus cleanly from %LOCALAPPDATA%\Programs\Oculus
$ErrorActionPreference = 'SilentlyContinue'
$InstallDir = Join-Path $env:LOCALAPPDATA 'Programs\Oculus'
Remove-Item (Join-Path ([Environment]::GetFolderPath('Desktop')) 'Oculus.lnk') -Force
Remove-Item (Join-Path ([Environment]::GetFolderPath('Programs')) 'Oculus') -Recurse -Force
Remove-Item 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\Oculus' -Recurse -Force
if (Test-Path $InstallDir) {
    Start-Process cmd.exe -ArgumentList "/c ping 127.0.0.1 -n 2 > nul & rmdir /s /q `"$InstallDir`"" -WindowStyle Hidden
}
