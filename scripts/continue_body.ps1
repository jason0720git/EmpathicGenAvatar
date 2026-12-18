# Queue a single follow-up. Validate the first run before touching the GPU.
param([Parameter(Mandatory)][int]$WorkerId)
$ErrorActionPreference = 'Stop'
Set-Location (Split-Path -Parent $PSScriptRoot)
if (Get-Process -Id $WorkerId -ErrorAction SilentlyContinue) {
    Wait-Process -Id $WorkerId -Timeout 5400
}
$state = Get-Content artifacts/body-v1/status.json -Raw | ConvertFrom-Json
if (!$state.ended -or $state.queue.Count -ne 11 -or $state.decision -ne 'hold') {
    throw 'Incomplete first run'
}
for ($i=0; $i -lt 11; $i++) {
    $key = $state.queue[$i]
    if ($key -notmatch '^[a-z0-9]+$') {throw 'Invalid take'}
    $path = "../tmp/sera-video-probe/study$key-$($i+4300)-576-81-18.mp4"
    if ($state.clips.$key.frames -ne 81 -or (Get-FileHash -LiteralPath $path).Hash -ne $state.clips.$key.sha) {
        throw "Unverified take $key"
    }
}
& .venv-perception/Scripts/python.exe scripts/body_campaign.py --refine
if ($LASTEXITCODE) {throw 'Refinement failed'}
