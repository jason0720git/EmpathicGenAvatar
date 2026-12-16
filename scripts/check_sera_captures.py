"""Regression checks on measured pixels from app.audit_sera, with no model imports."""
import argparse
import json
from pathlib import Path
from statistics import median


def aperture(frame):
    return (frame["open_l"] + frame["open_r"]) / 2


def static_checks(rows):
    # Each marker is a directional proxy. A pass does not establish AU isolation.
    axes = {
        "brow_inner_up": ("inner", 1), "brow_down": ("inner", -1),
        "brow_outer_up_left": ("outer_l", 1), "brow_outer_up_right": ("outer_r", 1),
        "brow_compress": ("knit", -1), "eye_wide": ("aperture", 1),
        "eye_squint": ("aperture", -1), "cheek_squint": ("aperture", -1),
        "mouth_smile": ("corner", 1), "mouth_frown": ("corner", -1),
        "mouth_dimple": ("corner", 1),
    }
    def marker(key, metric):
        return aperture(rows[key]) if metric == "aperture" else rows[key][metric]

    def delta(key, metric):
        return marker(key, metric) - marker("v5-neutral-0", metric)

    for action, (metric, direction) in axes.items():
        half, full = (delta(action + "-" + strength, metric) for strength in ("0.5", "1"))
        yield action, 0 < direction * half < direction * full, [half, full]
    gap = delta("mouth_smile-1", "gap")
    yield "smile_gap", abs(gap) < .01, [gap]
    for name, sign in (("pitch", 1), ("roll", -1), ("yaw", -1), ("x", 1), ("y", -1)):
        axis, metric = (("gaze-" + name, "iris_" + name) if len(name) == 1
                        else (name + "_deg", name))
        low, high = (delta(axis + "-" + side, metric) for side in ("-1", "1"))
        yield axis, sign * low < 0 < sign * high, [low, high]
    for head in (-10, 10):
        left, center, right = (rows[f"coupled-{head}-{x}"]["iris_x"] for x in (-1, 0, 1))
        yield f"gaze_at_yaw_{head}", left < center < right, [left, center, right]
    before, peak, after = (aperture(rows[f"blink-{i}"]) for i in (0, 3, 6))
    yield "blink", peak < .25 * before and abs(after - before) < .02, [before, peak, after]
    pitch = delta("nod-8", "pitch")
    yield "nod", pitch > 2 and abs(delta("nod-16", "pitch")) < 1, [pitch]


def browser_checks(frames, report):
    applied = {e["seq"]: e["pts_ms"] for e in report["events"] if e["type"] == "control.applied"}
    _, blink, nod, gaze, reset = [applied[m["seq"]] for m in report["sent"]]

    def window(low, high, get):
        values = [get(f) for f in frames if low <= f["pts"] <= high]
        if not values:
            raise ValueError(f"Missing displayed frames between {low} and {high} ms")
        return values

    before = median(window(blink-500, blink-40, aperture))
    peak = min(window(blink+80, blink+160, aperture))
    after = median(window(blink+360, nod-40, aperture))
    yield "blink", peak < .5 * before and after > .7 * before, [before, peak, after]
    pitch = lambda f: f["pitch"]
    movement = median(window(nod+240, nod+400, pitch)) - median(window(blink+360, nod-40, pitch))
    yield "nod", movement > 2, [movement]
    pupil = lambda f: f["iris_x"]
    left = median(window(blink-500, blink-40, pupil))
    right = median(window(gaze+600, reset-40, pupil))
    center = median(window(reset+700, reset+1300, pupil))
    yield "gaze_and_reset", left < center < right and right-left > .08, [left, right, center]
    gaps = window(blink+360, reset-40, lambda f: f["gap"])
    yield "mouth_motion", max(gaps)-min(gaps) > .06, [min(gaps), max(gaps)]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folders", nargs="+", type=Path, help="Avatar or browser directories with scores.json")
    args = parser.parse_args()
    failed = False
    for folder in args.folders:
        rows = json.loads((folder/"scores.json").read_text(encoding="utf-8"))
        if isinstance(rows, list):
            checks = browser_checks(rows, json.loads((folder/"report.json").read_text(encoding="utf-8")))
        else:
            checks = static_checks(rows)
        for name, ok, values in checks:
            print(folder.name, "PASS" if ok else "FAIL", name, *(f"{v:.4f}" for v in values))
            failed |= not ok
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
