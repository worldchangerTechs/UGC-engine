$ErrorActionPreference = "Stop"
Set-Location (Split-Path -Parent $PSScriptRoot)
if (-not (Get-Command py -ErrorAction SilentlyContinue)) { throw "Python launcher 'py' not found. Install Python 3.11+ and enable PATH." }
$pythonVersion = & py -3 -c "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}')"
if ([version]$pythonVersion -lt [version]"3.11") { throw "Python 3.11+ required. Detected $pythonVersion" }
if (-not (Test-Path .venv)) { & py -3 -m venv .venv }
& .venv\Scripts\python.exe -m pip install --upgrade pip
if ($LASTEXITCODE -ne 0) { throw "pip upgrade failed (exit code $LASTEXITCODE). Check your internet connection and Python installation." }
& .venv\Scripts\python.exe -m pip install -r requirements.txt
if ($LASTEXITCODE -ne 0) { throw "Dependency installation failed (exit code $LASTEXITCODE). Review the pip error above; do not start the server yet." }
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
$envText = Get-Content .env -Raw
if ($envText -match 'APP_TOKEN=change-me') {
  $randomBytes = New-Object byte[] 48
  $rng = [Security.Cryptography.RandomNumberGenerator]::Create()
  try { $rng.GetBytes($randomBytes) } finally { $rng.Dispose() }
  $token = [Convert]::ToBase64String($randomBytes).TrimEnd('=').Replace('+','-').Replace('/','_')
  $envText = $envText -replace 'APP_TOKEN=change-me', "APP_TOKEN=$token"
  # Write UTF-8 without a BOM so python-dotenv reads the file consistently
  [System.IO.File]::WriteAllText((Join-Path (Get-Location) ".env"), $envText, (New-Object System.Text.UTF8Encoding($false)))
  Write-Host "Generated a random APP_TOKEN and saved it to .env"
}
Write-Host "\nSetup finished. Edit .env to add provider keys, then run scripts/preflight.py."
Write-Host "Activate with: .\.venv\Scripts\Activate.ps1"
Write-Host "Install FFmpeg separately and ensure ffmpeg.exe and ffprobe.exe are on PATH."
