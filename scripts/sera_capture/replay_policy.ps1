#requires -Version 7.0
# Offline GenAva-Video experiment. Reads an existing capture, never starts a dialogue.
param([Parameter(Mandatory)][ValidatePattern('^[a-zA-Z0-9_-]+$')][string]$Run,
      [ValidatePattern('^[a-zA-Z0-9_-]+$')][string]$Capture='live2',
      [string]$Worker='empathic-avatar-avatar-worker-trt10-1',
      [string]$Launcher="$HOME/.codex/skills/sera-research-cycle/scripts/gpu_run.ps1",
      [switch]$Study)
$ErrorActionPreference='Stop'
$PSNativeCommandUseErrorActionPreference=$true
Push-Location (Join-Path $PSScriptRoot '../..')
$prior=$env:PYTHONPATH
$activity=$null
try {
    $env:PYTHONPATH='workers/avatar'
    $p="artifacts/$Run"
    $u="artifacts/speech/$Capture"
    $remote="/tmp/genava-$Run"
    if (Test-Path -LiteralPath $p) {throw 'Use a new run directory'}
    if (!(Test-Path -LiteralPath $Launcher)) {throw 'Supply the shared GPU launcher'}
    if (Test-Path 'C:/ResearchOps/PAUSE') {throw 'ResearchHub paused'}
    # Report only the duration of this run. A marker never certifies completion.
    $hub='C:/ResearchOps/hub-v1'
    if (Test-Path -LiteralPath $hub -PathType Container) {
        $kind=if ($Study) {'study'} else {'comparison'}
        $activity=[IO.File]::Open((Join-Path $hub "genava-$kind.lock"),'OpenOrCreate','ReadWrite','ReadWrite')
        $activity.Lock(0,1)
    }
    .venv/Scripts/python.exe scripts/sera_capture/prepare_speech.py $u "$p/in"
    Copy-Item artifacts/cog/paired/0000.png "$p/in/nala.png"
    # Do not modify a historical capture or its original measurements.
    .venv-perception/Scripts/python.exe -m app.speech_metrics "$p/in/clip.json" $u --measure --unity-output "$p/in"
    docker exec $Worker mkdir $remote
    docker cp "$p/in" "${Worker}:$remote/in"
    foreach ($tag in 'off','on','probe','fit') {
        if (Test-Path 'C:/ResearchOps/PAUSE') {throw 'ResearchHub paused'}
        $flags=@()
        $meter=@('--measure')
        if ($tag -eq 'off') { $flags=@('--without-policy') }
        if ($tag -eq 'probe') {
            $flags=@('--probe')
            $meter+='--probe'
        }
        if ($tag -eq 'fit') {
            .venv/Scripts/python.exe -m app.speech_fit "$p/in/clip.json" "$p/in" "$p/probe" "$p/cal-fit" "$p/on"
            docker cp "$p/cal-fit" "${Worker}:$remote/cal-fit"
            $flags=@('--residual',"$remote/cal-fit")
        }
        $command=@('exec',$Worker,'python','-m','app.speech_replay',"$remote/in","$remote/$tag")+$flags
        & $Launcher -Executable docker.exe -ArgumentList $command
        if ($LASTEXITCODE) {throw "GPU replay $tag failed with $LASTEXITCODE"}
        New-Item -ItemType Directory -Path "$p/$tag" | Out-Null
        docker cp "${Worker}:$remote/$tag/." "$p/$tag"
        .venv-perception/Scripts/python.exe -m app.speech_metrics "$p/in/clip.json" "$p/in" "$p/$tag" @meter
    }
    .venv/Scripts/python.exe -m app.speech_metrics "$p/in/clip.json" "$p/in" "$p/off" "$p/on" "$p/fit" --split test
    .venv/Scripts/python.exe scripts/sera_capture/compare_speech.py "$p/in/clip.json" $u "$p/off" "$p/on" $p
    .venv/Scripts/python.exe scripts/sera_capture/compare_speech.py "$p/in/clip.json" $u "$p/on" "$p/fit" $p --calibrated
    ./scripts/sera_capture/stage_review.ps1 -Speech $p
} finally {
    if ($activity) { $activity.Dispose() }
    $env:PYTHONPATH=$prior
    Pop-Location
}
