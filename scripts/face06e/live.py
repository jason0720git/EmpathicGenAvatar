import time, json, sys, wave
from pathlib import Path
from inference import seed_everything
from stream_pipeline_online import StreamSDK
from app.sera_rig import face_delta, sera_face, Muscles, nod_pitch, direct_gaze
import numpy as np

p = Path("/tmp/f06e")
clock = time.perf_counter


class Live(StreamSDK):
    def source_index(self, j):
        k = j % 232
        return min(k, 232 - k)

    def _audio2motion_worker(self):
        hist = self.audio_feat
        prev = None
        i = 0
        while True:
            item = self.audio2motion_queue.get()
            if item is None:
                break
            hist = np.concatenate([hist, item])
            if len(hist) < 80:
                continue
            assert len(hist) == 80
            cond = self.condition_handler(hist, i + self.cond_idx_start)[None]
            prev = self.audio2motion(cond, prev)[:, -80:]
            for d in self.audio2motion.cvt_fmt(prev[:, -10:]):
                j = i - self.lead
                if 0 <= j < self.length:
                    # Mirror a pre-registered sequence for the extended stress test.
                    if self.use_vowel:
                        exp = d["exp"].reshape(21, 3)
                        lift = (
                            float(np.clip((0.039 - exp[19, 1]) * 0.92, 0, 0.032))
                            * self.sonority[j]
                        )
                        exp[19, 1] += lift
                        exp[20, 1] -= lift * 0.35
                        exp[17, 1] -= lift * 0.07
                    self.motion.append(d["exp"].copy().reshape(21, 3))
                    self.motion_stitch_queue.put(
                        [self.source_index(j), d, self._get_ctrl_info(j)]
                    )
                i += 1
            hist = hist[10:]
        self.motion_stitch_queue.put(None)


class Sink:
    def __init__(self, path, n):
        self.frames = np.lib.format.open_memmap(
            path, mode="w+", dtype=np.uint8, shape=(n, 400, 320, 3)
        )
        self.times = []

    def __call__(self, x, **kw):
        self.frames[len(self.times)] = x
        self.times.append(clock() - self.t)

    def close(self):
        self.frames.flush()


