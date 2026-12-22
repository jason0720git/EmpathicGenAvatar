"""Run only in the existing TRT10 worker, as an isolated offline process."""

import asyncio
import dataclasses
import hashlib
import json
import random
import sys
import wave
from pathlib import Path

import app.main as runtime
import numpy as np
from app.main import DITTO_TURN_LEAD_FRAMES as LEAD
from app.main import DITTO_TURN_TAIL_FRAMES as TAIL
from app.main import (
    DittoRealtimeRuntime,
    LiveTurn,
    MotionPlan,
    RealtimePcmTimeline,
    RealtimeTurnMetrics,
    RenderIn,
    WorkerConfig,
)
from app.sera_rig import blink_track, direct_gaze


class Layer:
    def __init__(self, track):
        self.track = track
        self.seen = set()

    def wait_for_frame(self, ms):
        pass

    def apply(self, kwargs, ms, boundary_weight):
        i = ms // 40 - LEAD
        if not 0 <= i < len(self.track):
            return kwargs
        self.seen.add(i)
        pitch, yaw, roll, x, y = self.track[i]
        kw = dict(kwargs)
        for axis, v in zip(("pitch", "yaw", "roll"), (pitch, yaw, roll)):
            k = "delta_" + axis
            kw[k] = kw.get(k, 0) + v * boundary_weight
        kw["delta_exp"] = (
            kw.get("delta_exp", 0) + direct_gaze(x, y).reshape(1, 63) * boundary_weight
        )
        return kw


async def main():
    jobs = json.load(sys.stdin)
    config = WorkerConfig.from_env()
    path = Path("/tmp/face03")
    path.mkdir(exist_ok=True)
    renderer = DittoRealtimeRuntime(
        dataclasses.replace(config, data_root=path, profile_first_turn=False)
    )
    who = "face03-sera"
    source = path / "sera.png"
    source.write_bytes(
        (config.data_root / "uploads/default-sera-counselor.png").read_bytes()
    )
    renderer._register_avatar(who, source)
    profile = renderer.calibration(who)
    for job in jobs:
        key = job["key"]
        audio = Path("/data/test-audio/face01") / key / "voice.wav"
        assert hashlib.sha256(audio.read_bytes()).hexdigest() == job["sha"]
        folder = path / job["id"]
        folder.mkdir(exist_ok=True)
        (folder / "voice.wav").write_bytes(audio.read_bytes())
        audio = folder / "voice.wav"
        replay = Layer(job["track"])
        turn = LiveTurn(
            asyncio.Queue(1),
            audio,
            asyncio.current_task(),
            packets=asyncio.Queue(),
            playback_started=asyncio.Event(),
            websocket_connected=asyncio.Event(),
            controls=replay,
            calibration=profile,
        )
        turn.websocket_connected.set()
        body = RenderIn(
            avatar_id=who,
            turn_id="face03-" + key,
            audio_path=str(audio),
            motion_plan=MotionPlan(**job["plan"]),
        )
        seed = int(job["sha"][:8], 16)
        runtime.blink_track = lambda frames, seed=seed: blink_track(
            frames, rng=np.random.default_rng(seed)
        )
        random.seed(7301)
        np.random.seed(7301)
        renderer._load_sdk().audio2motion.lmdm.sampling_timesteps = None
        await renderer._run_realtime(
            body, turn, RealtimePcmTimeline(LEAD, TAIL), RealtimeTurnMetrics(), folder
        )
        pts = []
        received = bytearray()
        while not turn.packets.empty():
            kind, ms, payload = turn.packets.get_nowait()
            if kind == "audio":
                received.extend(payload)
            if kind == "video":
                pts.append(ms)
                (folder / f"{ms // 40}.jpg").write_bytes(payload)
        print(job["id"], len(pts), len(received), len(replay.seen), flush=True)
        with wave.open(str(audio)) as w:
            assert received == w.readframes(w.getnframes())
        assert pts == list(range(0, 6680, 40)) and len(replay.seen) == 117
        (folder / "ok.json").write_text(json.dumps(job))
        print("complete", job["id"], flush=True)


asyncio.run(main())
