# NeuroShell Windows Installer
# Run: powershell -ExecutionPolicy Bypass -File install_windows.ps1

param(
    [string]$InstallDir = "$env:LOCALAPPDATA\NeuroShell",
    [switch]$AddToPath = $true,
    [switch]$CreateShortcut = $true
)

$ErrorActionPreference = "Stop"
$ProgressPreference    = "SilentlyContinue"

Write-Host "╔══════════════════════════════════════╗" -ForegroundColor Cyan
Write-Host "║       NeuroShell Windows Installer    ║" -ForegroundColor Cyan
Write-Host "╚══════════════════════════════════════╝" -ForegroundColor Cyan
Write-Host ""

# ── Check Python ─────────────────────────────────────────────────────────────
try {
    $pyVersion = python --version 2>&1
    Write-Host "✓ Python found: $pyVersion" -ForegroundColor Green
} catch {
    Write-Host "✗ Python 3.11+ is required. Download from https://python.org" -ForegroundColor Red
    exit 1
}

# ── Create install directory ─────────────────────────────────────────────────
if (-not (Test-Path $InstallDir)) {
    New-Item -ItemType Directory -Path $InstallDir | Out-Null
}
Write-Host "✓ Install directory: $InstallDir" -ForegroundColor Green

# ── Install via pip ───────────────────────────────────────────────────────────
Write-Host "Installing NeuroShell..." -ForegroundColor Cyan
pip install neuroshell --target $InstallDir --upgrade
if ($LASTEXITCODE -ne 0) {
    Write-Host "✗ pip install failed" -ForegroundColor Red
    exit 1
}
Write-Host "✓ NeuroShell installed" -ForegroundColor Green

# ── Add to PATH ───────────────────────────────────────────────────────────────
if ($AddToPath) {
    $currentPath = [Environment]::GetEnvironmentVariable("PATH", "User")
    if ($currentPath -notlike "*$InstallDir*") {
        [Environment]::SetEnvironmentVariable(
            "PATH",
            "$currentPath;$InstallDir\Scripts",
            "User"
        )
        Write-Host "✓ Added to PATH (restart terminal to apply)" -ForegroundColor Green
    }
}

# ── Create .env if missing ────────────────────────────────────────────────────
$envFile = "$env:USERPROFILE\.neuroshell.env"
if (-not (Test-Path $envFile)) {
    @"
NEUROSHELL_ENV=development
NEUROSHELL_LOG_LEVEL=INFO
ANTHROPIC_API_KEY=
PBAC_ENABLED=true
NEUROPAUSE_ENABLED=true
"@ | Set-Content $envFile
    Write-Host "✓ Created ~/.neuroshell.env — add your ANTHROPIC_API_KEY" -ForegroundColor Yellow
}

Write-Host ""
Write-Host "╔══════════════════════════════════════╗" -ForegroundColor Green
Write-Host "║   NeuroShell installed successfully!  ║" -ForegroundColor Green
Write-Host "╚══════════════════════════════════════╝" -ForegroundColor Green
Write-Host ""
Write-Host "Run: neuro doctor" -ForegroundColor Cyan
Write-Host "Run: neuro run `"show files`"" -ForegroundColor Cyan
