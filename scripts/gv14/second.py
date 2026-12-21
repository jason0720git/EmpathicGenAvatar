"""Exploratory recognizer replacement under matched observed prefix lengths."""

import json
import sys
import time
from pathlib import Path

from hear import combine, root, signal

sys.path.append(str(root / "deps"))
gpu = "gpu" in sys.argv
if gpu:
    import os

    import torch

    lib = Path(torch.__file__).parent / "lib"
    dll = os.add_dll_directory(str(lib))
    os.environ["PATH"] = str(lib) + os.pathsep + os.environ["PATH"]
from faster_whisper import WhisperModel

model = WhisperModel(
    str(
        Path.home()
        / ".cache/huggingface/hub/models--mobiuslabsgmbh--faster-whisper-large-v3-turbo/snapshots/0a363e9161cbc7ed1431c9597a8ceaf0c4f78fcf"
    ),
    device="cuda" if gpu else "cpu",
    compute_type="float16" if gpu else "int8",
    cpu_threads=8,
)
from faster_whisper.feature_extractor import FeatureExtractor

model.feature_extractor = FeatureExtractor(feature_size=128)
recheck = "recheck" in sys.argv
filename = "recheck.json" if recheck else "gpu.json" if gpu else "whisper.json"
for path in sorted(root.glob("guest_*/asr.json")):
    out = path.with_name(filename)
    if out.exists():
        continue
    v = signal(path.parent.name)
    rows = []
    for row in json.loads(path.read_bytes()):
        if row["size"] != 15:
            continue
        import numpy as np

        samples = (
            v
            if row["snr"] is None
            else v
            + np.random.default_rng(67).normal(0, 2000 * 10 ** (-10 / 20), v.shape)
        )
        if recheck:
            prior = json.loads(path.with_name("gpu.json").read_bytes())[len(rows)]
            if not prior["text"].strip().startswith(("네", "예", "아 네")):
                rows.append(dict(prior, wait=600))
                continue
        a = (
            samples[row["start"] - 1 : row["start"] + (29 if recheck else 14)]
            .flatten()
            .astype("float32")
            / 32768
        )
        tic = time.perf_counter()
        segments, _ = model.transcribe(
            a,
            language="ko",
            beam_size=1,
            temperature=0,
            condition_on_previous_text=False,
            without_timestamps=True,
            max_new_tokens=12,
        )
        text = "".join(s.text for s in segments)
        ms = round(1000 * (time.perf_counter() - tic), 2)
        decision = combine(text, row["raw"])
        if recheck:
            decision = (
                "cancel"
                if any(
                    w in text.replace(" ", "")
                    for w in ("근데", "그런", "하지만", "아니", "바꿔")
                )
                else prior["fusion"]
            )
        rows.append(
            dict(
                row,
                text=text,
                ms=ms,
                word=combine(text, "cancel"),
                fusion=decision,
                wait=1200 if recheck else 600,
            )
        )
    out.write_text(json.dumps(rows))
    print(path.parent.name, rows[0]["text"], rows[0]["ms"], flush=True)

from evaluate import report

if recheck:
    sys.exit(0)
metrics = report(
    {
        p.parent.name: json.loads(p.read_bytes())
        for p in root.glob("guest_*/" + filename)
    },
    [15],
)
(
    root / ("revised.json" if recheck else "accelerated.json" if gpu else "second.json")
).write_text(json.dumps(metrics))
print(metrics["all-None-15"])
