# Expose your local ClipMind AI website worldwide instantly with a free HTTPS URL
# using Cloudflare Quick Tunnel (no account or router port-forwarding needed).
$ErrorActionPreference = "Stop"
$Root   = Split-Path -Parent $MyInvocation.MyCommand.Path
$Tools  = Join-Path $Root "tools"
$CfExe  = Join-Path $Tools "cloudflared.exe"

Write-Host "=== ClipMind AI - Instant Worldwide HTTPS Link ===" -ForegroundColor Cyan

# 1) Find or download official cloudflared binary
$cmd = Get-Command cloudflared -ErrorAction SilentlyContinue
if ($cmd) {
  $CfBin = $cmd.Source
} elseif (Test-Path $CfExe) {
  $CfBin = $CfExe
} else {
  New-Item -ItemType Directory -Force -Path $Tools | Out-Null
  Write-Host "Downloading official Cloudflare Tunnel (cloudflared.exe)..." -ForegroundColor Yellow
  Invoke-WebRequest -Uri "https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-windows-amd64.exe" -OutFile $CfExe
  $CfBin = $CfExe
}

# 2) Ensure local server is running on port 8000
$listening = Get-NetTCPConnection -LocalPort 8000 -State Listen -ErrorAction SilentlyContinue
if (-not $listening) {
  Write-Host "Starting ClipMind AI local server on port 8000..." -ForegroundColor Yellow
  Start-Process powershell -ArgumentList "-ExecutionPolicy", "Bypass", "-File", (Join-Path $Root "start-local.ps1")
  Start-Sleep -Seconds 4
}

Write-Host ""
Write-Host "Opening worldwide HTTPS tunnel to http://localhost:8000 ..." -ForegroundColor Green
Write-Host "IMPORTANT: Copy the https://....trycloudflare.com URL printed below and add:" -ForegroundColor Yellow
Write-Host "  https://<that-domain>/api/auth/callback" -ForegroundColor White
Write-Host "to your Google Cloud OAuth Authorized Redirect URIs to sign in from anywhere!" -ForegroundColor Yellow
Write-Host "For a permanent 24/7 URL that never changes, deploy free to Render / Railway / Fly.io (see README.md)." -ForegroundColor DarkGray
Write-Host ""

& $CfBin tunnel --url http://localhost:8000
