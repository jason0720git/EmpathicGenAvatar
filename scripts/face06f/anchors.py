"""Offline syllable anchors, independent of rendered video. Not human annotations."""

import json, wave, re, numpy as np, torch
from pathlib import Path
from transformers import Wav2Vec2ForCTC, Wav2Vec2Processor

p = Path("artifacts/face06f")
old = Path("artifacts/face06e")
texts = json.loads(Path("scripts/face01/cases.json").read_bytes())
plan = json.loads((old / "plan.json").read_bytes())
torch.set_num_threads(5)
name = "kresnik/wav2vec2-large-xlsr-korean"
proc = Wav2Vec2Processor.from_pretrained(name, local_files_only=True)
model = Wav2Vec2ForCTC.from_pretrained(name, local_files_only=True).eval()
print(model.config._commit_hash, flush=True)


def align(logits, ids):
    blank = model.config.pad_token_id
    labels = np.full(len(ids) * 2 + 1, blank)
    labels[1::2] = ids
    cost = np.full(len(labels), -np.inf)
    cost[0] = 0
    back = []
    for frame in logits:
        skip = np.r_[-np.inf, -np.inf, cost[:-2]]
        skip[(labels == blank) | (labels == np.roll(labels, 2))] = -np.inf
        choices = np.array([cost, np.r_[-np.inf, cost[:-1]], skip])
        back.append(choices.argmax(0))
        cost = choices.max(0) + frame[labels]
    end = len(labels) - 2 + np.argmax(cost[-2:])
    assert np.isfinite(cost[end])
    path = []
    for b in reversed(back):
        path.append(end)
        end -= b[end]
    t = np.array(path[::-1])
    anchors = []
    for i, l in enumerate(ids):
        positions = np.where(t == 2 * i + 1)[0]
        j = positions[np.argmax(logits[positions, l])]
        anchors.append(
            (round(j * 0.02 + 0.0125, 4), round(float(np.exp(logits[j, l])), 5))
        )
    return anchors


result = {}
for s in ["sad1", "joy1", "doubt1", "long"]:
    with wave.open(str(old / (s + ".wav"))) as w:
        audio = (
            np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(float) / 32768
        )
    for k, block in enumerate(audio.reshape(-1, 74880)):
        key = plan[k][0] if s == "long" else s
        transcript = re.sub("[^가-힣]", "", texts[key][0])
        with torch.inference_mode():
            inputs = proc(block, sampling_rate=16000, return_tensors="pt").input_values
            z = model(inputs).logits[0].log_softmax(-1).numpy()
        ids = proc.tokenizer(transcript).input_ids
        assert len(ids) == len(transcript)
        rms = np.sqrt(np.mean(block.reshape(-1, 320) ** 2, axis=1))
        end = np.flatnonzero(rms > 0.006)[-1] + 1
        out = align(z[:end], ids)
        result[key] = [[ch, t, c] for ch, (t, c) in zip(transcript, out)]
        print(key, proc.decode(z.argmax(1)), result[key], flush=True)
(p / "anchors.json").write_text(
    json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8"
)
