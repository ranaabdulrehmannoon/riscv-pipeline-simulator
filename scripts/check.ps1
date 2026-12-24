# Run every automated quality gate. Exits non-zero on the first failure.
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot

function Invoke-Step([string]$name, [scriptblock]$action) {
    Write-Host "==> $name" -ForegroundColor Cyan
    # Native tools may write warnings to stderr; success is decided by the exit code only.
    # (Windows PowerShell 5.1 would otherwise turn stderr output into a terminating error.)
    $previous = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    try { & $action 2>&1 | ForEach-Object { "$_" } } finally { $ErrorActionPreference = $previous }
    if ($LASTEXITCODE -ne 0) { throw "Step failed: $name (exit code $LASTEXITCODE)" }
}

Push-Location (Join-Path $root 'backend')
try {
    $py = '.\.venv\Scripts\python.exe'
    Invoke-Step 'backend: ruff lint'   { & $py -m ruff check . }
    Invoke-Step 'backend: ruff format' { & $py -m ruff format --check . }
    Invoke-Step 'backend: mypy'        { & $py -m mypy }
    Invoke-Step 'backend: pytest'      { & $py -m pytest }
} finally { Pop-Location }

Push-Location (Join-Path $root 'frontend')
try {
    Invoke-Step 'frontend: typecheck' { npm run -s typecheck }
    Invoke-Step 'frontend: eslint'    { npm run -s lint }
    Invoke-Step 'frontend: prettier'  { npm run -s format:check }
    Invoke-Step 'frontend: vitest'    { npm run -s test }
    Invoke-Step 'frontend: build'     { npm run -s build }
    Invoke-Step 'frontend: playwright e2e' { npm run -s test:e2e }
} finally { Pop-Location }

Write-Host 'All checks passed.' -ForegroundColor Green
