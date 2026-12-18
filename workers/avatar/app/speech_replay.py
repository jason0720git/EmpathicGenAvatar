"""Replay a recorded SERA face stream through the live TRT10 PCM → JPEG pipeline."""
import argparse
import asyncio
import dataclasses
import hashlib
import json
from pathlib import Path
import random
import wave

import cv2
import numpy as np

from .live_controls import RigFrame
from .speech_fit import perturb, project, PROTOCOL
from .main import (CacheStore, DittoRealtimeRuntime, DITTO_TURN_LEAD_FRAMES as LEAD,
                   DITTO_TURN_TAIL_FRAMES as TAIL, LiveTurn, MotionPlan, RealtimePcmTimeline,
                   RealtimeTurnMetrics, RenderIn, WorkerConfig, rig_controls)


def control(row, names):
    # Expressive corners are outside the articulation channels in this SERA scene.
    w = dict(zip(names, row["weights"], strict=True))

    def pair(key):
        return (w[key+"_L"]+w[key+"_R"])/200

    angles = row["head"]
    eyes = row["left"], row["right"]
    frame = RigFrame(cog=True, closure=pair("Eye_Blink"),
        muscles=dict(brow_inner_up=pair("Brow_Raise_Inner"),
                     brow_outer_up_left=w["Brow_Raise_Outer_L"]/100,
                     brow_outer_up_right=w["Brow_Raise_Outer_R"]/100,
                     brow_down=pair("Brow_Drop"), brow_compress=pair("Brow_Compress"),
                     eye_wide=pair("Eye_Wide"), eye_squint=pair("Eye_Squint"),
                     cheek_squint=pair("Cheek_Raise"), mouth_smile=pair("Mouth_Smile"),
                     mouth_frown=pair("Mouth_Frown"), mouth_dimple=pair("Mouth_Dimple")),
        gaze=dict(x=-sum(e["y"] for e in eyes)/24, y=-sum(e["x"] for e in eyes)/16))
    # A recorded bone angle can exceed the UI's interactive range. Preserve it
    # in this local adapter without changing network validation.
    head = dict(yaw_deg=angles["y"], pitch_deg=angles["x"], roll_deg=angles["z"])
    if not all(abs(v)<=30 for v in head.values()):
        raise ValueError("Invalid recorded angle")
    return frame.model_copy(update={"head":frame.head.model_copy(update=head)})


class Replay:
    def __init__(self, data, profile, adjustments=None, *, without_policy=False):
        self.frames = [rig_controls(RigFrame(cog=True) if without_policy else control(row, data["names"]), profile)
                       for row in data["frames"]]
        self.used = set()
        if adjustments is not None:
            delta_track = adjustments["delta"]
            pose = adjustments["pose"]
            closure = adjustments["closure"]
            n = len(self.frames)
            if (delta_track.shape!=(n,21,3) or pose.shape!=(n,3) or closure.shape!=(n,)
                    or np.any(delta_track[:, [6,12,14,17,19,20]])
                    or not all(np.isfinite(v).all() for v in (delta_track,pose,closure))):
                raise ValueError("Invalid residual track")
            for kw, delta, angles, change in zip(self.frames, delta_track, pose, closure):
                kw["delta_exp"] = kw["delta_exp"] + delta.astype(np.float32).reshape(1,63)
                for axis,value in zip(("pitch","yaw","roll"),angles):
                    kw["delta_"+axis] = kw["delta_"+axis]*float(value)
                kw["closure"] = float(np.clip(kw["closure"]*change,0,1))

    def wait_for_frame(self, ms):
        pass  # All targets were loaded before the first PCM packet.

    def apply(self, kwargs, ms, boundary_weight):
        i = ms//40-LEAD
        if 0 <= i < len(self.frames):
            self.used.add(i)
        return dict(self.frames[min(max(i,0),len(self.frames)-1)], pose_lock=1.)


