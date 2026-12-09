param(
  [ValidateSet('demo', 'production')]
  [string]$Mode = 'demo',
  [switch]$NoBrowser
)

$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
$BackendDir = Join-Path $Root 'backend'
$FrontendDir = Join-Path $Root 'frontend'
$PythonExe = Join-Path $BackendDir '.venv\Scripts\python.exe'
$NpmCmd = 'npm.cmd'

if (-not (Test-Path $PythonExe)) {
  Write-Error "Backend virtualenv missing at $PythonExe. Run: python -m venv backend\.venv && backend\.venv\Scripts\pip.exe install -r backend\requirements.txt"
  exit 1
}
if (-not (Test-Path (Join-Path $FrontendDir 'node_modules'))) {
  Write-Error "Frontend dependencies missing. Run: cd frontend && npm.cmd install"
  exit 1
}

$BackendEnvFile = Join-Path $BackendDir '.env'
if (Test-Path $BackendEnvFile) {
  Get-Content $BackendEnvFile | ForEach-Object {
    $line = $_.Trim()
    if ($line -and -not $line.StartsWith('#') -and $line.Contains('=')) {
      $parts = $line.Split('=', 2)
      $k = $parts[0].Trim()
      $v = $parts[1].Trim().Trim('"').Trim("'")
      if (-not [Environment]::GetEnvironmentVariable($k)) {
        [Environment]::SetEnvironmentVariable($k, $v, 'Process')
      }
    }
  }
}

if ($Mode -eq 'production') {
  $required = @('GCP_PROJECT_ID', 'FIREBASE_PROJECT_ID', 'GCS_BUCKET_NAME', 'PICKUP_TOKEN_HMAC_SECRET', 'DEMO_AUTH_SECRET')
  $missing = @($required | Where-Object { -not [Environment]::GetEnvironmentVariable($_) })
  if ($missing.Count -gt 0) {
    Write-Error "Production mode blocked: missing environment variable(s): $($missing -join ', '). Configure backend/.env or shell environment before starting production."
    exit 1
  }
}

$env:APP_ENV = $Mode
Write-Host "Starting FindIt Detective in [$Mode] mode..." -ForegroundColor Cyan

$backendProc = Start-Process -FilePath $PythonExe `
  -ArgumentList @('-m', 'uvicorn', 'app.main:app', '--host', '127.0.0.1', '--port', '8000') `
  -WorkingDirectory $BackendDir `
  -PassThru -NoNewWindow

$frontendProc = Start-Process -FilePath $NpmCmd `
  -ArgumentList @('run', 'dev', '--', '--host', '127.0.0.1', '--port', '5173') `
  -WorkingDirectory $FrontendDir `
  -PassThru -NoNewWindow

try {
  $ready = $false
  for ($i = 0; $i -lt 45; $i++) {
    if ($backendProc.HasExited) { throw "Backend exited unexpectedly with code $($backendProc.ExitCode)." }
    if ($frontendProc.HasExited) { throw "Frontend exited unexpectedly with code $($frontendProc.ExitCode)." }
    try {
      $api = Invoke-WebRequest -Uri 'http://127.0.0.1:8000/readyz' -UseBasicParsing -TimeoutSec 5
      $web = Invoke-WebRequest -Uri 'http://127.0.0.1:5173/' -UseBasicParsing -TimeoutSec 5
      if ($api.StatusCode -eq 200 -and $web.StatusCode -eq 200) {
        $ready = $true
        break
      }
    } catch {
      Start-Sleep -Seconds 1
    }
  }

  if (-not $ready) {
    throw 'Timed out waiting for FindIt Detective backend (/readyz) and frontend (localhost:5173).'
  }

  $url = 'http://127.0.0.1:5173'
  Write-Host "FindIt Detective ready at $url (API: http://127.0.0.1:8000/docs)" -ForegroundColor Green
  if (-not $NoBrowser) {
    Start-Process $url
  }

  Write-Host 'Press Ctrl+C to stop both backend and frontend.' -ForegroundColor Yellow
  while (-not $backendProc.HasExited -and -not $frontendProc.HasExited) {
    Start-Sleep -Seconds 1
  }
} finally {
  if ($backendProc -and -not $backendProc.HasExited) { Stop-Process -Id $backendProc.Id -Force -ErrorAction SilentlyContinue }
  if ($frontendProc -and -not $frontendProc.HasExited) { Stop-Process -Id $frontendProc.Id -Force -ErrorAction SilentlyContinue }
  Write-Host 'Stopped FindIt Detective services.'
}
