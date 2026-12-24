param([string[]]$Jobs)
$ErrorActionPreference='Stop'
$PSNativeCommandUseErrorActionPreference=$true
python scripts/face02/policy.py guard
$c="empathic-avatar-avatar-worker-trt10-1"
docker exec $c mkdir -p /tmp/f06e
docker cp scripts/face06e/live.py "${c}:/tmp/f06e/"
foreach($f in "source.mp4","source.csv","plan.json","long.json","long.wav","joy1.json","joy1.wav","sad1.json","sad1.wav","doubt1.json","doubt1.wav"){
 docker cp "artifacts/face06e/$f" "${c}:/tmp/f06e/"
}
docker exec -e PYTHONPATH=/worker:/opt/ditto $c python -u /tmp/f06e/live.py @Jobs *> artifacts/face06e/run.log
foreach($j in $Jobs){
 foreach($ext in "json","npy"){docker cp "${c}:/tmp/f06e/$j.$ext" "artifacts/face06e/"}
}
