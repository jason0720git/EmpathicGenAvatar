from pathlib import Path
import time, json, wave, sys
import numpy as np
from inference import seed_everything
from stream_pipeline_online import StreamSDK
from app.sera_rig import direct_gaze, face_delta, Muscles, nod_pitch, sera_face

p = Path("/tmp/f06d")
clock = time.perf_counter


class Live(StreamSDK):
    def _audio2motion_worker(self):
        # Keep only bounded left context. Emit the new suffix, never the zero prefix.
        hist = self.audio_feat
        prev = None
        i = 0
        while True:
            item = self.audio2motion_queue.get()
            if item is None:
                break
            hist = np.concatenate([hist, item])
            n = self.audio2motion.valid_clip_len
            if len(hist) < 80:
                continue
            assert len(hist) == 80
            cond = self.condition_handler(hist, i + self.cond_idx_start)[None]
            prev = self.audio2motion(cond, prev)[:, -80:]
            if i == 0 and self.motion_stitch.relative_d:
                self.motion_stitch.d0 = self.audio2motion.cvt_fmt(prev[:, :1])[0]
            for d in self.audio2motion.cvt_fmt(prev[:, -n:]):
                if i < 117:
                    self.motion_stitch_queue.put([i, d, self._get_ctrl_info(i)])
                i += 1
            hist = hist[n:]
        self.motion_stitch_queue.put(None)


class Sink:
    def __init__(self):
        self.frames = []
        self.times = []

    def __call__(self, x, **kw):
        self.times.append(clock() - self.t)
        self.frames.append(x.copy())

    def close(self):
        pass


def rig(s, mode):
    out = {}
    effort = 0.0
    for i, r in enumerate(json.loads((p / (s + ".json")).read_text())):
        a, b, c, x, y, u, v, d, w, q, h, m, f, g = r
        exp = face_delta(
            Muscles(
                brow_inner_up=u,
                brow_outer_up_left=v,
                brow_outer_up_right=v,
                brow_down=d,
                eye_wide=w,
                eye_squint=q,
                cheek_squint=h,
                mouth_smile=m,
                mouth_frown=f,
            )
        )
        nod = nod_pitch(i / 25 - 1.36, 3.2, 0.76) if s != "doubt1" else 0
        if mode in ("fast", "clean", "soft"):
            stance, emotion = {
                "sad1": ("comfort", "sad"),
                "joy1": ("celebrate", "happy"),
                "doubt1": ("listen", "question"),
            }[s]
            exp = 0.6 * exp + sera_face(stance, emotion, 0.75, i / 25, g)
            if s == "sad1":
                exp += face_delta(Muscles(mouth_frown=0.4))
            x = float(np.clip(x * 1.65, -0.40, 0.40))
            nod *= 1.28
        vad = 1.0
        if mode == "soft":
            effort += (0.35 if g > effort else 0.14) * (g - effort)
            if s == "joy1":
                exp *= 0.30 + 0.64 * effort
                vad = 0.42 + 0.58 * effort
            elif s == "doubt1":
                exp += face_delta(Muscles(mouth_frown=0.36, brow_compress=0.20))
                x *= 1.28
            else:
                exp *= 0.8 + 0.15 * effort
        out[i] = dict(
            vad_alpha=vad,
            delta_pitch=a + nod,
            delta_yaw=b,
            delta_roll=c,
            delta_exp=(exp + direct_gaze(x, y)).reshape(1, 63),
        )
    return out


sdk = Live(
    "/models/ditto/ditto_cfg/v0.4_hubert_cfg_trt.pkl", "/data/engines/ditto-trt10"
)
for s in ["sad1", "joy1", "doubt1"]:
    src = "sad1" if s == "joy1" else "joy1"
    with wave.open(str(p / (s + ".wav"))) as w:
        pcm = np.frombuffer(w.readframes(74880), np.int16).astype(np.float32) / 32768
    assert len(pcm) == 74880
    buf = np.pad(pcm, (1920, 4000))
    for mode in sys.argv[1:]:
        seed_everything(42)
        sink = Sink()
        t = clock()
        sdk.setup(
            str(p / f"Long-{src}.mp4"),
            "/tmp/test06d.mp4",
            frame_sink=sink,
            online_mode=True,
            smo_k_s=1 if mode in ("clean", "soft") else 13,
            overlap_v2=70,
            N_d=117,
            relative_d=mode == "rel",
            sampling_timesteps=5 if mode in ("fast", "clean", "soft") else 10,
        )
        sdk.setup_Nd(
            N_d=117, ctrl_info=rig(s, mode) if mode not in ("rel", "abs") else {}
        )
        sink.t = clock()
        for j in range(0, len(pcm), 3200):
            time.sleep(max(0, sink.t + min(len(pcm), j + 4560) / 16000 - clock()))
            sdk.run_chunk(buf[j : j + 6480])
        sdk.close()
        print(s, mode, len(sink.times), sink.times[:1], sink.times[-1:])
        assert len(sink.times) == 117
        name = p / f"{s}-{mode}"
        name.with_suffix(".json").write_text(
            json.dumps(dict(setup=sink.t - t, times=sink.times))
        )
        np.save(name, np.array(sink.frames))
