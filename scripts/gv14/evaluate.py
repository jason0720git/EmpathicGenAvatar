"""Group by prompt; repeated voices are paired, never counted as independent speakers."""

import json

import numpy as np
from hear import combine, root


def report(data, sizes=(8, 15, 24)):
    results = {}
    for group, indices in [
        ("known", range(8)),
        ("new", range(8, 12)),
        ("all", range(12)),
    ]:
        for noise in [None, 10]:
            for size in sizes:
                rows = []
                for voice in ["coral", "onyx"]:
                    block = []
                    for i in indices:
                        row = next(
                            r
                            for r in data[f"guest_{voice}_{i}"]
                            if r["size"] == size and r["snr"] == noise
                        )
                        block.append(
                            dict(
                                row,
                                i=i,
                                voice=voice,
                                gold="cancel" if i % 2 else "keep",
                            )
                        )
                    for j, row in enumerate(block):
                        row["swap"] = combine(block[j - 1]["text"], row["raw"])
                    rows.extend(block)
                summary = {}
                for mode in ["raw", "word", "fusion", "swap"]:
                    summary[mode] = [
                        sum(r[mode] == r["gold"] and r["gold"] == g for r in rows)
                        for g in ["keep", "cancel"]
                    ]
                delta = np.array(
                    [
                        int(r["fusion"] == r["gold"]) - int(r["raw"] == r["gold"])
                        for r in rows
                    ]
                ).reshape(2, -1)
                boot = (
                    np.random.default_rng(14)
                    .choice(delta.mean(axis=0), size=(10000, len(indices)))
                    .mean(axis=1)
                )
                summary.update(
                    ci=np.percentile(100 * boot, [2.5, 97.5]).round(1).tolist(),
                    wins=int((delta > 0).sum()),
                    loss=int((delta < 0).sum()),
                    ms=np.percentile([r["ms"] for r in rows], [50, 95])
                    .round(1)
                    .tolist(),
                    byVoice=[
                        sum(r["fusion"] == r["gold"] for r in rows if r["voice"] == v)
                        for v in ["coral", "onyx"]
                    ],
                )
                results[f"{group}-{noise}-{size}"] = summary
    return results


if __name__ == "__main__":
    data = {
        p.parent.name: json.loads(p.read_bytes()) for p in root.glob("guest_*/asr.json")
    }
    results = report(data)
    (root / "evaluation.json").write_text(json.dumps(results))
    for k, v in results.items():
        if "all" in k or k.endswith("None-15"):
            print(k, v)
