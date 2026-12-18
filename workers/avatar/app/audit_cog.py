"""Offline paired HDRP/Ditto render. Run in the TRT10 worker, each clip uses the same input schedule."""
import argparse
import json
from pathlib import Path
import time

import cv2
import numpy as np

from .cog_landmarks import detector, measure
from .main import CacheStore, DittoLiveRuntime, WorkerConfig, render_rig, rig_controls
from .paired_clip import protocol, challenge, target


def render(runtime, avatar, args, schedule, tracker):
    folder = args.output / avatar
    folder.mkdir(exist_ok=True, parents=True)
    if avatar == "nala":
        path = args.reference
    else:
        path = Path(CacheStore(runtime.config.data_root / "avatar-cache").get(avatar)["source_path"])
    runtime._register_avatar(avatar, path)
    source = runtime.avatar_sources[avatar]
    sdk = runtime._load_sdk()
    profile = None
    if args.cog:
        start = time.monotonic()
        profile = runtime.calibration(avatar)
        print("calibrated", avatar, round(time.monotonic()-start, 3), profile.summary(), flush=True)
    samples, cache = [], {}
    for i, row in enumerate(schedule["frames"]):
        if args.pilot and not args.challenge and i >= schedule["holdout"]:
            break
        command = target(row)
        key = command.model_dump_json()
        if key not in cache:
            controls = rig_controls(command, profile) if profile else rig_controls(command)
            rgb = render_rig(sdk, source, controls)
            ok, buf = cv2.imencode(".png", cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR),
                                   [cv2.IMWRITE_PNG_COMPRESSION, 1])
            if not ok:
                raise RuntimeError("PNG write failed")
            cache[key] = (buf.tobytes(), measure(tracker, rgb))
        frame, sample = cache[key]
        (folder / f"{i:04d}.png").write_bytes(frame)
        samples.append(sample)
    np.save(folder / "measured.npy", np.asarray(samples))
    print("captured", avatar, len(samples), len(cache), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--reference", type=Path, default=Path("/tmp/nala.png"))
    parser.add_argument("--avatars", nargs="+", default=["nala","demo-seoyeon","demo-doyun","demo-hana"])
    parser.add_argument("--cog", action="store_true")
    parser.add_argument("--pilot", action="store_true")
    parser.add_argument("--challenge", action="store_true")
    args = parser.parse_args()
    plan = challenge() if args.challenge else protocol()
    args.output.mkdir(exist_ok=True, parents=True)
    (args.output/"clip.json").write_text(json.dumps(plan), encoding="utf8")
    worker = DittoLiveRuntime(WorkerConfig.from_env())
    with detector() as tracker:
        for avatar in args.avatars:
            render(worker, avatar, args, plan, tracker)
