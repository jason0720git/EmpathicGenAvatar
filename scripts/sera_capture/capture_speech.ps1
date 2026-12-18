param([Parameter(Mandatory)][string]$Name,
      [string]$Editor='C:/Program Files/Unity/Hub/Editor/6000.3.13f1/Editor/Unity.exe')
# Run from EmpathicGenAvatar with an isolated SERA-Unity copy in tmp/u.
$ErrorActionPreference='Stop'
if ($Name -notmatch '^[a-zA-Z0-9_-]+$') { throw 'Specify a new run name' }
$root=(Resolve-Path .).Path
$project=Join-Path $root 'tmp/u/SERA-Unity-HDRP'
$gate=Join-Path $root 'tmp/u/SharedPackages/com.etri.sera/Runtime/Research/StudySessionController.DynamicsPreview.cs'
foreach ($file in @($gate,"$project/Assets/Editor")) {
    for ($item=Get-Item -LiteralPath $file; $item -and $item.FullName -ne $root; $item=Get-Item $item.PSParentPath) {
        if ($item.Attributes -band [IO.FileAttributes]::ReparsePoint) { throw "Not an isolated copy" }
    }
}
$source=[IO.File]::ReadAllText($gate)
$guard='internal static bool ContextualFaceAuditRequested => '
$flag='(Application.isEditor && Application.isBatchMode && Environment.GetCommandLineArgs().Contains("-dittoSpeech")) || '
if (-not $source.Contains($guard)) { throw 'Receive-only gate not found' }
if (-not $source.Contains($flag)) {
    [IO.File]::WriteAllText($gate,$source.Replace($guard,($guard+$flag)))
}
Copy-Item "$PSScriptRoot/SeraSpeechCapture.cs" "$project/Assets/Editor/SeraSpeechCapture.cs"
New-Item -ItemType Directory -Path 'tmp/u/tmp' -Force | Out-Null
$folder=(New-Item -ItemType Directory -Path "artifacts/speech/$Name").FullName
$previous=$env:SERA_VOICE_AUDIT_DIR
try {
    $env:SERA_VOICE_AUDIT_DIR=$folder
    $argsLine='-batchmode -force-d3d11 -projectPath "'+$project+'" -executeMethod SeraSpeechCapture.Run -dittoSpeech -seraA2FLiveMode 7 -logFile "'+$folder+'/Unity.log"'
    $job=Start-Process $Editor -ArgumentList $argsLine -WindowStyle Hidden -PassThru
    Write-Output "Capture PID $($job.Id). Log in $folder"
    $job.WaitForExit()
    if ($job.ExitCode -or !(Select-String -Quiet -Path "$folder/Unity.log" -Pattern 'SPEECH PASS')) { throw 'Capture failed' }
} finally { $env:SERA_VOICE_AUDIT_DIR=$previous }
