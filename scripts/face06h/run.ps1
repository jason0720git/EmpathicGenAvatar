param([string[]]$Jobs,[float]$Gain=1)
$ErrorActionPreference="Stop"
$PSNativeCommandUseErrorActionPreference=$true
python scripts/face02/policy.py guard
if ($LASTEXITCODE -ne 0) { throw "Face policy guard rejected this run" }
$c="empathic-avatar-avatar-worker-trt10-1"
docker exec $c mkdir -p /tmp/f06h
foreach($src in "face06e/live.py","face06f/quiet.py","face06h/render.py"){
 docker cp "scripts/$src" "${c}:/tmp/f06h/"
}
foreach($job in $Jobs){
 if ($job -notmatch '^(probe|[ETFRJK][012])$') { throw "Unexpected render ID" }
 $version=$job.Substring(0,1)
 $folder=$job
 if($version -in "J","K"){
   $ref="F"+$job.Substring(1)
   docker cp "artifacts/face06h/$ref.csv" "${c}:/tmp/f06h/feedback.csv"
   if ($LASTEXITCODE -ne 0) { throw "Missing baseline measurements" }
 }
 if($job -eq "probe"){$version="probe";$folder="E0"}
 if($version -eq "T"){$folder=$job.Replace("T","E")}
 if($version -eq "R"){
   $folder=$job.Replace("R","F")
   docker cp "artifacts/face06h/$folder.csv" "${c}:/tmp/f06h/feedback.csv"
   if ($LASTEXITCODE -ne 0) { throw "Missing first-pass measurements" }
 }
 docker cp "artifacts/face06h/$folder/." "${c}:/tmp/f06h/"
 if ($LASTEXITCODE -ne 0) { throw "Input copy failed for $job" }
 docker exec -e PYTHONPATH=/worker:/opt/ditto $c python -u /tmp/f06h/render.py $version $Gain *> "artifacts/face06h/$job.log"
 if ($LASTEXITCODE -ne 0) { throw "Render failed for $job" }
 docker cp "${c}:/tmp/f06h/output.npy" "artifacts/face06h/$job.npy"
 docker cp "${c}:/tmp/f06h/pose.csv" "artifacts/face06h/$job-pose.csv"
}
