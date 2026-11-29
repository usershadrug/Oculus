# Oculus v9.0 — Autonomous Google-style Windows Installer (WPF)
# Zero terminal needed:
#  - Closes any running Oculus instance before updating
#  - Finds Python 3.10-3.12 x64 OR downloads & installs Python 3.12 x64 automatically
#  - Reuses healthy .venv or creates a fresh one (with --without-pip + get-pip.py fallback)
#  - Installs all dependencies automatically (--no-cache-dir --prefer-binary)
#  - Creates Desktop & Start Menu shortcuts with crisp Oculus icon + Uninstall entry

param(
    [switch]$Silent,
    [switch]$WithQwen
)

$ErrorActionPreference = 'Stop'
$SourceRoot = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$InstallDir = Join-Path $env:LOCALAPPDATA 'Programs\Oculus'
$IconRel = 'assets\brand\oculus-icon.ico'
$LogFile = Join-Path $env:TEMP 'OculusSetup.log'

function Write-Log([string]$msg) {
    try { Add-Content -Path $LogFile -Value ("[{0}] {1}" -f (Get-Date -Format 'HH:mm:ss'), $msg) -Encoding UTF8 } catch {}
}

function Pump-UI {
    if (-not $Silent) {
        try {
            $frame = New-Object System.Windows.Threading.DispatcherFrame
            [System.Windows.Threading.Dispatcher]::CurrentDispatcher.BeginInvoke(
                [System.Windows.Threading.DispatcherPriority]::Background,
                [System.Windows.Threading.DispatcherOperationCallback]{ param($f) $f.Continue = $false; $null },
                $frame
            ) | Out-Null
            [System.Windows.Threading.Dispatcher]::PushFrame($frame)
        } catch {}
    }
}

