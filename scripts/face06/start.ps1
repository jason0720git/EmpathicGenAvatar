param([ValidateSet("d","m")][string]$mode)
$ErrorActionPreference="Stop"
$PSNativeCommandUseErrorActionPreference=$true
python scripts/face02/policy.py
if ($LASTEXITCODE) {throw "Guard failed"}
$c=if($mode -eq 'm'){'empathic-avatar-avatar-worker-1'}else{'empathic-avatar-avatar-worker-trt10-1'}
docker exec $c mkdir -p /tmp/f06
Get-ChildItem artifacts/face06 -File | Where-Object Name -Match '^K0[46]\.|wav$' | ForEach-Object {docker cp $_.FullName "${c}:/tmp/f06/"}
docker cp scripts/face06/stable.py "${c}:/tmp/f06/"
docker cp scripts/face06/run.py "${c}:/tmp/f06/"
docker exec $c sh -c "PYTHONPATH=/worker:/opt/ditto python -u /tmp/f06/run.py $mode" *> artifacts/face06/$mode.log
docker cp "${c}:/tmp/f06/." artifacts/face06
