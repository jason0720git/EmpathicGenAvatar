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
from app.sera_rig import blink_track, direct_gaze, face_delta, Muscles
import time


class Layer:
    def __init__(self, track):
        self.track = track
        self.seen = set()

    def wait_for_frame(self, ms):
        pass

    def apply(self, kwargs, ms, boundary_weight):
        i = ms // 40 - LEAD
        if getattr(self, "ramp", False):
            # Keep decaying through the tail without a step at the last voiced frame.
            active = 0 <= i < len(self.track) and self.track[i][-1] > 0.25
            self.envelope += (0.18 if active else 0.12) * (
                float(active) - self.envelope
            )
            kwargs = dict(kwargs)
            kwargs["pose_lock"] = max(
                kwargs.get("pose_lock", 0), 0.35 * self.envelope * boundary_weight
            )
        if not 0 <= i < len(self.track):
            return kwargs
        self.seen.add(i)
        (
            pitch,
            yaw,
            roll,
            x,
            y,
            inner,
            outer,
            down,
            wide,
            squint,
            cheek,
            smile,
            frown,
            _,
        ) = self.track[i]
        extra = face_delta(
            Muscles(
                brow_inner_up=inner,
                brow_outer_up_left=outer,
                brow_outer_up_right=outer,
                brow_down=down,
                eye_wide=wide,
                eye_squint=squint,
                cheek_squint=cheek,
                mouth_smile=smile,
                mouth_frown=frown,
            )
        )
        kw = dict(kwargs)
        for axis, v in zip(("pitch", "yaw", "roll"), (pitch, yaw, roll)):
            k = "delta_" + axis
            kw[k] = kw.get(k, 0) + v * boundary_weight
        kw["delta_exp"] = (
            kw.get("delta_exp", 0)
            + (extra + direct_gaze(x, y)).reshape(1, 63) * boundary_weight
        )
        if getattr(self, "separate", False):
            kw["independent_gaze"] = True
            if not self.ramp:
                kw["pose_lock"] = max(kw.get("pose_lock", 0), 0.35 * boundary_weight)
        return kw


async def main():
    streaming = "pipe" in sys.argv
    jobs = [json.loads(sys.stdin.readline())] if streaming else json.load(sys.stdin)
    cycle = "face05" if len(sys.argv) > 1 and sys.argv[1] == "face05" else "face04"
    config = WorkerConfig.from_env()
    path = Path("/tmp") / cycle
    path.mkdir(exist_ok=True)
    renderer = DittoRealtimeRuntime(
        dataclasses.replace(config, data_root=path, profile_first_turn=False)
    )
    original = runtime.BlinkAwareMotionStitch.__call__

    def gated(stitch, x_s, x_d, **kw):
        idx = stitch.inner.idx - stitch.live_preroll - LEAD
        if streaming and 0 <= idx < len(replay.track):
            while idx >= replay.received:
                block = json.loads(sys.stdin.readline())
                assert 0 < len(block) <= 4
                replay.track[replay.received : replay.received + len(block)] = block
                replay.received += len(block)
        if job["mode"] in ("fit", "safe") and "exp" in x_d:
            gain = replay.track[idx][-1] if 0 <= idx < len(replay.track) else 0.0
            ref = getattr(stitch.inner, "d0", None) if stitch.inner.relative_d else x_s
            if ref is not None and "exp" in ref and gain < 1:
                x_d = x_d.copy()
                v = x_d["exp"].copy().reshape(-1, 21, 3)
                rest = ref["exp"].reshape(-1, 21, 3)
                pts = list(runtime.SPEECH_CENTER_POINTS)
                v[:, pts] = rest[:, pts] + (v[:, pts] - rest[:, pts]) * gain
                x_d["exp"] = v.reshape(x_d["exp"].shape)
        return original(stitch, x_s, x_d, **kw)

    runtime.BlinkAwareMotionStitch.__call__ = gated
    for job in jobs:
        key = job["key"]
        who = cycle + "-" + job["source"]
        source = path / (job["source"] + ".png")
        assert hashlib.sha256(source.read_bytes()).hexdigest() == job["portrait"]
        renderer._register_avatar(who, source)
        profile = renderer.calibration(who)
        audio = path / (key + ".wav")
        assert hashlib.sha256(audio.read_bytes()).hexdigest() == job["sha"]
        folder = path / job["id"]
        folder.mkdir(exist_ok=True)
        (folder / "voice.wav").write_bytes(audio.read_bytes())
        audio = folder / "voice.wav"
        replay = Layer(job["track"])
        replay.ramp = job.get("ramp", False)
        replay.envelope = 0.0
        replay.separate = job.get("separate", False)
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
            turn_id=cycle + "-" + key,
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
        if streaming:
            replay.received = 0
            print("ready-to-stream", flush=True)
        start = time.perf_counter()
        await renderer._run_realtime(
            body, turn, RealtimePcmTimeline(LEAD, TAIL), RealtimeTurnMetrics(), folder
        )
        if streaming:
            assert replay.received == len(replay.track)
        job["elapsed"] = time.perf_counter() - start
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
        assert pts == list(
            range(0, 40 * (len(replay.track) + LEAD + TAIL), 40)
        ) and len(replay.seen) == len(replay.track)
        (folder / "ok.json").write_text(json.dumps(job))
        print("complete", job["id"], flush=True)


asyncio.run(main())
