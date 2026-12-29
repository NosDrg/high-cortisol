param(
    [Parameter(Mandatory = $true)]
    [string]$TaskId
)

$ErrorActionPreference = "Stop"
$env:PYTHONUTF8 = "1"
$env:PYTHONIOENCODING = "utf-8"

$root    = "C:\Workspace\Projects\high-cortisol"
$py      = "$root\.venv\Scripts\python.exe"
$envTeam = "$root\kit\.env.team"
$keys    = if (Test-Path "$root\api-keys.json") { "$root\api-keys.json" } else { "$HOME\Downloads\api-keys.json" }

# Tim dung duong dan tuong doi cua task trong kit\tasks\
$taskDir = Get-ChildItem "$root\kit\tasks" -Directory -Recurse -ErrorAction SilentlyContinue |
    Where-Object { $_.Name -eq $TaskId } | Select-Object -First 1
if (-not $taskDir) {
    Write-Error "Khong tim thay thu muc task '$TaskId' trong kit\tasks\"
    exit 1
}
$relPath = $taskDir.FullName.Substring(("$root\kit\").Length).Replace("\", "/")

$cfg     = Get-Content $keys -Raw -Encoding UTF8 | ConvertFrom-Json
$apiKey  = $cfg.llmVirtualKey
$baseUrl = if ($cfg.baseUrl) { $cfg.baseUrl } elseif ($cfg.llmBaseUrl) { $cfg.llmBaseUrl } else { "https://api.genai.vnpt.vn/llm/v1" }
$models  = if ($cfg.models)  { ($cfg.models -join ",") } elseif ($cfg.llmModel) { $cfg.llmModel } else { "vnptai-hackathon-2026/v-swift, vnptai-hackathon-2026/v-flash, vnptai-hackathon-2026/v-pro" }
if (-not $apiKey) { Write-Error "Khong doc duoc llmVirtualKey"; exit 1 }

[System.IO.File]::WriteAllLines($envTeam, @(
    "VNPTAI_BASE_URL=$baseUrl"
    "VNPTAI_API_KEY=$apiKey"
    "VNPTAI_MODELS=$models"
), [System.Text.UTF8Encoding]::new($false))

Push-Location "$root\kit"
try {
    Write-Host "=== PROBE LIVE: $TaskId ($relPath) ===" -ForegroundColor Cyan
    & $py -m track2 run -p $relPath --agent-import-path braindead.agent:BrainDead
} finally {
    Pop-Location
    Remove-Item -Force $envTeam -ErrorAction SilentlyContinue
}
