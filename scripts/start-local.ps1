# Start the native Windows development API from this project's private .env.
param([switch]$NoReload)
$ErrorActionPreference = 'Stop'
Set-Location (Split-Path $PSScriptRoot -Parent)
$python = Join-Path (Get-Location) '.venv\Scripts\python.exe'
if (!(Test-Path -LiteralPath $python)) { throw 'Missing project virtual environment.' }
if (!(Test-Path -LiteralPath '.env')) { throw 'Missing new-apiofc360\.env.' }

foreach ($line in Get-Content -LiteralPath '.env') {
    if ($line -match '^\s*(P2_[A-Z0-9_]+)\s*=\s*(.*)$') {
        [Environment]::SetEnvironmentVariable($Matches[1], $Matches[2].Trim().Trim('"').Trim("'"), 'Process')
    }
}
if ($env:P2_ENV -ne 'development') { throw 'This launcher is only for development.' }
if (!$env:P2_DATABASE_URL) { throw 'Set P2_DATABASE_URL in new-apiofc360\.env.' }

# Only start a previously provisioned, local OFC360 cluster. Never initialize or reset data.
$localDir = Join-Path $env:LOCALAPPDATA 'OFC360\pg17'
$data = Join-Path $localDir 'data'
if ($env:P2_DATABASE_URL -match '@127\.0\.0\.1:55432/ofc360_payroll_p2$' -and (Test-Path "$data\PG_VERSION")) {
    $pgCtl = Join-Path $env:ProgramFiles 'PostgreSQL\17\bin\pg_ctl.exe'
    & $pgCtl -D $data status *> $null
    if ($LASTEXITCODE -ne 0) {
        & $pgCtl -D $data -o '-p 55432 -h 127.0.0.1' -l "$localDir\postgres.log" -w start
        if ($LASTEXITCODE -ne 0) { throw 'Local PostgreSQL failed to start.' }
    }
}
$reloadArgs = if ($NoReload) { @() } else { @("--reload") }
& $python -m uvicorn payroll.api:app --host 127.0.0.1 --port 8102 @reloadArgs
