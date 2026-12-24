# After generating Long-listenE.mp4, replay the comparisons on the existing TRT10 worker.
$ErrorActionPreference='Stop'
$PSNativeCommandUseErrorActionPreference=$true
python scripts/face02/policy.py guard
python scripts/face06e/prep.py
python scripts/face06e/check.py artifacts/face06c/Long-idleE.mp4 artifacts/face06c/Long-listenE.mp4
Copy-Item artifacts/face06c/Long-listenE.mp4 artifacts/face06e/source.mp4
Copy-Item artifacts/face06e/Long-listenE.csv artifacts/face06e/source.csv
$jobs=foreach($s in 'sad1','joy1','doubt1'){
    foreach($m in 'base-0','rig-2','tune-2','vowel-2'){"$s-$m-1"}
}
$jobs+=@('sad1-mouth-2-1','sad1-nonod-2-1','doubt1-mouth-2-1','doubt1-noeye-2-1','long-tune-2-1','long-tune-2-2','long-tune-2-3','long-vowel-2-1')
& "$PSScriptRoot/run.ps1" -Jobs $jobs
$files=foreach($j in $jobs){"artifacts/face06e/$j.npy"}
python scripts/face06e/check.py @files
python scripts/face02/policy.py guard
python scripts/face06e/verdict.py
python scripts/face06e/export.py trial rig-2-1
python scripts/face06e/export.py tune tune-2-1
python scripts/face06e/export.py final vowel-2-1
python scripts/face06e/auxiliary.py tune-2-1
python scripts/face06e/bundle.py
