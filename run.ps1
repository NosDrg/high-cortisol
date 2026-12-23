param(
  [ValidateSet('all','check','oracle','examples','public','resume','pack','tests','status','smoke')]
  [string]$Stage='tests',
  [ValidatePattern('^[a-zA-Z0-9_-]{1,32}$')][string]$Batch='bd01',
  [int]$Parallel=1,
  [string]$Keys=(Join-Path $HOME 'Downloads\api-keys.json')
)
$ErrorActionPreference='Stop'
$env:PYTHONUTF8='1'
$env:PYTHONIOENCODING='utf-8'
$env:PYTHONDONTWRITEBYTECODE='1'
$env:LITELLM_LOCAL_MODEL_COST_MAP='True'
$env:HARBOR_TELEMETRY='0'
$env:PYTHONPATH=(Join-Path $PSScriptRoot 'kit')
$venv=Join-Path (Split-Path -Parent $PSScriptRoot) 'env'
if (-not (Test-Path -LiteralPath "$venv\Scripts\python.exe")) {$venv=Join-Path $PSScriptRoot '.venv'}
$python=Join-Path $venv 'Scripts\python.exe'
if (-not (Test-Path -LiteralPath $python)) {throw 'Python environment missing. See README.md'}
$env:Path="$venv\Scripts;$env:Path"
Push-Location -LiteralPath $PSScriptRoot
try {
  if ($Stage -eq 'tests') {
    & $python -B -m unittest discover -s tests -q
  } elseif ($Stage -eq 'status') {
    & $python tools/metrics.py "kit/jobs/$Batch"
  } elseif ($Stage -eq 'smoke') {
    & $python tools/smoke.py $Keys
  } else {
    & $python tools/runner.py $Stage --keys $Keys --id $Batch -n $Parallel
  }
  if($LASTEXITCODE -ne 0){throw "Stage $Stage exited with $LASTEXITCODE"}
} finally {
  Pop-Location
}
