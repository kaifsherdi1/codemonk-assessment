# Starts the FastAPI backend on http://localhost:8000
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location "$root\backend"
.\.venv\Scripts\python.exe -m uvicorn app.main:app --port 8000
