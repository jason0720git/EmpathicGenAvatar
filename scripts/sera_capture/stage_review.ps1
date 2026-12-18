# Run after the local web build. Never bundle recordings into a deployment build.
param([string]$Source = "artifacts/cog", [string]$Speech = "artifacts/genava")
$ErrorActionPreference = "Stop"
$root = Resolve-Path (Join-Path $PSScriptRoot "../..")
$dist = Join-Path $root "apps/web/dist"
if (!(Test-Path -LiteralPath "$dist/index.html")) { throw "Run pnpm build first." }
$clips = @("Nala-SERA-Ditto","Nala-Combined","Seoyeon-Combined","Doyun-Combined","Hana-Combined")
foreach ($clip in $clips) {
    if (!(Test-Path -LiteralPath "$Source/$clip.mp4" -PathType Leaf)) { throw "Missing $clip.mp4" }
}
$folder = New-Item -ItemType Directory -Path "$dist/sera-comparison" -Force
foreach ($clip in $clips) {
    Copy-Item -LiteralPath "$Source/$clip.mp4" -Destination $folder.FullName
}
if (Test-Path -LiteralPath "$Speech/speech.json" -PathType Leaf) {
    foreach ($person in @("Nala","Seoyeon","Doyun","Hana")) {
        Copy-Item -LiteralPath "$Speech/$person-Policy.mp4" -Destination $folder.FullName
    }
    Copy-Item -LiteralPath "$Speech/speech.json" -Destination $folder.FullName
    if (Test-Path -LiteralPath "$Speech/Nala-Calibration.mp4" -PathType Leaf) {
        foreach ($person in @("Nala","Seoyeon","Doyun","Hana")) {
            Copy-Item -LiteralPath "$Speech/$person-Calibration.mp4" -Destination $folder.FullName
        }
    }
}
