param([string[]]$Jobs,[switch]$Muse)
$ErrorActionPreference="Stop"
$PSNativeCommandUseErrorActionPreference=$true
python scripts/face02/policy.py guard
$c=if($Muse){"empathic-avatar-avatar-worker-1"}else{"empathic-avatar-avatar-worker-trt10-1"}
docker exec $c mkdir -p /tmp/f06f
foreach($file in 'live.py','quiet.py','render.py','muse.py','stable.py'){
 $src=switch ($file){
    'live.py' {'scripts/face06e/live.py'}
    'stable.py' {'scripts/face06/stable.py'}
    default {"scripts/face06f/$file"}
 }
 docker cp $src "${c}:/tmp/f06f/"
}
foreach($f in "plan.json","long.json","long.wav","joy1.json","joy1.wav","sad1.json","sad1.wav","doubt1.json","doubt1.wav"){
 docker cp "artifacts/face06e/$f" "${c}:/tmp/f06f/"
}
docker cp artifacts/face06f/anchors.json "${c}:/tmp/f06f/"
 $source=if($Jobs -like "long-*"){"smooth"}else{"reel"}
foreach($ext in 'mp4','csv'){docker cp "artifacts/face06f/$source.$ext" "${c}:/tmp/f06f/source.$ext"}
if($Muse){
 $Jobs=@('sad1-muse','joy1-muse','doubt1-muse')
 docker exec -e PYTHONPATH=/worker $c python -u /tmp/f06f/muse.py *> artifacts/face06f/muse.log
}else{
 docker exec -e PYTHONPATH=/worker:/opt/ditto $c python -u /tmp/f06f/render.py @Jobs *> "artifacts/face06f/$($Jobs[0]).log"
}
foreach($j in $Jobs){
 docker cp "${c}:/tmp/f06f/$j.npy" "artifacts/face06f/"
 if(!$Muse){docker cp "${c}:/tmp/f06f/$j.json" "artifacts/face06f/"}
}
python scripts/face06f/inspect_motion.py @($Jobs | ForEach-Object {"artifacts/face06f/$_.npy"})
