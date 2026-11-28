$ErrorActionPreference = "Stop"
Set-Location (Split-Path -Parent $PSScriptRoot)
$python = Join-Path (Get-Location) ".venv\Scripts\python.exe"
if (-not (Test-Path $python)) { throw "Virtual environment not found. Run .\scripts\setup_windows.ps1 first." }
if (-not (Test-Path .env)) { throw ".env is missing. Copy .env.example to .env and configure APP_TOKEN and GOOGLE_API_KEY." }
& $python scripts/preflight.py
if ($LASTEXITCODE -ne 0) { throw "Preflight failed. Fix the missing prerequisites shown above before starting UGC Engine." }
Write-Host "Starting UGC Engine at http://127.0.0.1:8080 (local machine only). Press Ctrl+C to stop."
& $python -m uvicorn ugc_engine.api:app --host 127.0.0.1 --port 8080 --workers 1
if ($LASTEXITCODE -ne 0) { throw "UGC Engine stopped with exit code $LASTEXITCODE." }
