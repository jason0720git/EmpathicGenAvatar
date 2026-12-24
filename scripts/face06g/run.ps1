$ErrorActionPreference="Stop"
$PSNativeCommandUseErrorActionPreference=$true
python scripts/face02/policy.py guard
$c="empathic-avatar-avatar-worker-trt10-1"
docker exec $c mkdir -p /tmp/f06g
docker cp scripts/face06e/live.py "${c}:/tmp/f06g/"
docker cp scripts/face06f/quiet.py "${c}:/tmp/f06g/alignment.py"
docker cp scripts/face06g/gesture.py "${c}:/tmp/f06g/quiet.py"
docker cp scripts/face06f/render.py "${c}:/tmp/f06g/"
foreach($f in "plan.json","long.json","long.wav"){
 docker cp "artifacts/face06e/$f" "${c}:/tmp/f06g/"
}
docker cp artifacts/face06f/anchors.json "${c}:/tmp/f06g/"
foreach($ext in 'mp4','csv'){docker cp "artifacts/face06g/source.$ext" "${c}:/tmp/f06g/"}
docker exec -e PYTHONPATH=/worker:/opt/ditto $c python -u /tmp/f06g/render.py long-body *> artifacts/face06g/body.log
foreach($ext in 'npy','json'){docker cp "${c}:/tmp/f06g/long-body.$ext" "artifacts/face06g/"}
python scripts/face06g/balance.py long-body
