# =============================================================================
# Cloud-Reaper — Windows installer build script
# =============================================================================
# Prerequisites:
#   - Python 3.12+ with the project venv (venv\Scripts\python.exe)
#   - Go 1.26+               (only needed if bin\reaper-engine.exe is stale)
#   - Inno Setup 6           (https://jrsoftware.org/isdl.php) — ISCC.exe on PATH
#                             or at "C:\Program Files (x86)\Inno Setup 6\ISCC.exe"
#
# Usage (from repo root, PowerShell):
#   .\installer\build.ps1                # full build
#   .\installer\build.ps1 -SkipGo        # reuse existing bin\reaper-engine.exe
#   .\installer\build.ps1 -SkipPyInstaller# reuse existing dist\CloudReaper\
# =============================================================================
[CmdletBinding()]
param(
    [switch]$SkipGo,
    [switch]$SkipPyInstaller,
    [string]$Version = "1.0.0"
)

$ErrorActionPreference = "Stop"
$RepoRoot   = Split-Path -Parent $PSScriptRoot
$VenvPython = Join-Path $RepoRoot "venv\Scripts\python.exe"
$GoBinary   = Join-Path $RepoRoot "bin\reaper-engine.exe"
$DistDir    = Join-Path $RepoRoot "dist\CloudReaper"

Push-Location $RepoRoot
try {
    # ------------------------------------------------------------------
    # 1. Go performance engine
    # ------------------------------------------------------------------
    if (-not $SkipGo) {
        Write-Host "==> Building Go engine..." -ForegroundColor Cyan
        New-Item -ItemType Directory -Force -Path (Join-Path $RepoRoot "bin") | Out-Null
        Push-Location (Join-Path $RepoRoot "src\engine-go")
        try {
            go build -tags cli -ldflags="-s -w" -o (Join-Path $RepoRoot "bin\reaper-engine.exe") .
        } finally { Pop-Location }
    }
    if (-not (Test-Path $GoBinary)) { throw "Go engine not found at $GoBinary (run without -SkipGo)" }

    # ------------------------------------------------------------------
    # 2. Python bundle via PyInstaller
    # ------------------------------------------------------------------
    if (-not $SkipPyInstaller) {
        Write-Host "==> Building Python bundle (PyInstaller)..." -ForegroundColor Cyan
        & $VenvPython -m pip install --quiet --upgrade pyinstaller
        if ($LASTEXITCODE -ne 0) { throw "pip install pyinstaller failed" }
        & $VenvPython -m PyInstaller --noconfirm --clean `
            --distpath (Join-Path $RepoRoot "dist") `
            --workpath (Join-Path $RepoRoot "build") `
            (Join-Path $RepoRoot "packaging\cloud_reaper.spec")
        if ($LASTEXITCODE -ne 0) { throw "PyInstaller build failed" }
    }
    if (-not (Test-Path (Join-Path $DistDir "CloudReaper.exe"))) {
        throw "PyInstaller output missing at $DistDir\CloudReaper.exe"
    }

    # Stage the Go binary next to the payload so the .iss can pick it up.
    # (The .iss reads ..\bin\reaper-engine.exe directly, so nothing to copy.)

    # ------------------------------------------------------------------
    # 3. Inno Setup compile
    # ------------------------------------------------------------------
    $iscc = (Get-Command ISCC.exe -ErrorAction SilentlyContinue).Source
    if (-not $iscc) { $iscc = "C:\Program Files (x86)\Inno Setup 6\ISCC.exe" }
    if (-not (Test-Path $iscc)) { $iscc = "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe" }
    if (-not (Test-Path $iscc)) {
        throw "Inno Setup 6 not found. Install it from https://jrsoftware.org/isdl.php"
    }

    Write-Host "==> Compiling installer with Inno Setup..." -ForegroundColor Cyan
    & $iscc /DMyAppVersion=$Version (Join-Path $RepoRoot "installer\CloudReaper.iss")
    if ($LASTEXITCODE -ne 0) { throw "ISCC failed with exit code $LASTEXITCODE" }

    $installer = Join-Path $RepoRoot "dist-installer\CloudReaper-Setup-$Version.exe"
    Write-Host ""
    Write-Host "Done! Installer: $installer" -ForegroundColor Green
} finally {
    Pop-Location
}
