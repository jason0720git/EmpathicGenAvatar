"""Long lived 25 fps Ditto process on stdin/stdout inside the existing GPU worker."""

import base64
import json
import queue
import sys
from collections import deque
from pathlib import Path

import cv2
import numpy as np


def main():
    stream = sys.stdout
    sys.stdout = sys.stderr
    from core.atomic_components import motion_stitch
    from korean import lip_gate
    from live import Live, Muscles, direct_gaze, face_delta, seed_everything
    from PIL import Image

    class Avatar(Live):
        def source_index(self, j):
            return 0

        def _get_ctrl_info(self, fid):
            return self.ctrl_info.pop(fid)

        def _motion_stitch_worker(self):
            # Generate a matched closed-lip fallback for barge-in. Preserve the blink clock.
            import copy

            while not self.stop_event.is_set():
                item = self.motion_stitch_queue.get()
                if item is None:
                    self.warp_f3d_queue.put(None)
                    break
                frame_idx, d, ctrl = item
                source = self.source_info["x_s_info_lst"][frame_idx]
                alt = ctrl.pop("closed", None)
                other = copy.copy(self.motion_stitch) if alt is not None else None
                xs, xd = self.motion_stitch(source, d, **ctrl)
                self.warp_f3d_queue.put([frame_idx, xs, xd])
                if other is not None:
                    xs, xd = other(
                        source, d, **{**ctrl, "vad_alpha": 0.0, "delta_exp": alt}
                    )
                    self.warp_f3d_queue.put([frame_idx, xs, xd])

    class Sink:
        def __call__(self, x, **kw):
            ok, img = cv2.imencode(
                ".jpg", x[:, :, ::-1], [cv2.IMWRITE_JPEG_QUALITY, 94]
            )
            assert ok
            output.put(base64.b64encode(img).decode())

        def close(self):
            pass

    folder = Path(__file__).parent
    path = folder / "input.png"
    Image.open(folder / "07.png").convert("RGB").resize(
        (320, 400), Image.Resampling.LANCZOS
    ).save(path)
    output = queue.Queue()
    seed_everything(42)
    motion_stitch.ctrl_vad = lip_gate
    sdk = Avatar(
        "/models/ditto/ditto_cfg/v0.4_hubert_cfg_trt.pkl", "/data/engines/ditto-trt10"
    )
    sdk.use_vowel = False
    sdk.motion = deque(maxlen=1)
    sdk.length = 10**9
    sdk.lead = 2
    sdk.setup(
        str(path),
        str(folder / "none.mp4"),
        frame_sink=Sink(),
        online_mode=True,
        N_d=-1,
        overlap_v2=70,
        relative_d=False,
        sampling_timesteps=5,
        use_d_keys=("exp",),
        delta_eye_open_n=np.random.default_rng(42).integers(56, 135, 50).tolist(),
        overall_ctrl_info={},
    )
    print("READY", file=stream, flush=True)
    idx = 0
    flags = deque()
    for line in sys.stdin:
        samples, rows = json.loads(line)
        a = (
            np.frombuffer(base64.b64decode(samples), np.int16).astype(np.float32)
            / 32768
        )
        assert len(a) >= 9680 and len(rows) == 10
        for i, (p, y, r, gx, gy, sm, br, wide, vad, release, frown) in enumerate(rows):
            m = Muscles(
                mouth_smile=sm,
                brow_inner_up=br,
                eye_wide=wide,
                cheek_squint=0.3 * sm,
                mouth_frown=frown,
            )
            exp = (face_delta(m) + direct_gaze(gx, gy)).reshape(21, 3)
            duplicate = (vad > 0.04 or release > 0.0001) and (idx + i) % 2 == 0
            flags.append(
                1 if duplicate else (0 if vad > 0.04 or release > 0.0001 else 2)
            )
            closed = exp.copy().reshape(1, 63) if duplicate else None
            exp[19, 1] += release
            exp[20, 1] -= 0.35 * release
            sdk.ctrl_info[idx + i] = {
                "closed": closed,
                "delta_pitch": p,
                "delta_yaw": y,
                "delta_roll": r,
                "vad_alpha": vad,
                "delta_exp": exp.reshape(1, 63),
            }
        for start in (0, 3200):
            sdk.run_chunk(a[start : start + 6480])
        images = []
        for _ in range(8 if idx == 0 else 10):
            img = output.get(timeout=15)
            kind = flags.popleft()
            images.append([img, output.get(timeout=15) if kind == 1 else kind])
        idx += 10
        print("OUT" + json.dumps(images), file=stream, flush=True)
    sdk.close()


if __name__ == "__main__":
    main()
