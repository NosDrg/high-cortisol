# Offline only. This entry point never starts Docker, a gateway request or a submission.
[CmdletBinding()]
param(
    [string]$Project = $PSScriptRoot,
    [string]$Baseline = 'D:\VNPT-Track2-2026\probe-1.5.2',
    [string]$Previous = 'D:\VNPT-Track2-2026\probe-1.7.0',
    [string]$Python = "$HOME\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe",
    [switch]$Quick,
    [ValidatePattern('^test_[a-zA-Z0-9_*]+\.py$')]
    [string]$Pattern = 'test_*.py',
    [switch]$Replay,
    [string]$Job = 'D:\VNPT-Track2-2026\project\kit\jobs\bd14',
    [string]$Only,
    [string]$CompareReport,
    [switch]$Impact,
    [switch]$Affected,
    [string[]]$Changed,
    [ValidateRange(2,6)][int]$Limit = 2,
    [string]$Recent,
    [string]$Allow,
    [string]$OutFolder
)
$ErrorActionPreference='Stop'
if ($Changed -or $Affected) {$Impact=$true}
if (($CompareReport -or $Only) -and !$Replay) {throw 'Use -Replay with -Only or -CompareReport'}
if ($Quick -and ($Impact -or $Replay -or $PSBoundParameters.ContainsKey('Pattern'))) {throw 'Use -Quick alone'}
if ($PSBoundParameters.ContainsKey('Pattern') -and ($Impact -or $Replay)) {throw 'Use -Pattern alone'}
if ($Replay -and $Impact) {throw 'Use -Replay first, then -Impact -Recent with the saved report'}
if (!(Test-Path -LiteralPath $Python -PathType Leaf)) {throw 'Set -Python to Python 3.12+ with Pillow and openpyxl'}
$oldPath=$env:PYTHONPATH
$oldTelemetry=$env:HARBOR_TELEMETRY
$oldCostMap=$env:LITELLM_LOCAL_MODEL_COST_MAP
Push-Location -LiteralPath $Project
try {
    $env:PYTHONPATH = Join-Path $PWD 'kit'
    $env:HARBOR_TELEMETRY='0'
    $env:LITELLM_LOCAL_MODEL_COST_MAP='True'
    $timer=[System.Diagnostics.Stopwatch]::StartNew()
    if ($Replay) {
        $params=@('tools/trajectory_replay.py','--job',$Job)
        if ($Only) {$params+=@('--only',$Only)}
        if ($CompareReport) {$params+=@('--compare',$CompareReport)}
        if ($OutFolder) {$params+=@('--out',(Join-Path $OutFolder 'replay.json'))}
        & $Python -B -X utf8 @params
        if ($LASTEXITCODE -ne 0) {throw "Offline replay failed ($LASTEXITCODE)"}
    } elseif ($Impact) {
        $params=@('tools/test_impact.py','--limit',"$Limit")
        if ($Changed) {$params+=@('--changed')+$Changed} else {$params+=@('--previous',$Previous)}
        if ($Recent) {$params+=@('--recent',$Recent)}
        if (!$Allow -and (Test-Path -LiteralPath 'failures.txt' -PathType Leaf)) {$Allow='failures.txt'}
        if (!$Allow -and (Test-Path -LiteralPath 'reports/failures.txt' -PathType Leaf)) {$Allow='reports/failures.txt'}
        if ($Allow) {$params+=@('--allow',$Allow)}
        if ($Affected) {$params+=@('--run-tests')}
        if ($OutFolder) {$params+=@('--out',(Join-Path $OutFolder 'impact.json'),'--list',(Join-Path $OutFolder 'suggested.txt'))}
        & $Python -B -X utf8 @params
        if ($LASTEXITCODE -ne 0) {throw "Impact analysis failed ($LASTEXITCODE)"}
    } else {
        if (!$PSBoundParameters.ContainsKey('Pattern')) {
            & $Python -B -X utf8 tools/route_audit.py --baseline $Baseline
            if ($LASTEXITCODE -ne 0) {throw "Routing audit failed ($LASTEXITCODE)"}
            Write-Host ('Routing {0:N2} s' -f $timer.Elapsed.TotalSeconds)
            $timer.Restart()
        }
        if (!$Quick) {
            if (!(Get-ChildItem -LiteralPath 'tests' -File -Filter $Pattern)) {throw 'No test module matched'}
            & $Python -B -X utf8 -m unittest discover -s tests -p $Pattern -q
            if ($LASTEXITCODE -ne 0) {throw "Offline tests failed ($LASTEXITCODE)"}
        }
    }
    if (!$Quick) {Write-Host ('Offline elapsed {0:N2} s' -f $timer.Elapsed.TotalSeconds)}
} finally {
    $env:PYTHONPATH=$oldPath
    $env:HARBOR_TELEMETRY=$oldTelemetry
    $env:LITELLM_LOCAL_MODEL_COST_MAP=$oldCostMap
    Pop-Location
}
