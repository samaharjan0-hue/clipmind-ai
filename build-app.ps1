param(
  [string]$ServerUrl = ""
)
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
$Web  = Join-Path $Root "web"
$Dist = Join-Path $Root "dist"

Write-Host "=== ClipMind AI - One-Click Android App Builder ===" -ForegroundColor Cyan

if ($ServerUrl) {
  $env:VITE_API_BASE = $ServerUrl.TrimEnd("/")
  Write-Host "Baking cloud server URL into app: $env:VITE_API_BASE" -ForegroundColor Yellow
}

Push-Location $Web
try {
  if (-not (Test-Path "node_modules")) {
    Write-Host "Installing web packages..."
    npm.cmd install
  }
  Write-Host "1/4 Generating app icons..."
  npm.cmd run icons

  Write-Host "2/4 Building production website..."
  npm.cmd run build

  if (-not (Test-Path "android")) {
    Write-Host "3/4 Initializing Capacitor Android project..."
    npx.cmd cap add android
  } else {
    Write-Host "3/4 Syncing website into Android project..."
  }
  npx.cmd cap sync android

  # Ensure deep-link intent filter for Gmail OAuth callback (clipmind://auth)
  $manifest = Join-Path $Web "android\app\src\main\AndroidManifest.xml"
  if (Test-Path $manifest) {
    $xml = Get-Content $manifest -Raw
    if ($xml -notmatch 'android:scheme="clipmind"') {
      $intent = @"
            <intent-filter>
                <action android:name="android.intent.action.VIEW" />
                <category android:name="android.intent.category.DEFAULT" />
                <category android:name="android.intent.category.BROWSABLE" />
                <data android:scheme="clipmind" android:host="auth" />
            </intent-filter>
"@
      $xml = $xml -replace '(<activity[^>]*MainActivity[\s\S]*?</intent-filter>)', "`$1`r`n$intent"
      Set-Content $manifest $xml -Encoding UTF8
      Write-Host "Added clipmind://auth deep-link to AndroidManifest.xml" -ForegroundColor Green
    }
  }

  Write-Host "4/4 Compiling Android APK..."
  Push-Location (Join-Path $Web "android")
  try {
    .\gradlew.bat assembleDebug
  } finally {
    Pop-Location
  }

  $apk = Join-Path $Web "android\app\build\outputs\apk\debug\app-debug.apk"
  if (Test-Path $apk) {
    New-Item -ItemType Directory -Force -Path $Dist | Out-Null
    $out = Join-Path $Dist "ClipMind-AI.apk"
    Copy-Item $apk $out -Force
    Write-Host ""
    Write-Host "SUCCESS! Android app created at:" -ForegroundColor Green
    Write-Host "  $out" -ForegroundColor White
  } else {
    throw "APK not found at $apk"
  }
} finally {
  Pop-Location
}
