"""Measure paired neutral-relative motion. Never use test sequences to fit a profile."""
import argparse
import json
from pathlib import Path

import numpy as np

from .cog_calibration import reference_targets
from .cog_landmarks import detector, features, measure
from .paired_clip import challenge, protocol


def process_reference(folder, export=None):
    import cv2
    schedule = json.loads((folder/"clip.json").read_text(encoding="utf8"))
    frames = schedule["frames"]
    with detector() as tracker:
        data = np.array([measure(tracker,cv2.imread(str(folder/f"{i:04d}.png"))[:,:,::-1])
                         for i in range(len(frames))])
    np.save(folder/"measured.npy", data)
    if export and schedule.get("challenge"):
        raise ValueError("Cannot fit on challenge frames")
    if export:
        count = schedule["start"]
        reference = reference_targets(data[:count], [r["label"] for r in frames[:count]])
        export.write_text(json.dumps(reference,indent=2)+"\n", encoding="utf8")


def score(rows, reference, prediction):
    """Mean absolute error. Eyes/face in % width, closure in percentage points, pose in degrees."""
    if reference.shape != prediction.shape or len(rows) != len(reference):
        raise ValueError("Inconsistent clip lengths")
    # Compare change, not morphology. Rest is the matching clip's opening 10 frames.
    rest, other = reference[:10].mean(0), prediction[:10].mean(0)
    residual = (prediction-other)-(reference-rest)
    error = features(residual)
    eyes = residual[:,:124].reshape(-1,2,31,2)
    lids = features(reference)[:,4:6]/features(rest)[4:6]
    pred_lids = features(prediction)[:,4:6]/features(other)[4:6]
    closing = np.array([r["closure"]>0 for r in rows])
    face = np.array([any(r["weights"]) for r in rows]) & ~closing
    gaze = np.array([abs(r["x"])+abs(r["y"])>.01 for r in rows]) & ~closing
    pose = np.abs([[r["yaw"],r["pitch"],r["roll"]] for r in rows]) > .01
    def mae(values):
        if not values.size:
            raise ValueError("Missing active segment")
        return float(np.abs(values).mean())
    return {
        "brow": 100*mae(eyes[face,:,16:26,:]),
        "lid": 100*mae(error[face,4:6]),
        "corner": 100*mae(error[face,8]),
        "gap": 100*mae(error[face,9]),
        "blink": 100*mae((lids-pred_lids)[closing]),
        "iris_x": 100*mae(error[gaze,6]),
        "iris_y": 100*mae(error[gaze,7]),
        "yaw": mae(error[pose[:,0],10]),
        "pitch": mae(error[pose[:,1],11]),
        "roll": mae(error[pose[:,2],12]),
    }


def same_inputs(first, second):
    # Cross-platform sin() differs at the last binary digit. Check more
    # precision than the float32 control values consumed by both renderers.
    def canonical(data):
        return json.loads(json.dumps(data), parse_float=lambda v: round(float(v), 11))
    return canonical(first) == canonical(second)


def compare(reference, trials, split):
    schedule = json.loads((reference/"clip.json").read_text(encoding="utf8"))
    if not same_inputs(schedule, challenge() if schedule.get("challenge") else protocol()):
        raise ValueError("Unexpected motion protocol")
    window = slice(schedule["start"],schedule["holdout"]) if split=="pilot" else slice(schedule["holdout"],None)
    if schedule.get("challenge"):
        window = slice(None)
    frames = schedule["frames"][window]
    truth = np.load(reference/"measured.npy")[window]
    results = {}
    for folder in trials:
        if not same_inputs(json.loads((folder/"clip.json").read_text(encoding="utf8")), schedule):
            raise ValueError("Compared inputs differ")
        actual = {}
        for path in sorted(folder.glob("*/measured.npy")):
            actual[path.parent.name] = score(frames, truth, np.load(path)[window])
        if not actual:
            raise ValueError(f"No measured captures in {folder}")
        if results and next(iter(results.values())).keys() != actual.keys():
            raise ValueError("Different identity sets")
        results[folder.name] = actual
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reference", type=Path)
    parser.add_argument("trials", nargs="*", type=Path)
    parser.add_argument("--measure", action="store_true")
    parser.add_argument("--export", type=Path)
    parser.add_argument("--split", choices=["pilot","holdout"], default="pilot")
    args = parser.parse_args()
    if args.measure:
        process_reference(args.reference, args.export)
    results = compare(args.reference, args.trials, args.split)
    for name, subjects in results.items():
        print(f"{name:<18}",*(k.rjust(7) for k in next(iter(subjects.values()))))
        numbers = []
        for who, metrics in subjects.items():
            numbers.append(list(metrics.values()))
            print(f"{who:<18}",*(f"{v:7.3f}" for v in metrics.values()))
        print(f"{'mean':<18}",*(f"{v:7.3f}" for v in np.mean(numbers,axis=0)))
