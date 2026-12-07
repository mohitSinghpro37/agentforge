# Start AgentForge on Windows (PowerShell).
#   .\scripts\start.ps1        backend serves the built UI at http://127.0.0.1:8000
#   .\scripts\start.ps1 -Dev   backend + Vite dev server at http://127.0.0.1:5173
param([switch]$Dev)
$ErrorActionPreference = "Stop"
Set-Location (Join-Path $PSScriptRoot "..")
if (-not (Test-Path ".venv")) { throw "Run .\scripts\setup.ps1 first." }
$py = Join-Path (Get-Location) ".venv\Scripts\python.exe"

if ($Dev) {
  $backend = Start-Process -FilePath $py -ArgumentList "run.py", "--reload" -WorkingDirectory "backend" -PassThru -NoNewWindow
  try {
    Push-Location frontend
    npm run dev
  } finally {
    Pop-Location
    if (-not $backend.HasExited) { Stop-Process -Id $backend.Id }
  }
} else {
  if (-not (Test-Path "frontend\dist\index.html")) { Push-Location frontend; npm run build; Pop-Location }
  Write-Host "AgentForge: http://127.0.0.1:8000  (API docs: /docs)"
  Push-Location backend
  & $py run.py
  Pop-Location
}
