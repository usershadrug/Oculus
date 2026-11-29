param([switch]$WithQwen)
$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
function Invoke-Checked([string]$Program, [string[]]$Arguments) {
    & $Program @Arguments
    if ($LASTEXITCODE -ne 0) { throw "$Program failed with exit code $LASTEXITCODE" }
}
if (Get-Command py -ErrorAction SilentlyContinue) {
    $Python = 'py'; $Prefix = @()
    foreach ($Version in @('-3.12','-3.11','-3.10')) {
        try {
            & py $Version -c 'import sys' 2>$null
            if ($LASTEXITCODE -eq 0) { $Prefix = @($Version); break }
        } catch { continue }
    }
    if ($Prefix.Count -eq 0) { throw 'Install Python 3.10-3.12 x64 from python.org.' }
}
elseif (Get-Command python -ErrorAction SilentlyContinue) { $Python = 'python'; $Prefix = @() }
else { throw 'Install Python 3.10-3.12 x64 from python.org (Add to PATH), then retry.' }
Invoke-Checked $Python ($Prefix + @('-c', "import sys,struct; assert (3,10)<=sys.version_info[:2]<(3,13) and struct.calcsize('P')==8, 'Use Python 3.10-3.12 x64'"))
Invoke-Checked $Python ($Prefix + @('-m','venv','.venv'))
$VenvPython = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
Invoke-Checked $VenvPython @('-m','pip','install','--no-cache-dir','--upgrade','pip')
Invoke-Checked $VenvPython @('-m','pip','install','--no-cache-dir','-r','requirements.txt')
if ($WithQwen) { Invoke-Checked $VenvPython @('-m','pip','install','--no-cache-dir','-r','requirements-qwen.txt') }
Write-Host 'Oculus installed. Run run.bat (or double-click Install_Oculus.bat for the graphical Windows installer).'
