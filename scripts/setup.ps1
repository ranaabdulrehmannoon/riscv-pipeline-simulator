# One-time setup: creates the backend virtualenv and installs all dependencies.
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot

# Native tools may write warnings to stderr; success is decided by the exit code only.
function Invoke-Native([string]$description, [scriptblock]$action) {
    $previous = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    try { & $action 2>&1 | ForEach-Object { "$_" } } finally { $ErrorActionPreference = $previous }
    if ($LASTEXITCODE -ne 0) { throw "$description failed (exit code $LASTEXITCODE)." }
}

Push-Location (Join-Path $root 'backend')
try {
    if (-not (Test-Path '.venv')) { Invoke-Native 'Virtualenv creation' { python -m venv .venv } }
    Invoke-Native 'pip upgrade' { & .\.venv\Scripts\python.exe -m pip install --upgrade pip }
    Invoke-Native 'Backend dependency installation' { & .\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt }
} finally { Pop-Location }

Push-Location (Join-Path $root 'frontend')
try {
    Invoke-Native 'Frontend dependency installation' { npm ci }
    Invoke-Native 'Playwright browser installation' { npx playwright install chromium }
} finally { Pop-Location }

Write-Host 'Setup complete.'
