param(
    [string]$BatchId     = "b0010",
    [string]$CompareId   = "b0009",
    [int]$Concurrency    = 4
)

$ErrorActionPreference = "Stop"
$env:PYTHONUTF8 = "1"
$env:PYTHONIOENCODING = "utf-8"

$root    = "C:\Workspace\Projects\high-cortisol"
$py      = "$root\.venv\Scripts\python.exe"
$envTeam = "$root\kit\.env.team"
$keys    = if (Test-Path "$root\api-keys.json") { "$root\api-keys.json" } else { "$HOME\Downloads\api-keys.json" }

if ($BatchId -notmatch '^b\d{4}$') { Write-Error "BatchId khong hop le: $BatchId"; exit 1 }
if (Test-Path "$root\kit\jobs\$BatchId") {
    Write-Error "kit\jobs\$BatchId da ton tai — hay dung ma batch moi hoac tu chay track2 batch resume $BatchId"
    exit 1
}

$cfg     = Get-Content $keys -Raw -Encoding UTF8 | ConvertFrom-Json
$apiKey  = $cfg.llmVirtualKey
$baseUrl = if ($cfg.baseUrl) { $cfg.baseUrl } elseif ($cfg.llmBaseUrl) { $cfg.llmBaseUrl } else { "https://api.genai.vnpt.vn/llm/v1" }
$models  = if ($cfg.models)  { ($cfg.models -join ",") } elseif ($cfg.llmModel) { $cfg.llmModel } else { "vnptai-hackathon-2026/v-swift, vnptai-hackathon-2026/v-flash, vnptai-hackathon-2026/v-pro" }
if (-not $apiKey) { Write-Error "Khong doc duoc llmVirtualKey"; exit 1 }

$headSha = (git -C $root rev-parse --short HEAD).Trim()
Write-Host "=== SAFE BATCH: $BatchId | HEAD: $headSha | n=$Concurrency ===" -ForegroundColor Cyan

[System.IO.File]::WriteAllLines($envTeam, @(
    "VNPTAI_BASE_URL=$baseUrl"
    "VNPTAI_API_KEY=$apiKey"
    "VNPTAI_MODELS=$models"
), [System.Text.UTF8Encoding]::new($false))

function Get-StandbyMinutes {
    $out   = powercfg /query SCHEME_CURRENT SUB_SLEEP STANDBYIDLE 2>$null
    $acHex = ($out | Select-String "Current AC Power Setting Index:\s*0x([0-9a-fA-F]+)" | ForEach-Object { $_.Matches.Groups[1].Value } | Select-Object -First 1)
    $dcHex = ($out | Select-String "Current DC Power Setting Index:\s*0x([0-9a-fA-F]+)" | ForEach-Object { $_.Matches.Groups[1].Value } | Select-Object -First 1)
    @{
        AC = if ($acHex) { [int]([Convert]::ToInt32($acHex, 16) / 60) } else { 0 }
        DC = if ($dcHex) { [int]([Convert]::ToInt32($dcHex, 16) / 60) } else { 3 }
    }
}
$oldSleep = Get-StandbyMinutes
$exitCode = 0

try {
    powercfg /change standby-timeout-ac 0
    powercfg /change standby-timeout-dc 0
    Push-Location "$root\kit"
    try {
        & $py -m track2 batch run --batch-id $BatchId --agent-import-path braindead.agent:BrainDead -n $Concurrency
        $exitCode = $LASTEXITCODE
    } finally {
        Pop-Location
    }
} finally {
    powercfg /change standby-timeout-ac $oldSleep.AC
    powercfg /change standby-timeout-dc $oldSleep.DC
    Remove-Item -Force $envTeam -ErrorAction SilentlyContinue
    Write-Host "Da khoi phuc Sleep (AC=$($oldSleep.AC)p, DC=$($oldSleep.DC)p) va xoa kit\.env.team" -ForegroundColor Cyan
}

if ($exitCode -ne 0) {
    Write-Host "track2 batch run dung voi ma loi $exitCode (chua dong goi)." -ForegroundColor Yellow
    exit $exitCode
}

Push-Location "$root\kit"
try { & $py -m track2 submit pack $BatchId } finally { Pop-Location }
& $py -B -X utf8 "$root\tools\pre_submit.py" "$root\kit\jobs\$BatchId" --archive "$root\kit\batch_$BatchId.zip"

@"
import json, sys
from collections import Counter
from pathlib import Path

root = Path(r"C:\Workspace\Projects\high-cortisol")
sys.path.insert(0, str(root / "tools"))
import workflow_check

old_id, new_id = sys.argv[1], sys.argv[2]
def load_job(job_dir: Path):
    toks = {}
    if not job_dir.exists():
        return toks, {}
    for d in sorted(p for p in job_dir.iterdir() if p.is_dir()):
        tid = d.name.split("__")[0]
        traj = d / "agent" / "trajectory.json"
        t = json.loads(traj.read_text(encoding="utf-8")) if traj.exists() else {}
        m = t.get("final_metrics") or {}
        tok = (m.get("total_prompt_tokens") or 0) + (m.get("total_completion_tokens") or 0)
        toks[tid] = (len(t.get("steps") or []), tok)
    wc = {(r.get("task") or r.get("task_id")): r for r in workflow_check.summarize(job_dir)}
    return toks, wc

def is_ok(r: dict) -> bool:
    if not r:
        return False
    return bool(r.get("complete")) if "complete" in r else (
        r.get("structure") == "complete" and r.get("stop") == "finished" and not r.get("review")
    )

t_old, wc_old = load_job(root / "kit" / "jobs" / old_id)
t_new, wc_new = load_job(root / "kit" / "jobs" / new_id)
all_ids = sorted(set(t_old) | set(t_new))
ok_old = ok_new = tot_old = tot_new = 0
d_old, d_new, d_tot = Counter(), Counter(), Counter()
for tid in all_ids:
    dom = tid.split(".")[0]; d_tot[dom] += 1
    _, ko = t_old.get(tid, (0, 0)); _, kn = t_new.get(tid, (0, 0))
    co, cn = is_ok(wc_old.get(tid, {})), is_ok(wc_new.get(tid, {}))
    ok_old += int(co); ok_new += int(cn)
    d_old[dom] += int(co); d_new[dom] += int(cn)
    tot_old += ko; tot_new += kn

print(f"\n=== SO SANH {old_id} vs {new_id} ===")
print(f"Tasks: {len(t_old)} -> {len(t_new)} | Complete: {ok_old} -> {ok_new} ({ok_new-ok_old:+d}) | Tokens: {tot_old:,} -> {tot_new:,} ({tot_new-tot_old:+,})")
for dom in sorted(d_tot):
    print(f"  {dom}: {d_old[dom]:2}/{d_tot[dom]:2} -> {d_new[dom]:2}/{d_tot[dom]:2} ({d_new[dom]-d_old[dom]:+d})")
"@ | & $py -B -X utf8 - $CompareId $BatchId
