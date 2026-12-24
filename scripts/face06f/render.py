import time, json, sys, wave
import numpy as np
from live import Live, Sink, controls, seed_everything
from quiet import p, moderate


class Reel(Live):
    def source_index(self, j):
        return j


sdk = Reel(
    "/models/ditto/ditto_cfg/v0.4_hubert_cfg_trt.pkl", "/data/engines/ditto-trt10"
)
cache = None
for job in sys.argv[1:]:
    s, m = job.split("-")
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
    sdk.use_vowel = True
    sdk.motion = []
    sdk.length = n
    sdk.lead = 2
    track = moderate(controls(s, "vowel", a, folder=p, sequence=True), s, m)
    seed_everything(42)
    sink = Sink(p / (job + ".npy"), n)
    start = time.perf_counter()
    if cache and len(cache["x_s_info_lst"]) != n:
        cache = None
        sdk.source_info = None
    sdk.setup(
        str(p / "source.mp4"),
        "/tmp/f06f/tmp.mp4",
        frame_sink=sink,
        online_mode=True,
        source_info=cache,
        smo_k_s=1,
        overlap_v2=70,
        N_d=n,
        relative_d=False,
        sampling_timesteps=5,
        overall_ctrl_info={},
    )
    cache = sdk.source_info
    assert len(cache["x_s_info_lst"]) == n
    sdk.setup_Nd(N_d=n, ctrl_info=track)
    buf = np.pad(a, (1920, 12800))
    sink.t = time.perf_counter()
    for j in range(0, ((n + 11) // 10) * 6400, 3200):
        time.sleep(max(0, sink.t + min(len(a), j + 4560) / 16000 - time.perf_counter()))
        sdk.run_chunk(buf[j : j + 6480])
    sdk.close()
    assert len(sink.times) == n
    (p / (job + ".json")).write_text(
        json.dumps(dict(setup=sink.t - start, times=sink.times))
    )
    print(
        job,
        sink.t - start,
        sink.times[-1],
        max(sink.times - np.arange(n) / 25),
        flush=True,
    )