def controls(s, m, a, folder=None, sequence=False):
    folder = folder or p
    rows = json.loads((folder / (s + ".json")).read_text())
    plan = json.loads((folder / "plan.json").read_text())
    rms = np.sqrt((a.reshape(-1, 640) ** 2).mean(1))
    out = {}
    gate = 0
    energy = 0.0
    src = np.loadtxt(folder / "source.csv")[:, 1]
    for i, r in enumerate(rows):
        pitch, yaw, roll, x, y, u, v, d, w, q, h, sm, f, g = r
        j = i % 117
        key = s
        if s == "long":
            key, _, cfg = plan[i // 117]
            stance, emotion = cfg["stance"], cfg["expression"]
        else:
            stance, emotion = {
                "sad1": ("comfort", "sad"),
                "joy1": ("celebrate", "happy"),
                "doubt1": ("listen", "question"),
            }[s]
        active = float(np.clip((rms[i] - 0.003) / 0.012, 0, 1))
        gate = max(active, gate * 0.46)
        vad = max(gate, 0.58 * min(1, rms[min(i + 1, len(rms) - 1)] / 0.018))
        if m == "still":
            out[i] = dict(
                vad_alpha=0.0,
                delta_exp=face_delta(Muscles(mouth_frown=0.62)).reshape(1, 63),
            )
            continue
        if m == "base":
            continue
        if m.startswith("probe"):
            z = np.zeros((21, 3), np.float32)
            z[20, 1] = 0.012 if m == "probeP" else -0.012
            out[i] = dict(delta_exp=z.reshape(1, 63))
            continue
        if m == "rawmouth":
            out[i] = dict(vad_alpha=vad)
            continue
        age = j / 25
        fade = min(1, (116 - j) / 10)
        exp = face_delta(
            Muscles(
                brow_inner_up=u,
                brow_outer_up_left=v,
                brow_outer_up_right=v,
                brow_down=d,
                eye_wide=w,
                eye_squint=q,
                cheek_squint=h,
                mouth_smile=sm,
                mouth_frown=f,
            )
        )
        exp = 0.48 * exp + sera_face(stance, emotion, 0.63, age, g) * fade
        if key.startswith("doubt"):
            exp += (
                face_delta(Muscles(brow_compress=0.26, mouth_frown=0.16))
                * fade
                * min(1, j / 9)
            )
        nod = 0
        if stance in ("comfort", "celebrate", "encourage") and m != "nonod":
            nod = nod_pitch(age - (1.42 if stance == "comfort" else 0.83), 4.2, 0.76)
        gaze = (
            direct_gaze(
                float(np.clip(x * 2.2, -0.48, 0.48)),
                float(np.clip(y * 0.75, -0.18, 0.05)),
            )
            if m != "noeye"
            else 0
        )
        if m != "rig":
            # Source-specific resting smile, measured during registration.
            strength = src[i if sequence else min(i % 232, 232 - i % 232)]
            weight = float(np.clip((strength - 0.18) / 0.62, 0, 1))
            if stance != "celebrate":
                exp += face_delta(
                    Muscles(mouth_frown=0.84 * weight, brow_inner_up=0.15 * weight)
                )
                exp[20, 1] += 0.006 * weight * (1 - active)
            if m == "mouth":
                exp *= 0
                gaze = 0
                pitch = yaw = roll = nod = 0
            # Local amplitude supports vowel openings without shifting the entire face.
            power = np.clip((rms[i] - 0.008) / 0.069, 0, 1)
            energy += 0.70 * (power - energy)
            exp[20, 1] -= 0.014 * energy
            vad = min(1.0, max(0.12, vad) * (0.72 + 0.28 * energy))
            if m != "noeye" and m != "mouth":
                gaze *= 1.47
        out[i] = dict(
            vad_alpha=vad,
            delta_pitch=pitch + nod,
            delta_yaw=yaw,
            delta_roll=roll,
            delta_exp=(exp + gaze).reshape(1, 63),
        )
    return out


if __name__ == "__main__":
    sdk = Live(
        "/models/ditto/ditto_cfg/v0.4_hubert_cfg_trt.pkl", "/data/engines/ditto-trt10"
    )
    cache = None
    for job in sys.argv[1:]:
        s, m, lead, rep = job.split("-")
        name = p / job
        with wave.open(str(p / (s + ".wav"))) as w:
            a = (
                np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float32)
                / 32768
            )
        n = len(a) // 640
        power = np.abs(np.fft.rfft(a.reshape(-1, 640) * np.hanning(640))) ** 2
        ratio = power[:, 14:48].sum(1) / (power.sum(1) + 1e-9)
        sdk.sonority = np.clip((ratio - 0.12) / 0.25, 0, 1) * np.clip(
            (np.sqrt((a.reshape(-1, 640) ** 2).mean(1)) - 0.015) / 0.055, 0, 1
        )
        sdk.use_vowel = m == "vowel"
        sdk.motion = []
        sdk.length = n
        sdk.lead = int(lead)
        track = controls(s, m, a)
        seed_everything(42)
        sink = Sink(name.with_suffix(".npy"), n)
        start = clock()
        sdk.setup(
            str(p / "source.mp4"),
            "/tmp/06e.mp4",
            frame_sink=sink,
            online_mode=True,
            source_info=cache,
            smo_k_s=1,
            overlap_v2=70,
            N_d=117,
            relative_d=False,
            sampling_timesteps=5,
            overall_ctrl_info={},
        )
        cache = sdk.source_info
        sdk.setup_Nd(N_d=n, ctrl_info=track)
        buf = np.pad(a, (1920, 12800))
        sink.t = clock()
        for j in range(0, ((n + sdk.lead + 9) // 10) * 6400, 3200):
            time.sleep(max(0, sink.t + min(len(a), j + 4560) / 16000 - clock()))
            sdk.run_chunk(buf[j : j + 6480])
        sdk.close()
        assert len(sink.times) == n
        np.save(p / (job + ".motion.npy"), np.array(sdk.motion))
        name.with_suffix(".json").write_text(
            json.dumps(dict(setup=sink.t - start, times=sink.times))
        )
        print(
            job,
            sink.times[0],
            sink.times[-1],
            max(sink.times - np.arange(n) / 25),
            flush=True,
        )
