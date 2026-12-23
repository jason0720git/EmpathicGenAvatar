param([string[]]$Modes=@("rel","abs","rig","fast","clean","soft"))
$ErrorActionPreference="Stop"
$PSNativeCommandUseErrorActionPreference=$true
python scripts/face02/policy.py guard
python scripts/face06d/prep.py
$c="empathic-avatar-avatar-worker-trt10-1"
docker exec $c mkdir -p /tmp/f06d
docker cp scripts/face06d/live.py "${c}:/tmp/f06d/"
Get-ChildItem artifacts/face06d/* -Include *.wav,Long-*.mp4,???1.json,doubt1.json | ForEach-Object {docker cp $_.FullName "${c}:/tmp/f06d/"}
docker exec -e PYTHONPATH=/worker:/opt/ditto $c python -u /tmp/f06d/live.py @Modes *> artifacts/face06d/log.txt
docker cp "${c}:/tmp/f06d/." artifacts/face06d
