"""Prepare a shared 25 Hz track for the three official research checkpoints."""
import asyncio, json, subprocess, sys, wave
from pathlib import Path
from urllib.request import urlopen
import imageio_ffmpeg
import numpy as np
from scipy.spatial.transform import Rotation

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "apps/api"))
from app.gaussian_a2f import A2FClient


async def main():
    subprocess.run([sys.executable, ROOT / "scripts/face02/policy.py", "guard"], check=True)
    out = ROOT / "tmp/track"
    out.mkdir(exist_ok=True)
    wav = out / "speech.wav"
    subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-loglevel", "error", "-y",
                    "-i", ROOT / "artifacts/face01/joy1/voice.wav",
                    "-ar", "24000", "-ac", "1", wav], check=True)
    with wave.open(str(wav)) as f:
        pcm = f.readframes(f.getnframes())
    async def chunks():
        for i in range(0, len(pcm), 12000):
            yield pcm[i:i+12000]
    with urlopen("http://127.0.0.1:8030/gaussian-api/health") as r:
        sdk = json.load(r)["a2f"]
    assert sdk["ready"] and "James" in sdk["provider"]
    frames = [m async for m in A2FClient(sdk["endpoint"]).stream(chunks())]
    assert len(frames) > 240
    fit = np.load(ROOT / "tmp/map.npz")
    source = ROOT / "tmp/uika/assets/motion/0001"
    meta = json.loads((source / "transforms.json").read_text())
    base = meta["frames"][0]
    pose = dict(np.load(source / base["flame_param_path"]))
    print({k:v.shape for k,v in pose.items()}, len(frames))
    track, codes, meta["frames"] = [], [], []
    for i in range(180):
        t = i / 25
        def pulse(center, width):
            return float(np.cos(min(1,abs(t-center)/width)*np.pi/2)**2)
        weights = {}
        if t >= 2.4:
            m = min(frames,key=lambda x:abs(x.time_seconds-(t-2.4)))
            weights = {k:v for k,v in m.weights.items() if k.startswith(("jaw","mouth"))}
        blink = max(pulse(b,.16) for b in (.72,2.12,4.4,6.92))
        smile = .45*pulse(1.55,.9)+.48*pulse(3.4,1)+.32*pulse(6.3,.65)
        for side in ("Left","Right"):
            weights["mouthSmile"+side] = smile
            weights["cheekSquint"+side] = .4*smile
        weights["browInnerUp"] = .38*pulse(.5,.5)+.42*pulse(5.2,.6)
        def mapped():
            return fit["mat"] @ np.array([weights.get(k,0) for k in fit["names"]])
        coeff = mapped()
        jaw = coeff[100:].clip(-.1,.55)
        jaw[0] = max(0,jaw[0])
        gaze = .19*(pulse(.5,.48)-pulse(1.35,.52)+pulse(5.25,.5))
        head = [0.15*(pulse(1.72,.4)+pulse(5.85,.4)),.18*(pulse(.92,.72)-pulse(3.74,.85)),0]
        eye = [0,gaze,0]
        def rot6(v):
            return Rotation.from_rotvec(v).as_matrix()[:2].flatten()
        codes.append(np.r_[coeff[:100],rot6(eye),rot6(eye),blink,blink,
                           rot6(head),rot6(jaw),rot6([0,0,0]),np.zeros(3)])
        for side in ("Left","Right"):
            weights["eyeBlink"+side] = blink*1.65
        params = dict(expr=mapped()[:100],jaw_pose=jaw,eyes_pose=eye*2,neck_pose=head)
        track.append({k:np.asarray(v).tolist() for k,v in params.items()})
        name = f"{i:04}.npz"
        for k,v in params.items():
            pose[k] = np.asarray(v,dtype="float32").reshape(pose[k].shape)
        np.savez(out/name,**pose)
        meta["frames"].append(dict(base, flame_param_path=name,timestep_index=i,timestep_id=f"{i:08}"))
    (out/"transforms.json").write_text(json.dumps(meta))
    (out/"lam.json").write_text(json.dumps(track))
    np.save(out/"flex.npy",np.array(codes,dtype="float32"))


if __name__ == "__main__":
    asyncio.run(main())
