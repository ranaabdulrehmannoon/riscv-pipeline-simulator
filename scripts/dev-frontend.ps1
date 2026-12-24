# Start the Vite dev server on http://localhost:5173 (proxies /api to the backend)
$ErrorActionPreference = 'Stop'
Set-Location (Join-Path (Split-Path -Parent $PSScriptRoot) 'frontend')
npm run dev
