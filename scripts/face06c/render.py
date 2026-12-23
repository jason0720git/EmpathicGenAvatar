from pathlib import Path
from inference import StreamSDK, run, seed_everything

p = Path("/tmp/f06c")
sdk = StreamSDK(
    "/models/ditto/ditto_cfg/v0.4_hubert_cfg_trt.pkl", "/data/engines/ditto-trt10"
)
for src in sorted(p.glob("*.input.mp4")):
    dst = p / (src.name.replace("input", "out"))
    if dst.exists() and dst.stat().st_size:
        continue
    seed_everything(42)
    run(
        sdk,
        str(p / (src.name.split("-")[1] + ".wav")),
        str(src),
        str(dst),
        {
            "setup_kwargs": {
                "N_d": 117,
                "sampling_timesteps": 10,
                "relative_d": not src.name.startswith("Fixed-"),
            }
        },
    )
