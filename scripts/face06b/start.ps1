$ErrorActionPreference='Stop'
$PSNativeCommandUseErrorActionPreference=$true
python scripts/face02/policy.py
$c='empathic-avatar-avatar-worker-trt10-1'
docker exec $c mkdir -p /tmp/f06b
docker cp scripts/face06b/render.py "${c}:/tmp/f06b/"
Get-ChildItem artifacts/face06b/*.wav,artifacts/face06b/*.input.mp4 | ForEach-Object {docker cp $_.FullName "${c}:/tmp/f06b/"}
docker exec $c sh -c 'PYTHONPATH=/opt/ditto python -u /tmp/f06b/render.py' *> artifacts/face06b/render.log
docker cp "${c}:/tmp/f06b/." artifacts/face06b
