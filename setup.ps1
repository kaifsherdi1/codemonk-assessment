# One-time setup on Windows (PowerShell):  .\setup.ps1
# Creates the Python virtual env, installs backend + frontend dependencies and creates backend\.env
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $MyInvocation.MyCommand.Path

Write-Host "== Backend ==" -ForegroundColor Cyan
Set-Location "$root\backend"
if (-not (Test-Path ".venv")) { python -m venv .venv }
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements-lock.txt
if (-not (Test-Path ".env")) { Copy-Item ".env.example" ".env"; Write-Host "Created backend\.env - add your API key(s) there." -ForegroundColor Yellow }

Write-Host "== Frontend ==" -ForegroundColor Cyan
Set-Location "$root\frontend"
npm install

Set-Location $root
Write-Host ""
Write-Host "Done. Next:" -ForegroundColor Green
Write-Host "  1. Put GOOGLE_API_KEY (or GROQ_API_KEY + LLM_PROVIDER=groq) in backend\.env"
Write-Host "  2. Terminal 1:  .\start-backend.ps1"
Write-Host "  3. Terminal 2:  .\start-frontend.ps1   then open http://localhost:5173"
