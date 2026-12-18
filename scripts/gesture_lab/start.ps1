# Optional loopback model. External model files are read-only.
param([string]$Probe = (Join-Path $PSScriptRoot "../../../tmp/sera-gesture-probe"))
$ErrorActionPreference = 'Stop'
$base = (Resolve-Path -LiteralPath $Probe).Path
foreach ($folder in "deps","repo/megaavatar","repo/scripts","checkpoints/audio2smplx") {
    if (!(Test-Path -LiteralPath (Join-Path $base $folder) -PathType Container)) {
        throw "Missing $folder. See docs/sera-neutral-body.md"
    }
}
$network = "sera-gesture-local"
$exists = docker network ls --format '{{.Name}}' --filter name=^sera-gesture-local$
if ($exists -ne $network) {
    docker network create --opt com.docker.network.bridge.enable_icc=false --opt com.docker.network.bridge.enable_ip_masquerade=false $network
    if ($LASTEXITCODE -ne 0) { throw "Docker network create failed" }
}
docker run -d --rm --name sera-gesture-probe --gpus all --network $network `
    -p 127.0.0.1:8766:8766 --shm-size 1g --read-only --tmpfs /tmp:rw,size=1g `
    --cap-drop ALL --security-opt=no-new-privileges --ulimit core=0 `
    -e HOME=/tmp -e NUMBA_CACHE_DIR=/tmp/numba -e TORCH_FORCE_WEIGHTS_ONLY_LOAD=1 `
    -e PYTHONPATH=/probe/deps:/probe/repo -e HF_HUB_OFFLINE=1 `
    -e TRANSFORMERS_OFFLINE=1 -e WANDB_MODE=disabled -e OMP_NUM_THREADS=4 `
    -v "${PSScriptRoot}/service.py:/probe/service.py:ro" `
    -v "${base}/deps:/probe/deps:ro" `
    -v "${base}/repo/megaavatar:/probe/repo/megaavatar:ro" `
    -v "${base}/repo/scripts:/probe/repo/scripts:ro" `
    -v "${base}/checkpoints:/probe/repo/checkpoints:ro" `
    -w /probe/repo --entrypoint python empathic-avatar-avatar-worker-trt10 -u -B /probe/service.py
if ($LASTEXITCODE -ne 0) { throw "Docker run failed" }
