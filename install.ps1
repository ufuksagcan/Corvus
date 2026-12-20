<#
.SYNOPSIS
    Installs Corvus on Windows and starts it.

.DESCRIPTION
    One command, from a PowerShell window:

        irm https://raw.githubusercontent.com/ufuksagcan/Corvus/main/install.ps1 | iex

    or, from a clone of the repository:

        powershell -ExecutionPolicy Bypass -File .\install.ps1

    What it does:
      1. Gets the code (git clone, or the zip from GitHub if git is missing) into %USERPROFILE%\Corvus.
      2. Finds Python 3.10-3.13, or installs Python 3.12 with winget (winget asks you first).
      3. Creates a virtual environment in .venv inside the Corvus folder.
      4. Installs PyTorch (CUDA build if an NVIDIA GPU is found) and requirements.txt.
      5. Downloads the models (about 11 GB, resumes if interrupted).
      6. Adds a desktop and Start menu shortcut.
      7. Starts Corvus.

    Running it again is safe: it updates the code with git pull and skips what is already installed.

    Settings when run with irm | iex (set before the command):
        $env:CORVUS_DIR = "D:\Corvus"     # install folder
        $env:CORVUS_SKIP_MODELS = "1"     # models download on first start instead
        $env:CORVUS_NO_SHORTCUT = "1"
        $env:CORVUS_NO_START = "1"
#>
[CmdletBinding()]
param(
    [string]$InstallDir = $env:CORVUS_DIR,
    [switch]$SkipModels,
    [switch]$NoShortcut,
    [switch]$NoStart
)

$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"   # Invoke-WebRequest is much faster without the progress bar

# Pinned in the first lines of requirements.txt.
$TorchVersion = "2.14.0"
$TorchvisionVersion = "0.29.0"
$TorchCudaIndex = "https://download.pytorch.org/whl/cu130"
$TorchCpuIndex = "https://download.pytorch.org/whl/cpu"
$MinDriverMajor = 580   # CUDA 13 builds of PyTorch need NVIDIA driver 580 or newer

$RepoUrl = "https://github.com/ufuksagcan/Corvus"
$ZipUrl = "$RepoUrl/archive/refs/heads/main.zip"

if ($env:CORVUS_SKIP_MODELS -eq "1") { $SkipModels = $true }
if ($env:CORVUS_NO_SHORTCUT -eq "1") { $NoShortcut = $true }
if ($env:CORVUS_NO_START -eq "1") { $NoStart = $true }

function Step($text) { Write-Host ""; Write-Host "==> $text" -ForegroundColor Cyan }
function Info($text) { Write-Host "    $text" }
function Warn($text) { Write-Host "    WARNING: $text" -ForegroundColor Yellow }
function Fail($text) {
    Write-Host ""
    Write-Host "Corvus could not be installed: $text" -ForegroundColor Red
    # Throw instead of exit, so that a window opened with irm | iex stays open and shows the message.
    throw "Corvus install stopped."
}

function Invoke-Checked {
    # Runs a native command and stops if it fails (native commands do not throw on their own).
    param([string]$Exe, [string[]]$Arguments, [string]$What)
    & $Exe @Arguments
    if ($LASTEXITCODE -ne 0) { Fail "$What failed (exit code $LASTEXITCODE)." }
}

function Update-PathFromRegistry {
    $machine = [Environment]::GetEnvironmentVariable("Path", "Machine")
    $user = [Environment]::GetEnvironmentVariable("Path", "User")
    $env:Path = "$machine;$user"
}

# --- 0. Checks ------------------------------------------------------------------------------------

if ($env:OS -ne "Windows_NT") {
    Fail "Corvus runs only on Windows (it controls the screen through Windows UI Automation)."
}
if (-not [Environment]::Is64BitOperatingSystem) {
    Fail "Corvus needs 64-bit Windows."
}

Write-Host "Corvus installer" -ForegroundColor Green

# --- 1. Code --------------------------------------------------------------------------------------

