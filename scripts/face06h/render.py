"""Offline Ditto batch. Restrict corrections to the latent pose, keep original pupil and eyelid channels."""

from pathlib import Path
import numpy as np, json, time, wave, sys
from scipy.ndimage import gaussian_filter1d as smooth
from live import Live, Sink, controls, seed_everything
from quiet import cues
from app.sera_rig import Muscles, face_delta

root = Path(__file__).resolve().parent


class Direct(Live):
    def source_index(self, i):
        return i


def control(folder, a, version):
    base = version == "E"
    beats = json.loads((folder / "beats.json").read_bytes())
    plan = json.loads((folder / "plan.json").read_bytes())
    src = np.loadtxt(folder / "source.csv")
    track = controls(
        "long", "vowel" if base else "nonod", a, folder=folder, sequence=True
    )
    closure = cues([b["anchors"] for b in beats], len(track))[0]
    pitch, roll = smooth(src[:, [8, 4]], 3, axis=0).T
    nod = np.zeros(len(track))
    # Never add a fixed beat at the beginning of every turn. A listening response
    # is permitted after an effort or a completed idea. Check native motion first.
    for seg, b in enumerate(beats):
        if b["gesture"] or b["question"]:
            continue
        i = seg * 117
        if b["index"] % 2 == 0:
            if b["index"] not in (4, 12, 18, 24, 28):
                continue
            peak = 91
        elif plan[seg][2]["stance"] in ("celebrate", "encourage") and b["anchors"]:
            peak = round(25 * b["anchors"][-4][1])
        else:
            continue
        at = i + peak
        if (
            np.ptp(pitch[max(i, at - 15) : at + 15]) > 2.3
            or np.ptp(roll[at - 14 : at + 13]) > 4.5
        ):
            continue
        u = np.arange(len(nod)) - at
        nod += 1.8 * np.exp(-0.5 * (u / np.where(u < 0, 5.5, 8.5)) ** 2)
    calibrated = float(sys.argv[2])
    joint = version in ("J", "K")
    if joint:
        # Give the nearest actual video sample a full closure, retaining the vowel release.
        for b, row in enumerate(beats):
            for ch, t, confidence in row["anchors"]:
                if confidence >= 0.001 and (ord(ch) - 44032) // 588 in (6, 7, 8, 17):
                    at = b * 117 + round(t * 25) - 2
                    if 0 <= at < len(track):
                        closure[at] = 1
    for i, k in track.items():
        k["vad_alpha"] *= float(1 - (0.98 if joint else 0.62) * closure[i])
        exp = k["delta_exp"].reshape(21, 3)
        exp[20, 1] *= 1 - 0.5 * closure[i]
        if version == "probe":
            k["delta_pitch"] = float((-5, 0, 5)[i % 117 // 39])
            k["delta_roll"] = 0.0
        elif not base:
            # Camera-relative H05 correction. Dampen a downward source and smooth out high-rate turns.
            offset = np.clip(3.6 + 0.46 * (pitch[i] - 19), 1, 5)
            k["delta_pitch"] = float(
                calibrated * (-offset + nod[i]) + 0.45 * k["delta_pitch"]
            )
            k["delta_roll"] = float(
                0.5 * k["delta_roll"]
                + np.clip((smooth_roll[i] - roll[i]) * 0.55, -1.5, 1.5)
            )
            k["delta_yaw"] = float(k["delta_yaw"] * 0.65)
            if (
                version in ("F", "R", "J", "K")
                and plan[i // 117][2]["expression"] == "sad"
            ):
                t = min(1, (i % 117) / 12, (116 - i % 117) / 12)
                exp += face_delta(
                    Muscles(mouth_frown=0.32 * t, brow_inner_up=0.10 * t)
                ).reshape(21, 3)
        k["delta_exp"] = np.ascontiguousarray(exp.reshape(1, 63), dtype=np.float32)
    if version in ("R", "J", "K"):
        # Cross-check pitch with visible vertical translation to avoid following jaw motion alone.
        ref = np.loadtxt(folder / "feedback.csv")
        assert ref.shape == (len(track), 13)
        y, p = smooth(ref[:, [3, 8]], 1.6, axis=0).T
        dy = y - smooth(y, 7)
        dp = p - smooth(p, 7)
        correction = np.where(
            dy * dp > 0, np.sign(dp) * np.minimum(abs(dp), abs(dy) * 1.6), 0.0
        )
        bias = np.maximum(0, smooth(p, 12) - 16)
        for i, c in enumerate(
            smooth(np.clip(0.98 * correction + 0.63 * bias, -1.8, 2.4), 1)
        ):
            track[i]["delta_pitch"] -= float(calibrated * c)
    if version == "K":
        # The latent pose is confined to a face crop. Keep quick whole-head turns
        # in the source and blend out competing local rotations at high speed.
        rate = smooth(abs(np.gradient(roll)) * 25, 3)
        for axis in ("delta_yaw", "delta_roll", "delta_pitch"):
            values = np.array([k[axis] for k in track.values()])
            slow = smooth(values, 4)
            weight = np.clip((rate - 2) / 7, 0, 1)
            for i, k in track.items():
                k[axis] = float(
                    (1 - weight[i]) * values[i]
                    + weight[i] * slow[i] * (1 if axis == "delta_pitch" else 0.25)
                )
    return track


version = sys.argv[1]
folder = root
with wave.open(str(folder / "long.wav")) as w:
    a = np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float32) / 32768
smooth_roll = smooth(np.loadtxt(folder / "source.csv")[:, 4], 8)
if version in ("baseline", "probe_ko", "front", "art", "tuned"):
    from korean import configure

    track = configure(folder, a, version, control)
else:
    track = control(folder, a, version)
if version == "probe":
    a = a[: 117 * 640]
n = len(a) // 640
sdk = Direct(
    "/models/ditto/ditto_cfg/v0.4_hubert_cfg_trt.pkl", "/data/engines/ditto-trt10"
)
power = np.abs(np.fft.rfft(a.reshape(-1, 640) * np.hanning(640))) ** 2
ratio = power[:, 14:48].sum(1) / (power.sum(1) + 1e-9)
sdk.sonority = np.clip((ratio - 0.12) / 0.25, 0, 1) * np.clip(
    (np.sqrt((a.reshape(-1, 640) ** 2).mean(1)) - 0.015) / 0.055, 0, 1
)
sdk.use_vowel = True
sdk.motion = []
sdk.length = n
sdk.lead = 2
seed_everything(42)
sink = Sink(folder / "output.npy", n)
start = time.perf_counter()
sdk.setup(
    str(folder / "source.mp4"),
    str(folder / "tmp.mp4"),
    frame_sink=sink,
    online_mode=True,
    smo_k_s=1,
    overlap_v2=70,
    N_d=n,
    relative_d=False,
    sampling_timesteps=5,
    overall_ctrl_info={},
)
assert len(sdk.source_info["x_s_info_lst"]) == n
if version == "tuned":
    from korean import blink

    blink(track, sdk.source_info["x_s_info_lst"], np.loadtxt(folder / "source.csv"))
sdk.setup_Nd(N_d=n, ctrl_info=track)
buf = np.pad(a, (1920, 12800))
sink.t = time.perf_counter()
for j in range(0, ((n + 11) // 10) * 6400, 3200):
    sdk.run_chunk(buf[j : j + 6480])
sdk.close()
assert len(sink.times) == n
np.savetxt(
    folder / "pose.csv",
    [[k["delta_pitch"], k["delta_yaw"], k["delta_roll"]] for k in track.values()],
)
print(version, n, sink.t - start, sink.times[-1], flush=True)