function Invoke-ProcessAsync(
    [string]$FilePath,
    [string]$Arguments,
    [string]$WorkingDir = $InstallDir,
    [int]$TimeoutSeconds = 1200
) {
    Write-Log "RUN: `"$FilePath`" $Arguments"
    $psi = New-Object System.Diagnostics.ProcessStartInfo
    $psi.FileName = $FilePath
    $psi.Arguments = $Arguments
    $psi.WorkingDirectory = $WorkingDir
    $psi.UseShellExecute = $false
    $psi.CreateNoWindow = $true
    $psi.RedirectStandardOutput = $true
    $psi.RedirectStandardError = $true

    $proc = New-Object System.Diagnostics.Process
    $proc.StartInfo = $psi
    $proc.Start() | Out-Null

    $stdoutTask = $proc.StandardOutput.ReadToEndAsync()
    $stderrTask = $proc.StandardError.ReadToEndAsync()
    $clock = [System.Diagnostics.Stopwatch]::StartNew()
    $nextStatusUpdate = 0

    while (-not $proc.WaitForExit(250)) {
        if (-not $Silent) {
            Pump-UI
            if ($script:installStatusText -and $script:installPhase -and
                $clock.Elapsed.TotalSeconds -ge $nextStatusUpdate) {
                $elapsedMinutes = [int][Math]::Floor($clock.Elapsed.TotalMinutes)
                $elapsedSeconds = $clock.Elapsed.Seconds
                $script:installStatusText.Text = "$script:installPhase · ${elapsedMinutes}m ${elapsedSeconds}s elapsed"
                $nextStatusUpdate = [int]$clock.Elapsed.TotalSeconds + 10
            }
        }
        if ($clock.Elapsed.TotalSeconds -ge $TimeoutSeconds) {
            try { $proc.Kill() } catch {}
            $proc.WaitForExit()
            throw "Process timed out after $TimeoutSeconds seconds: $FilePath"
        }
    }
    $proc.WaitForExit()
    $outText = $stdoutTask.GetAwaiter().GetResult()
    $errText = $stderrTask.GetAwaiter().GetResult()
    if ($outText) { Write-Log "OUT: $($outText.Trim())" }
    if ($errText) { Write-Log "ERR: $($errText.Trim())" }
    return @{ Code = $proc.ExitCode; Out = $outText; Err = $errText }
}

function Stop-RunningOculus {
    try {
        $procs = Get-CimInstance Win32_Process -Filter "Name='pythonw.exe' OR Name='python.exe'" -ErrorAction SilentlyContinue
        foreach ($p in $procs) {
            if ($p.CommandLine -and ($p.CommandLine -like '*Oculus.pyw*' -or $p.CommandLine -like "*$InstallDir*")) {
                Stop-Process -Id $p.ProcessId -Force -ErrorAction SilentlyContinue
            }
        }
        Start-Sleep -Milliseconds 300
    } catch {}
}

function Test-ValidPython([string]$exe) {
    if (-not $exe -or -not (Test-Path $exe)) { return $false }
    try {
        $r = Invoke-ProcessAsync $exe '-c "import sys, struct; sys.exit(0 if (3,10)<=sys.version_info[:2]<(3,13) and struct.calcsize(''P'')==8 else 1)"' $env:TEMP
        return ($r.Code -eq 0)
    } catch { return $false }
}

function Find-Python {
    # 1. Check py launcher
    if (Get-Command py -ErrorAction SilentlyContinue) {
        foreach ($ver in @('-3.12', '-3.11', '-3.10')) {
            try {
                $r = Invoke-ProcessAsync 'py' "$ver -c `"import sys, struct; print(sys.executable) if (3,10)<=sys.version_info[:2]<(3,13) and struct.calcsize('P')==8 else sys.exit(1)`"" $env:TEMP
                if ($r.Code -eq 0 -and $r.Out.Trim() -and (Test-Path $r.Out.Trim())) {
                    return $r.Out.Trim()
                }
            } catch {}
        }
    }
    # 2. Check python on PATH
    if (Get-Command python -ErrorAction SilentlyContinue) {
        $p = (Get-Command python).Source
        if (Test-ValidPython $p) { return $p }
    }
    # 3. Check standard Windows install locations
    $candidates = @(
        "$env:LOCALAPPDATA\Programs\Python\Python312\python.exe",
        "$env:LOCALAPPDATA\Programs\Python\Python311\python.exe",
        "$env:LOCALAPPDATA\Programs\Python\Python310\python.exe",
        "C:\Program Files\Python312\python.exe",
        "C:\Program Files\Python311\python.exe",
        "C:\Program Files\Python310\python.exe"
    )
    foreach ($c in $candidates) {
        if (Test-ValidPython $c) { return $c }
    }
    return $null
}

