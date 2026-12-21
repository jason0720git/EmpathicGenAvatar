"""Run locally cached Korean XLSR on arrived audio only. No endpoint or transcript input."""

import json
import sys
import time
import wave
from pathlib import Path

import numpy as np

sys.path.insert(0, "scripts/gv13")
from study import stream

root = Path("artifacts/gv14")


def signal(key):
    with wave.open(str(root / key / "voice.wav")) as w:
        return (
            np.frombuffer(w.readframes(74400), "<i2")[:74240]
            .reshape(-1, 640)
            .astype(float)
        )


def combine(text, acoustic):
    t = text.replace(" ", "")
    if any(
        x in t
        for x in (
            "아니",
            "아뇨",
            "아녀",
            "아니오",
            "안돼",
            "잠깐",
            "잠시",
            "저기",
            "근데",
            "그런데",
            "바꿔",
        )
    ):
        return "cancel"
    if t.startswith(("네", "예", "맞", "알겠", "응", "그렇", "그쵸", "아네")):
        return "keep"
    return acoustic


def recognize(keys):
    import torch
    from transformers import Wav2Vec2ForCTC, Wav2Vec2Processor

    model_id = "kresnik/wav2vec2-large-xlsr-korean"
    device = "cuda" if torch.cuda.is_available() else "cpu"
    proc = Wav2Vec2Processor.from_pretrained(model_id, local_files_only=True)
    model = (
        Wav2Vec2ForCTC.from_pretrained(model_id, local_files_only=True)
        .to(device)
        .eval()
    )
    print(device, model.config._commit_hash, flush=True)

    def decode(block):
        t = time.perf_counter()
        values = proc(
            block.flatten(), sampling_rate=16000, return_tensors="pt"
        ).input_values.to(device)
        with torch.inference_mode():
            ids = model(values).logits.argmax(-1).cpu()
        return proc.batch_decode(ids)[0], round((time.perf_counter() - t) * 1000, 2)

    decode(np.zeros((15, 640)))
    for k in keys:
        out = root / k / "asr.json"
        if out.exists():
            continue
        a = signal(k)
        rows = []
        for snr in [None, 10]:
            v = a
            if snr:
                # Fixed noise level referenced to a nominal 2000 RMS speech signal.
                v = a + np.random.default_rng(67).normal(
                    0, 2000 * 10 ** (-snr / 20), a.shape
                )
            start, stop, action = list(stream(v))[-1]
            if start is None:
                raise ValueError(k)
            for size in [8, 15, 24]:
                text, ms = decode(v[start - 1 : start - 1 + size])
                raw = action if stop <= start - 1 + size else "cancel"
                rows.append(
                    {
                        "size": size,
                        "snr": snr,
                        "start": start,
                        "stop": stop,
                        "text": text,
                        "ms": ms,
                        "raw": raw,
                        "word": combine(text, "cancel"),
                        "fusion": combine(text, raw),
                    }
                )
        out.write_text(json.dumps(rows))
        print(k, rows[1]["text"], rows[1]["fusion"], flush=True)


if __name__ == "__main__":
    keys = [
        k
        for k in json.loads(Path("scripts/gv14/cases.json").read_bytes())
        if k.startswith("guest_")
    ]
    recognize([k for k in keys if ("ash" in k) == ("dev" in sys.argv)])
