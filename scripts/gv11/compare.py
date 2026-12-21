"""Score the decoded deliverable, not the input control values."""

import hashlib
import json
import subprocess
import sys

import cv2
import numpy as np
from common import r, root
from contact import trace


def report(name, parts):
    path = root / (name + ".mp4")
    sig = subprocess.check_output(
        [r.ff, "-v", "error", "-i", str(path), "-map", "0:a", "-f", "s16le", "-"]
    )
    assert len(sig) >= sum(p["count"] for p in parts) * 1280
    read = r.read_frames(path)
    last = None
    tail = np.zeros(10)
    stats = []
    for part in parts:
        v = [next(read) for _ in range(part["count"])]
        assert all(x.shape == (768, 432, 3) for x in v)
        seq = [cv2.resize(x, (384, 672), interpolation=cv2.INTER_AREA) for x in v]
        shoe = trace(seq)
        x = np.stack(
            [cv2.resize(f, (108, 192), interpolation=cv2.INTER_AREA) for f in v]
        ).astype("float32")
        if last is None:
            last = x[0]
        diff = np.abs(np.diff(np.concatenate(([last], x)), axis=0))
        last = x[-1]
        body = diff[:, 34:140].mean((1, 2, 3))
        face = diff[:, 7:33, 40:69].mean((1, 2, 3))
        join = max(float(np.max(body[:10])), float(np.max(tail)))
        tail = body[-10:]
        peak = int(np.argmax(body))
        row = {
            "key": part["key"],
            "join": float(join),
            "cut": float(body[0]),
            "peak": float(body.max()),
            "at": peak,
            "face": float(face[:10].max()),
            "shoe": float(np.ptp(shoe, axis=0).max()),
            "activity": float(body[10:-8].mean()),
        }
        stats.append(row)

        def strip(ids, w=100, v=v):
            return cv2.hconcat(
                [
                    cv2.resize(
                        v[j], (w, round(w * 16 / 9)), interpolation=cv2.INTER_AREA
                    )
                    for j in ids
                ]
            )

        slug = name + "-" + part["key"]
        cv2.imwrite(
            str(root / (slug + ".jpg")),
            strip(np.linspace(0, len(v) - 1, 10).round().astype(int)),
        )
        cv2.imwrite(
            str(root / (slug + "-peak.jpg")),
            cv2.hconcat(
                [
                    cv2.resize(v[j][108:464], (141, 116))
                    for j in range(max(0, peak - 3), min(len(v), peak + 4))
                ]
            ),
        )
        cv2.imwrite(str(root / (slug + "-join.jpg")), strip([0, 1, 3, 5, 7, 9], 90))
    assert next(read, None) is None
    data = {
        "frames": sum(p["count"] for p in parts),
        "sha": hashlib.sha256(path.read_bytes()).hexdigest(),
        "audio": hashlib.sha256(sig).hexdigest(),
        "rows": stats,
    }
    for key, group in [("dev", stats[1:8]), ("check", stats[8:]), ("all", stats[1:])]:
        data[key] = {
            k: round(float(np.mean([row[k] for row in group])), 3)
            for k in ("join", "cut", "peak", "face", "shoe", "activity")
        }
    print(name, data["all"], flush=True)
    (root / (name + ".json")).write_text(json.dumps(data, indent=2))


if __name__ == "__main__":
    parts = json.loads((root / "plan.json").read_bytes())
    for variant in sys.argv[1:] or [
        "old",
        "raw",
        "fixed",
        "firstpass",
        "flow",
        "wide",
        "final",
    ]:
        report(variant, parts)
    reports = [
        json.loads(p.read_bytes())
        for p in [
            root / (k + ".json")
            for k in ("old", "raw", "fixed", "firstpass", "flow", "wide", "final")
        ]
        if p.is_file()
    ]
    assert len({x["audio"] for x in reports}) == 1
