param([string[]]$Jobs)
$ErrorActionPreference="Stop"
$PSNativeCommandUseErrorActionPreference=$true
python scripts/face02/policy.py guard
if($LASTEXITCODE){throw 'policy'}
$c='empathic-avatar-avatar-worker-trt10-1'
$p='artifacts/face06j'
docker exec $c mkdir -p /tmp/f06j
foreach($src in "face06e/live.py","face06f/quiet.py","face06h/render.py","face06j/korean.py"){
 docker cp "scripts/$src" "${c}:/tmp/f06j/"
 if($LASTEXITCODE){throw 'source'}
}
foreach($j in $Jobs){
 if($j -notmatch '^(probe_ko|front|baseline|art|tuned)([012])$'){throw 'job'}
 $mode=$Matches[1]
 $segment=$Matches[2]
 $dir=if($mode -eq 'baseline'){"prior$segment"}else{"level$segment"}
 if($mode -eq 'tuned'){
    docker cp "$p/art$segment.csv" "${c}:/tmp/f06j/observed.csv"
    if($LASTEXITCODE){throw 'Missing first pass'}
 }
 if($mode -in 'art','tuned'){
   docker cp "$p/axes.csv" "${c}:/tmp/f06j/"
   if($LASTEXITCODE){throw 'Missing H05 probe'}
 }
 docker cp "$p/$dir/." "${c}:/tmp/f06j/"
 if($LASTEXITCODE){throw 'inputs'}
 docker cp "$p/$dir/source.csv" "${c}:/tmp/f06j/feedback.csv"
 if($LASTEXITCODE){throw 'pose'}
 docker exec -e PYTHONPATH=/worker:/opt/ditto $c python -u /tmp/f06j/render.py $mode 1 *> "$p/$j.log"
 if($LASTEXITCODE){throw "render $j"}
 docker cp "${c}:/tmp/f06j/output.npy" "$p/$j.npy"
 if($LASTEXITCODE){throw 'outputs'}
 Get-Content "$p/$j.log" -Tail 1
}
