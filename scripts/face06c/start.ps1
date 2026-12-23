$ErrorActionPreference='Stop'
$PSNativeCommandUseErrorActionPreference=$true
python scripts/face02/policy.py
$c='empathic-avatar-avatar-worker-trt10-1'
docker exec $c mkdir -p /tmp/f06c
docker cp scripts/face06c/render.py "${c}:/tmp/f06c/"
Get-ChildItem artifacts/face06c/*.wav,artifacts/face06c/*.input.mp4 | ForEach-Object {docker cp $_.FullName "${c}:/tmp/f06c/"}
docker exec $c sh -c 'PYTHONPATH=/opt/ditto python -u /tmp/f06c/render.py' *> artifacts/face06c/render.log
docker cp "${c}:/tmp/f06c/." artifacts/face06c
