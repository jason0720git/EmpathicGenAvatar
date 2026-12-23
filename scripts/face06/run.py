import sys, cv2, os
from pathlib import Path

p = Path("/tmp/f06")
mode = sys.argv[1]
if mode == "m":
    from stable import Stable as MuseTalkRuntime

    model = MuseTalkRuntime(Path("/opt/musetalk"), Path("/models/musetalk"))
else:
    from inference import StreamSDK, run, seed_everything

    model = StreamSDK(
        "/models/ditto/ditto_cfg/v0.4_hubert_cfg_trt.pkl", "/data/engines/ditto-trt10"
    )
for k in ["K06", "K04"]:
    for moving in [0, 1]:
        src = str(p / (k + (".mp4" if moving else ".png")))
        if mode == "m":
            cap = cv2.VideoCapture(src)
            frames = [cap.read()[1] for i in range(117 if moving else 1)]
            model.avatars.clear()
            model.prepare_frames(k, frames)
        for s in sorted(p.glob("*.wav"), reverse=True):
            dst = str(p / f"{k}-{s.stem}-{mode}{moving}.mp4")
            print(dst, flush=True)
            if mode == "m":
                out = cv2.VideoWriter(
                    dst, cv2.VideoWriter_fourcc(*"mp4v"), 25, (560, 700)
                )
                print(model.render(k, s, lambda a, _: out.write(a)))
                out.release()
            else:
                seed_everything(42)
                run(
                    model,
                    str(s),
                    src,
                    dst,
                    {"setup_kwargs": {"N_d": 117, "sampling_timesteps": 10}},
                )
