# One-time setup for Windows (PowerShell): Python virtualenv, backend dependencies, frontend build.
$ErrorActionPreference = "Stop"
Set-Location (Join-Path $PSScriptRoot "..")

$python = if ($env:PYTHON) { $env:PYTHON } else { "py" }
$pyArgs = if ($python -eq "py") { @("-3.12") } else { @() }
& $python @pyArgs -c "import sys; sys.exit(0 if sys.version_info >= (3, 12) else 'Python 3.12+ is required')"
if (-not (Get-Command node -ErrorAction SilentlyContinue)) { throw "Node.js 18+ is required (https://nodejs.org)" }

if (-not (Test-Path ".venv")) { & $python @pyArgs -m venv .venv }
& .\.venv\Scripts\python.exe -m pip install --upgrade pip | Out-Null
& .\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt -r backend\requirements-dev.txt

Push-Location frontend
npm ci
npm run build
Pop-Location

if (-not (Test-Path ".env")) { Copy-Item .env.example .env }
Write-Host "`nSetup complete. Start AgentForge with: .\scripts\start.ps1"