Step "Getting the code"
$here = $PSScriptRoot
if ($here -and (Test-Path (Join-Path $here "app.py")) -and (Test-Path (Join-Path $here "requirements.txt"))) {
    # Run from inside a clone: install right here.
    $InstallDir = $here
    Info "Using this folder: $InstallDir"
}
else {
    if (-not $InstallDir) { $InstallDir = Join-Path $env:USERPROFILE "Corvus" }
    $git = Get-Command git -ErrorAction SilentlyContinue
    if (Test-Path (Join-Path $InstallDir ".git")) {
        Info "Updating $InstallDir"
        if ($git) {
            & git -C $InstallDir pull --ff-only
            if ($LASTEXITCODE -ne 0) { Warn "git pull failed; continuing with the code that is already there." }
        }
    }
    elseif (Test-Path (Join-Path $InstallDir "app.py")) {
        Info "Corvus is already in $InstallDir; keeping it as it is."
    }
    elseif ((Test-Path $InstallDir) -and (Get-ChildItem $InstallDir -Force | Select-Object -First 1)) {
        Fail "$InstallDir exists and is not empty. Set `$env:CORVUS_DIR to another folder and run the command again."
    }
    elseif ($git) {
        Invoke-Checked git @("clone", "--depth", "1", "$RepoUrl.git", $InstallDir) "git clone"
    }
    else {
        Info "git not found; downloading the zip from GitHub."
        $zip = Join-Path $env:TEMP "corvus-main.zip"
        $unpack = Join-Path $env:TEMP ("corvus-" + [guid]::NewGuid().ToString("N"))
        Invoke-WebRequest -Uri $ZipUrl -OutFile $zip -UseBasicParsing
        Expand-Archive -Path $zip -DestinationPath $unpack
        $inner = Get-ChildItem $unpack -Directory | Select-Object -First 1
        New-Item -ItemType Directory -Force -Path (Split-Path $InstallDir -Parent) | Out-Null
        Move-Item -Path $inner.FullName -Destination $InstallDir
        Remove-Item $zip, $unpack -Recurse -Force -ErrorAction SilentlyContinue
    }
}
Set-Location $InstallDir

# --- 2. Python ------------------------------------------------------------------------------------

function Find-Python {
    # Returns the path of a 64-bit Python 3.10-3.13, preferring 3.12.
    $candidates = @()
    if (Get-Command py -ErrorAction SilentlyContinue) {
        foreach ($v in @("3.12", "3.13", "3.11", "3.10")) { $candidates += , @("py", "-$v") }
    }
    if (Get-Command python -ErrorAction SilentlyContinue) { $candidates += , @("python") }
    foreach ($c in $candidates) {
        $exe = $c[0]
        $args1 = @()
        if ($c.Count -gt 1) { $args1 = $c[1..($c.Count - 1)] }
        try {
            $out = & $exe @args1 -c "import sys, struct; print(sys.executable); print('%d.%d' % sys.version_info[:2]); print(struct.calcsize('P') * 8)" 2>$null
        }
        catch { continue }
        if ($LASTEXITCODE -ne 0 -or -not $out -or $out.Count -lt 3) { continue }
        $path, $ver, $bits = $out[0], $out[1], $out[2]
        $minor = [int]($ver.Split(".")[1])
        if ($ver.StartsWith("3.") -and $minor -ge 10 -and $minor -le 13 -and $bits -eq "64") { return $path }
    }
    return $null
}

Step "Finding Python 3.10-3.13 (64-bit)"
$python = Find-Python
if (-not $python) {
    if (-not (Get-Command winget -ErrorAction SilentlyContinue)) {
        Fail "Python 3.12 is needed. Install it from https://www.python.org/downloads/ and run the command again."
    }
    Info "Not found. Installing Python 3.12 with winget (it may ask you to accept its terms)."
    & winget install --exact --id Python.Python.3.12 --scope user
    Update-PathFromRegistry
    $python = Find-Python
    if (-not $python) {
        Fail "Python was not found after installing. Close this window, open a new PowerShell window and run the command again."
    }
}
Info "Using $python"

