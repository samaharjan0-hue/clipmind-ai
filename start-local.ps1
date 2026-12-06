$ErrorActionPreference = "Stop"
$Root    = Split-Path -Parent $MyInvocation.MyCommand.Path
$Server  = Join-Path $Root "server"
$Web     = Join-Path $Root "web"
$EnvFile = Join-Path $Server ".env"

Write-Host "=== Starting ClipMind AI Studio (Local PC - Full 1080p Mode) ===" -ForegroundColor Cyan

if (-not (Test-Path $EnvFile)) {
  Copy-Item (Join-Path $Server ".env.example") $EnvFile
  Write-Host "Created server\.env from template." -ForegroundColor Yellow
}

# Auto-generate strong SESSION_SECRET if still default
$envRaw = Get-Content $EnvFile -Raw
if ($envRaw -match 'SESSION_SECRET=change-me-to-a-long-random-string') {
  $b = New-Object byte[] 32
  [Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($b)
  $sec = [Convert]::ToBase64String($b) -replace '[+/=]',''
  $envRaw = $envRaw -replace 'SESSION_SECRET=change-me-to-a-long-random-string', "SESSION_SECRET=$sec"
  Set-Content $EnvFile $envRaw -NoNewline
}

if ($envRaw -notmatch 'GOOGLE_CLIENT_ID=\S+' -or $envRaw -notmatch 'GOOGLE_CLIENT_SECRET=\S+') {
  Write-Host ""
  Write-Host "WARNING: GOOGLE_CLIENT_ID or GOOGLE_CLIENT_SECRET is empty in server\.env!" -ForegroundColor Yellow
  Write-Host "Paste your 3 keys (GOOGLE_CLIENT_ID, GOOGLE_CLIENT_SECRET, GEMINI_API_KEY) into:" -ForegroundColor Yellow
  Write-Host "  $EnvFile" -ForegroundColor White
  Write-Host "Then restart start-local.bat to enable Gmail sign-in." -ForegroundColor Yellow
  Write-Host ""
}

$VenvPy = Join-Path $Server ".venv\Scripts\python.exe"
if (-not (Test-Path $VenvPy)) {
  Write-Host "Creating Python virtual environment..."
  python -m venv (Join-Path $Server ".venv")
  & $VenvPy -m pip install -r (Join-Path $Server "requirements.txt")
}

if (-not (Test-Path (Join-Path $Web "dist\index.html"))) {
  Write-Host "Building web UI..."
  Push-Location $Web
  try {
    if (-not (Test-Path "node_modules")) { npm.cmd install }
    npm.cmd run icons
    npm.cmd run build
  } finally {
    Pop-Location
  }
}

$ip = (Get-NetIPAddress -AddressFamily IPv4 | Where-Object {
  $_.IPAddress -notlike "127.*" -and $_.IPAddress -notlike "169.254.*"
} | Select-Object -First 1 -ExpandProperty IPAddress)

Write-Host ""
Write-Host "Website URL:      http://localhost:8000" -ForegroundColor Green
if ($ip) {
  Write-Host "Phone / LAN URL:  http://${ip}:8000" -ForegroundColor Cyan
}
Write-Host "Video Quality:    Full 1080x1920 @ 30fps (Home IP - no cloud bot-blocks)" -ForegroundColor Magenta
Write-Host "Press Ctrl+C to stop the server." -ForegroundColor DarkGray
Write-Host ""

Start-Job -ScriptBlock {
  Start-Sleep -Seconds 2
  Start-Process "http://localhost:8000"
} | Out-Null

Push-Location $Server
try {
  & $VenvPy -m uvicorn app.main:app --host 0.0.0.0 --port 8000
} finally {
  Pop-Location
}