function Install-PythonAuto {
    [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
    $pyUrl = 'https://www.python.org/ftp/python/3.12.8/python-3.12.8-amd64.exe'
    $installerExe = Join-Path $env:TEMP 'python-3.12.8-amd64.exe'
    $wc = New-Object System.Net.WebClient
    $dlTask = $wc.DownloadFileTaskAsync($pyUrl, $installerExe)
    while (-not $dlTask.IsCompleted) {
        Pump-UI
        Start-Sleep -Milliseconds 50
    }
    if ($dlTask.IsFaulted) { throw "Could not download Python 3.12 automatically: $($dlTask.Exception.InnerException.Message)" }
    $r = Invoke-ProcessAsync $installerExe '/quiet InstallAllUsers=0 PrependPath=1 Include_pip=1 Include_tcltk=1 Include_test=0 Shortcuts=0' $env:TEMP
    if ($r.Code -ne 0) { throw "Python 3.12 silent setup failed (exit $($r.Code))." }
    $found = Find-Python
    if (-not $found) { throw 'Python 3.12 installed, but python.exe was not found. Please restart Oculus Setup.' }
    return $found
}

function Copy-OculusFiles([string]$src, [string]$dst) {
    New-Item -ItemType Directory -Force -Path $dst | Out-Null
    $sourceAssets = Join-Path $src 'assets'
    $targetAssets = Join-Path $dst 'assets'
    if (-not (Test-Path $sourceAssets)) { throw "Application assets folder is missing: $sourceAssets" }
    if (Test-Path $targetAssets) { Remove-Item -LiteralPath $targetAssets -Recurse -Force }
    New-Item -ItemType Directory -Force -Path $targetAssets | Out-Null
    Get-ChildItem -LiteralPath $sourceAssets -Recurse -Force | ForEach-Object {
        $relativePath = $_.FullName.Substring($sourceAssets.Length).TrimStart([char[]]@('\', '/'))
        $assetTarget = Join-Path $targetAssets $relativePath
        if ($_.PSIsContainer) {
            New-Item -ItemType Directory -Force -Path $assetTarget | Out-Null
        } else {
            $assetParent = Split-Path -Parent $assetTarget
            New-Item -ItemType Directory -Force -Path $assetParent | Out-Null
            Copy-Item -LiteralPath $_.FullName -Destination $assetTarget -Force
        }
    }

    $exclude = @('.venv', '__pycache__', '.git', 'data', '.pytest_cache', 'assets')
    Get-ChildItem -Path $src -Force | Where-Object { $exclude -notcontains $_.Name } | ForEach-Object {
        $target = Join-Path $dst $_.Name
        if ($_.PSIsContainer) {
            Copy-Item -Path $_.FullName -Destination $target -Recurse -Force
        } else {
            Copy-Item -Path $_.FullName -Destination $target -Force
        }
    }

    $requiredBrandFiles = @(
        'gemini-source.png', 'qwen-source.png', 'deepseek-source.png', 'claude-source.png',
        'oculus-icon.ico', 'oculus-icon-256.png'
    )
    foreach ($file in $requiredBrandFiles) {
        $path = Join-Path $targetAssets "brand\$file"
        if (-not (Test-Path $path -PathType Leaf)) {
            throw "Required brand asset was not installed: $path"
        }
    }
    Write-Log 'Provider logos and multi-size app icon verified after copy.'
}

function Ensure-Venv([string]$pyExe, [string]$dst) {
    $venvDir = Join-Path $dst '.venv'
    $venvPy = Join-Path $venvDir 'Scripts\python.exe'

    # 1. Reuse existing healthy .venv if it already works
    if (Test-Path $venvPy) {
        $chk = Invoke-ProcessAsync $venvPy '-m pip --version' $dst
        if ($chk.Code -eq 0) {
            Write-Log "Reusing existing healthy .venv"
            return $venvPy
        }
        Write-Log "Existing .venv is broken; recreating..."
        Remove-Item -Path $venvDir -Recurse -Force -ErrorAction SilentlyContinue
        Start-Sleep -Milliseconds 300
    }

    # 2. Standard venv creation
    $r = Invoke-ProcessAsync $pyExe "-m venv `"$venvDir`"" $dst
    if ($r.Code -eq 0 -and (Test-Path $venvPy)) {
        return $venvPy
    }

    # 3. Fallback: venv --without-pip + bootstrap get-pip.py (fixes ensurepip antivirus/permission blocks)
    Write-Log "Standard venv failed; trying --without-pip + get-pip.py"
    Remove-Item -Path $venvDir -Recurse -Force -ErrorAction SilentlyContinue
    $r2 = Invoke-ProcessAsync $pyExe "-m venv --without-pip `"$venvDir`"" $dst
    if ($r2.Code -eq 0 -and (Test-Path $venvPy)) {
        [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
        $getPip = Join-Path $env:TEMP 'get-pip.py'
        $wc = New-Object System.Net.WebClient
        $t = $wc.DownloadFileTaskAsync('https://bootstrap.pypa.io/get-pip.py', $getPip)
        while (-not $t.IsCompleted) { Pump-UI; Start-Sleep -Milliseconds 40 }
        if (-not $t.IsFaulted) {
            $rPip = Invoke-ProcessAsync $venvPy "`"$getPip`" --no-cache-dir" $dst
            if ($rPip.Code -eq 0) { return $venvPy }
        }
    }

    # 4. Fallback: --copies --system-site-packages
    Write-Log "Trying --copies --system-site-packages"
    Remove-Item -Path $venvDir -Recurse -Force -ErrorAction SilentlyContinue
    $r3 = Invoke-ProcessAsync $pyExe "-m venv --copies --system-site-packages `"$venvDir`"" $dst
    if ($r3.Code -eq 0 -and (Test-Path $venvPy)) {
        return $venvPy
    }

    $detail = ($r.Err, $r2.Err, $r3.Err | Where-Object { $_ } | Select-Object -First 1)
    if ($detail) { $detail = ($detail -split "`n" | Select-Object -Last 1).Trim() }
    throw "Failed to create virtual environment. $detail"
}

function Create-Shortcuts([string]$dst) {
    $pythonw = Join-Path $dst '.venv\Scripts\pythonw.exe'
    if (-not (Test-Path $pythonw)) { $pythonw = Join-Path $dst '.venv\Scripts\python.exe' }
    $entry = Join-Path $dst 'Oculus.pyw'
    $icon = Join-Path $dst $IconRel
    $wsh = New-Object -ComObject WScript.Shell

    $desktopLnk = Join-Path ([Environment]::GetFolderPath('Desktop')) 'Oculus.lnk'
    $startDir = Join-Path ([Environment]::GetFolderPath('Programs')) 'Oculus'
    New-Item -ItemType Directory -Force -Path $startDir | Out-Null
    $startLnk = Join-Path $startDir 'Oculus.lnk'

    foreach ($lnkPath in @($desktopLnk, $startLnk)) {
        $sc = $wsh.CreateShortcut($lnkPath)
        $sc.TargetPath = $pythonw
        $sc.Arguments = "`"$entry`""
        $sc.WorkingDirectory = $dst
        $sc.IconLocation = "$icon,0"
        $sc.Description = 'Oculus — AI Screen Context Assistant'
        $sc.Save()
    }

    $regPath = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\Oculus'
    New-Item -Path $regPath -Force | Out-Null
    $uninstallCmd = "powershell.exe -NoProfile -ExecutionPolicy Bypass -File `"$dst\installer\Uninstall_Oculus.ps1`""
    Set-ItemProperty -Path $regPath -Name 'DisplayName' -Value 'Oculus'
    Set-ItemProperty -Path $regPath -Name 'DisplayVersion' -Value '9.0.0'
    Set-ItemProperty -Path $regPath -Name 'Publisher' -Value 'Oculus'
    Set-ItemProperty -Path $regPath -Name 'DisplayIcon' -Value $icon
    Set-ItemProperty -Path $regPath -Name 'InstallLocation' -Value $dst
    Set-ItemProperty -Path $regPath -Name 'UninstallString' -Value $uninstallCmd
    Set-ItemProperty -Path $regPath -Name 'NoModify' -Value 1 -Type DWord
    Set-ItemProperty -Path $regPath -Name 'NoRepair' -Value 1 -Type DWord
}

if ($Silent) {
    Stop-RunningOculus
    $py = Find-Python
    if (-not $py) { $py = Install-PythonAuto }
    Copy-OculusFiles $SourceRoot $InstallDir
    $vpy = Ensure-Venv $py $InstallDir
    $pipArgs = "-m pip install --no-cache-dir --disable-pip-version-check --no-input --retries 2 --timeout 25 --prefer-binary -r `"$(Join-Path $InstallDir 'requirements.txt')`""
    $r = Invoke-ProcessAsync $vpy $pipArgs $InstallDir 1200
    if ($r.Code -ne 0) { throw "Dependency install failed: $($r.Err)" }
    if ($WithQwen) {
        $qArgs = "-m pip install --no-cache-dir --disable-pip-version-check --no-input --retries 2 --timeout 25 -r `"$(Join-Path $InstallDir 'requirements-qwen.txt')`""
        $qInstall = Invoke-ProcessAsync $vpy $qArgs $InstallDir 1200
        if ($qInstall.Code -ne 0) { throw "Optional Qwen dependencies failed to install: $($qInstall.Err)" }
    }
    Create-Shortcuts $InstallDir
    Write-Host "Oculus v9.0 installed to $InstallDir"
    exit 0
}

Add-Type -AssemblyName PresentationFramework, PresentationCore, WindowsBase

$logoPath = Join-Path $SourceRoot 'assets\brand\oculus-icon-256.png'
$logoUri = if (Test-Path $logoPath) { (New-Object System.Uri($logoPath)).AbsoluteUri } else { '' }

[xml]$xaml = @"
<Window xmlns="http://schemas.microsoft.com/winfx/2006/xaml/presentation"
        xmlns:x="http://schemas.microsoft.com/winfx/2006/xaml"
        Title="Oculus Setup" Width="470" Height="350"
        WindowStartupLocation="CenterScreen" WindowStyle="None"
        AllowsTransparency="True" Background="Transparent" ResizeMode="NoResize">
    <Border CornerRadius="24" Background="#F50B0D13" BorderBrush="#33FFFFFF" BorderThickness="1">
        <Border.Effect>
            <DropShadowEffect BlurRadius="30" ShadowDepth="8" Opacity="0.58" Color="#000000"/>
        </Border.Effect>
        <Grid Margin="28">
            <Grid.RowDefinitions>
                <RowDefinition Height="Auto"/>
                <RowDefinition Height="*"/>
                <RowDefinition Height="Auto"/>
            </Grid.RowDefinitions>

            <Grid Grid.Row="0">
                <TextBlock Text="OCULUS SETUP · v9.0" Foreground="#8E93A2" FontSize="11" FontWeight="SemiBold"
                           VerticalAlignment="Center" FontFamily="Segoe UI Variable, Segoe UI"/>
                <Button Name="CloseBtn" Content="×" Width="30" Height="30" HorizontalAlignment="Right"
                        Background="#18FFFFFF" Foreground="#F5F7FA" BorderBrush="#26FFFFFF"
                        BorderThickness="1" Cursor="Hand" FontSize="15"/>
            </Grid>

            <StackPanel Grid.Row="1" VerticalAlignment="Center" HorizontalAlignment="Center" Width="390">
                <Image Name="LogoImg" Width="74" Height="74" Margin="0,0,0,14" Source="$logoUri"/>
                <TextBlock Name="TitleText" Text="Installing Oculus" Foreground="#FFFFFF"
                           FontSize="22" FontWeight="Bold" HorizontalAlignment="Center"
                           FontFamily="Segoe UI Variable Display, Segoe UI"/>
                <TextBlock Name="StatusText" Text="Preparing automatic installation…" Foreground="#9BA3B4"
                           FontSize="13" HorizontalAlignment="Center" Margin="0,6,0,22"
                           TextWrapping="Wrap" TextAlignment="Center" FontFamily="Segoe UI Variable, Segoe UI"/>
                <Border CornerRadius="4" Height="6" Background="#22FFFFFF" ClipToBounds="True">
                    <ProgressBar Name="Progress" Height="6" Minimum="0" Maximum="100" Value="8"
                                 Foreground="#EAECEF" Background="Transparent" BorderThickness="0"/>
                </Border>
            </StackPanel>

            <StackPanel Grid.Row="2" Orientation="Horizontal" HorizontalAlignment="Right">
                <Button Name="LaunchBtn" Content="Launch Oculus" Padding="20,9" Visibility="Collapsed"
                        Background="#F5F7FA" Foreground="#0A0B0F" FontWeight="SemiBold"
                        BorderThickness="0" Cursor="Hand" FontFamily="Segoe UI Variable, Segoe UI"/>
            </StackPanel>
        </Grid>
    </Border>
</Window>
"@

$reader = New-Object System.Xml.XmlNodeReader $xaml
$window = [Windows.Markup.XamlReader]::Load($reader)
$closeBtn = $window.FindName('CloseBtn')
$titleText = $window.FindName('TitleText')
$statusText = $window.FindName('StatusText')
$progress = $window.FindName('Progress')
$launchBtn = $window.FindName('LaunchBtn')
$script:installStatusText = $statusText
$script:installPhase = $null

$window.Add_MouseLeftButtonDown({ $window.DragMove() })
$closeBtn.Add_Click({ $window.Close() })
$launchBtn.Add_Click({
    $pythonw = Join-Path $InstallDir '.venv\Scripts\pythonw.exe'
    $entry = Join-Path $InstallDir 'Oculus.pyw'
    Start-Process -FilePath $pythonw -ArgumentList "`"$entry`"" -WorkingDirectory $InstallDir
    $window.Close()
})

$timer = New-Object System.Windows.Threading.DispatcherTimer
$timer.Interval = [TimeSpan]::FromMilliseconds(180)
$script:step = 0
$script:pythonExe = $null
$script:venvPy = $null

$timer.Add_Tick({
    $timer.Stop()
    try {
        switch ($script:step) {
            0 {
                $statusText.Text = 'Checking running instances & Python 3.10–3.12…'
                $progress.Value = 12
                Pump-UI
                Stop-RunningOculus
                $script:pythonExe = Find-Python
                if (-not $script:pythonExe) {
                    $statusText.Text = 'Downloading & installing Python 3.12 automatically (one-time)…'
                    $progress.Value = 22
                    Pump-UI
                    $script:pythonExe = Install-PythonAuto
                }
                $script:step = 1; $timer.Start()
            }
            1 {
                $statusText.Text = 'Copying Oculus application files…'
                $progress.Value = 36
                Pump-UI
                Copy-OculusFiles $SourceRoot $InstallDir
                $script:step = 2; $timer.Start()
            }
            2 {
                $statusText.Text = 'Setting up isolated Python environment…'
                $progress.Value = 52
                Pump-UI
                $script:venvPy = Ensure-Venv $script:pythonExe $InstallDir
                $script:step = 3; $timer.Start()
            }
            3 {
                $script:installPhase = 'Installing required packages'
                $statusText.Text = 'Installing required packages… this can take several minutes.'
                $progress.Value = 72
                $progress.IsIndeterminate = $true
                Pump-UI
                $reqPath = Join-Path $InstallDir 'requirements.txt'
                $pipArgs = "-m pip install --no-cache-dir --disable-pip-version-check --no-input --retries 2 --timeout 25 --prefer-binary -r `"$reqPath`""
                $r = Invoke-ProcessAsync $script:venvPy $pipArgs $InstallDir 1200
                if ($r.Code -ne 0) {
                    $errLine = (($r.Err + "`n" + $r.Out) -split "`n" | Where-Object { $_.Trim() } | Select-Object -Last 2) -join ' '
                    throw "Dependency install failed: $errLine"
                }
                if ($WithQwen) {
                    $statusText.Text = 'Installing optional local Qwen dependencies…'
                    Pump-UI
                    $qReq = Join-Path $InstallDir 'requirements-qwen.txt'
                    $qArgs = "-m pip install --no-cache-dir --disable-pip-version-check --no-input --retries 2 --timeout 25 -r `"$qReq`""
                    $qInstall = Invoke-ProcessAsync $script:venvPy $qArgs $InstallDir 1200
                    if ($qInstall.Code -ne 0) { throw "Optional Qwen dependencies failed: $($qInstall.Err)" }
                }
                $script:installPhase = $null
                $script:step = 4; $timer.Start()
            }
            4 {
                $statusText.Text = 'Creating Desktop & Start Menu icons…'
                $progress.IsIndeterminate = $false
                $progress.Value = 94
                Pump-UI
                Create-Shortcuts $InstallDir
                $progress.Value = 100
                $titleText.Text = 'Oculus v9.0 is ready'
                $statusText.Text = 'All dependencies installed. Desktop & Start Menu shortcuts are ready.'
                $launchBtn.Visibility = 'Visible'
            }
        }
    } catch {
        Write-Log "ERROR: $($_.Exception.Message)"
        $script:installPhase = $null
        $progress.IsIndeterminate = $false
        $titleText.Text = 'Installation paused'
        $statusText.Text = $_.Exception.Message
        $progress.Foreground = '#FF453A'
    }
})

$window.Add_ContentRendered({ $timer.Start() })
$window.ShowDialog() | Out-Null