# --- 3. Virtual environment -----------------------------------------------------------------------

Step "Creating the virtual environment (.venv)"
$venvPython = Join-Path $InstallDir ".venv\Scripts\python.exe"
if (-not (Test-Path $venvPython)) {
    Invoke-Checked $python @("-m", "venv", (Join-Path $InstallDir ".venv")) "Creating .venv"
}
else {
    Info "Already there."
}
Invoke-Checked $venvPython @("-m", "pip", "install", "--upgrade", "pip", "--quiet") "Updating pip"

# --- 4. PyTorch and requirements ------------------------------------------------------------------

Step "Checking the GPU"
$gpu = $null
if (Get-Command nvidia-smi -ErrorAction SilentlyContinue) {
    try {
        # Quoted: unquoted commas would make PowerShell split the argument.
        $line = & nvidia-smi "--query-gpu=name,driver_version,memory.total" "--format=csv,noheader,nounits" 2>$null |
            Select-Object -First 1
    }
    catch { $line = $null }
    if ($line) {
        $parts = $line.Split(",") | ForEach-Object { $_.Trim() }
        $gpu = @{ Name = $parts[0]; Driver = $parts[1]; MemoryMB = [int]$parts[2] }
    }
}
if ($gpu) {
    Info "$($gpu.Name), driver $($gpu.Driver), $([math]::Round($gpu.MemoryMB / 1024, 1)) GB VRAM"
    if ([int]($gpu.Driver.Split(".")[0]) -lt $MinDriverMajor) {
        Warn "PyTorch's CUDA 13 build needs NVIDIA driver $MinDriverMajor or newer. Update the driver if Corvus says it cannot see the GPU."
    }
    if ($gpu.MemoryMB -lt 7500) {
        Warn "The language model needs about 6.5 GB of VRAM; with less it will spill into system memory and run slowly."
    }
    $torchIndex = $TorchCudaIndex
}
else {
    Warn "No NVIDIA GPU found. Corvus will install, but the language model runs very slowly on the CPU."
    $torchIndex = $TorchCpuIndex
}

Step "Installing PyTorch $TorchVersion (a few GB, this takes a while)"
Invoke-Checked $venvPython @("-m", "pip", "install", "torch==$TorchVersion", "torchvision==$TorchvisionVersion",
    "--index-url", $torchIndex) "Installing PyTorch"

Step "Installing the other packages (requirements.txt)"
Invoke-Checked $venvPython @("-m", "pip", "install", "-r", (Join-Path $InstallDir "requirements.txt")) "Installing requirements"

# --- 5. Models ------------------------------------------------------------------------------------

if ($SkipModels) {
    Step "Skipping the model download; Corvus downloads the models on first start."
}
else {
    Step "Downloading the models (about 11 GB; if it stops, run the command again to resume)"
    & $venvPython (Join-Path $InstallDir "data_fetcher.py")
    if ($LASTEXITCODE -ne 0) { Warn "The model download did not finish. Corvus will try again on first start." }
}

# --- 6. Shortcut ----------------------------------------------------------------------------------

if (-not $NoShortcut) {
    Step "Adding a desktop and Start menu shortcut"
    & $venvPython (Join-Path $InstallDir "kisayol_olustur.py")
    if ($LASTEXITCODE -ne 0) { Warn "The shortcut could not be created. Start Corvus with baslat.bat instead." }
}

# --- 7. Start -------------------------------------------------------------------------------------

Write-Host ""
Write-Host "Corvus is installed in $InstallDir" -ForegroundColor Green
Write-Host "Start it later from the desktop shortcut, or with baslat.bat in that folder."

if (-not $NoStart) {
    Step "Starting Corvus (the window opens now; the model takes a minute to load)"
    $venvPythonw = Join-Path $InstallDir ".venv\Scripts\pythonw.exe"
    Start-Process -FilePath $venvPythonw -ArgumentList "`"$(Join-Path $InstallDir 'app.py')`"" -WorkingDirectory $InstallDir
}
