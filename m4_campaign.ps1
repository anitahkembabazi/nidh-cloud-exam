[CmdletBinding()]
param([switch]$Practice)

$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
$py = Join-Path $env:LOCALAPPDATA 'nidh-venv\Scripts\python.exe'
if (-not (Test-Path $py)) { throw "Missing project Python: $py" }
if (-not $env:COMPOSE_PROJECT_NAME) { $env:COMPOSE_PROJECT_NAME = 'cloud_exam' }

$mode = if ($Practice) { 'practice' } else { 'assessed' }
$run = Join-Path $PSScriptRoot ("evidence\E2-{0}-{1}-{2}" -f $mode, (Get-Date -Format 'yyyyMMdd-HHmmss'), [guid]::NewGuid())
Write-Host "E2 $mode evidence folder: $run"
$params = @('--out', $run)
if ($Practice) { $params += '--practice' }
& $py .\m4_campaign.py @params
if ($LASTEXITCODE -ne 0) { throw "Campaign generator stopped. Preserve $run for diagnosis." }

Write-Host "Campaign finished. Waiting for queued vaccination records to reach the database."
& $py .\m4_reconcile.py $run --timeout 1800
$code = $LASTEXITCODE
Get-Content -Raw (Join-Path $run 'reconciliation.json')
exit $code