async def run(args):
    path = args.source.resolve()
    data = json.loads((path/"clip.json").read_text())
    if data.get("protocol") != PROTOCOL:
        raise ValueError("Prepare a nonverbal clip first")
    count = len(data["frames"])
    if [r["time_ms"] for r in data["frames"]] != list(range(0,count*40,40)):
        raise ValueError("Non-contiguous controls")
    audio = path/"speech.wav"
    with wave.open(str(audio)) as wav:
        pcm = wav.readframes(wav.getnframes())
    if len(pcm) != count*1280 or hashlib.sha256(pcm).hexdigest()!=data["pcm_sha256"]:
        raise ValueError("Input playout does not match capture")
    if args.probe:
        count = min(240, sum(r["turn"]<=2 for r in data["frames"]))
        data["frames"] = data["frames"][:count]
        pcm = pcm[:count*1280]
        audio = path/"probe.wav"
        with wave.open(str(audio),"wb") as stream:
            stream.setparams((1,2,16000,0,"NONE",""))
            stream.writeframes(pcm)
    config = WorkerConfig.from_env()
    cache = CacheStore(config.data_root / "avatar-cache")
    renderer = DittoRealtimeRuntime(dataclasses.replace(config, data_root=path, profile_first_turn=False))
    for who in args.avatars:
        if who == "seoyeon":
            # The live demo ID now resolves to Sera. Preserve the study identity.
            source = config.data_root / "uploads" / "default-korean-idol-woman-avatar.png"
            if hashlib.sha256(source.read_bytes()).hexdigest() != "57038c9e72212cb93b912f02a32c55e51fa5b6aefd7d2fcfe9751fd34298581e":
                raise ValueError("Archived Seoyeon portrait does not match the study")
        else:
            source = path/"nala.png" if who=="nala" else Path(cache.get("demo-"+who)["source_path"])
        renderer._register_avatar(who,source)
        profile = renderer.calibration(who)
        residual = None
        if args.residual:
            with np.load(args.residual/f"{who}.npz") as saved:
                if str(saved["protocol"]) != PROTOCOL or str(saved["clip"])!=hashlib.sha256((path/"clip.json").read_bytes()).hexdigest():
                    raise ValueError("Profile is for a different sequence")
                residual = dict(saved)
        if args.probe:
            residual = dict(delta=project(perturb(count)),pose=np.ones((count,3)),closure=np.ones(count))
        replay = Replay(data, profile, residual, without_policy=args.without_policy)
        turn = LiveTurn(asyncio.Queue(1),audio,asyncio.current_task(),packets=asyncio.Queue(),
                        playback_started=asyncio.Event(),websocket_connected=asyncio.Event(),controls=replay)
        turn.websocket_connected.set()
        body = RenderIn(avatar_id=who,turn_id="compare-"+who,audio_path=str(audio),
                        motion_plan=MotionPlan(cog=True,intensity=0))
        random.seed(7301)
        np.random.seed(7301)
        renderer._load_sdk().audio2motion.lmdm.sampling_timesteps = None
        await renderer._run_realtime(body,turn,RealtimePcmTimeline(LEAD,TAIL),RealtimeTurnMetrics(),path)
        output = args.output/who
        output.mkdir(exist_ok=True, parents=True)
        received = bytearray()
        seen = []
        matrix = renderer.avatar_sources[who]["M_c2o_lst"][0][:2]
        while not turn.packets.empty():
            kind,ms,payload = turn.packets.get_nowait()
            if kind=="audio":
                if (ms-40*LEAD)*32!=len(received):
                    raise ValueError("Broken audio PTS")
                received.extend(payload)
            i = ms//40-LEAD
            if kind=="video" and 0<=i<count:
                frame = cv2.imdecode(np.frombuffer(payload,np.uint8),cv2.IMREAD_COLOR)
                if who!="nala":
                    frame = cv2.warpAffine(frame,matrix,(512,512),flags=cv2.INTER_LINEAR|cv2.WARP_INVERSE_MAP,
                                           borderMode=cv2.BORDER_REPLICATE)
                if not cv2.imwrite(str(output/f"{i:04d}.jpg"),frame,[cv2.IMWRITE_JPEG_QUALITY,97]):
                    raise IOError("Failed to save frame")
                seen.append(i)
        if received!=pcm or seen!=list(range(count)) or replay.used!=set(seen):
            raise ValueError(f" incomplete {who} {len(received)} bytes {len(seen)} frames {len(replay.used)} controls")
        variant = "off" if args.without_policy else "probe" if args.probe else "fit" if args.residual else "on"
        receipt = dict(variant=variant, protocol=PROTOCOL, frames=count, pcm_sha256=hashlib.sha256(received).hexdigest(),
                       clip_sha256=hashlib.sha256((path/"clip.json").read_bytes()).hexdigest(),
                       profile=profile.summary(), protection=renderer._load_sdk().motion_stitch.protection_stats)
        (output/"receipt.json").write_text(json.dumps(receipt))
        print("VERIFIED", who, len(seen), len(received), flush=True)


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source",type=Path)
    parser.add_argument("output",type=Path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--residual",type=Path)
    mode.add_argument("--probe",action="store_true")
    mode.add_argument("--without-policy",action="store_true")
    parser.add_argument("--avatars",nargs="+",choices=["nala","seoyeon","doyun","hana"],
                        default=["nala","seoyeon","doyun","hana"])
    asyncio.run(run(parser.parse_args()))
