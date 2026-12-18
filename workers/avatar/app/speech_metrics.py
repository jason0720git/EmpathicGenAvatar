"""Nonverbal policy replay. Compare only the upper face and head against Unity."""
import argparse
import hashlib
import json
from pathlib import Path
import wave

import numpy as np

from .cog_landmarks import detector, detect_mesh, geometry

PEOPLE = ("nala","seoyeon","doyun","hana")


def sample(mesh, matrix):
    # Retain the shared 129-value layout, masking both oral columns.
    values = geometry(mesh,matrix)
    values[124:126] = 0
    return values


def measure_clip(clip, folder, unity, probe=False, output=None):
    import cv2
    data = json.loads(clip.read_text(encoding="utf8"))
    rows = data["frames"]
    if data.get("protocol") != "genava-policy-v1":
        raise ValueError("Expected nonverbal replay")
    if not unity:
        receipt = json.loads((folder/"receipt.json").read_text())
        digest = data["pcm_sha256"]
        if probe:
            rows = rows[:receipt["frames"]]
            with wave.open(str(clip.parent/"speech.wav")) as stream:
                digest = hashlib.sha256(stream.readframes(len(rows)*640)).hexdigest()
        if (receipt["clip_sha256"] != hashlib.sha256(clip.read_bytes()).hexdigest()
            or receipt["pcm_sha256"] != digest or receipt["frames"] != len(rows)):
            raise ValueError("Control or PCM identity mismatch")
    samples = []
    with detector() as tracker:
        for i,row in enumerate(rows):
            path = folder/(f"{row['source_index']:05d}.jpg" if unity else f"{i:04d}.jpg")
            img = cv2.imread(str(path))
            if img is None:
                raise FileNotFoundError(path)
            try:
                samples.append(sample(*detect_mesh(tracker,img[:,:,::-1])))
            except ValueError as e:
                raise ValueError(f"Detection failure at {path}") from e
    if not np.isfinite(samples).all():
        raise ValueError("Non-finite observation")
    np.save((output or folder)/"motion.npy",samples)
    print("measured",folder,len(samples),flush=True)


def masks(data, split):
    rows = data["frames"]
    turns = np.array([r["turn"] for r in rows])
    blink = np.array([r["weights"][data["names"].index("Eye_Blink_L")] for r in rows])
    active = np.array([r["level"] >= .005 for r in rows])
    chosen = (turns>0) & ((turns<=2) if split=="fit" else (turns>2))
    rest = (turns==0)&(blink<1)
    if not rest.any() or not (active&chosen&(blink<=1)).any():
        raise ValueError("Missing neutral or voiced non-blink samples")
    return rest, active&chosen, blink>1


def signals(values, rest):
    eye = values[:,:124].reshape(-1,2,31,2)
    angles = values[:,126:129]
    delta = angles-angles[rest].mean(axis=0)
    el = eye[:,:,12,1]-eye[:,:,4,1]
    brow = -eye[:,:,16:26,1]
    # Return both brow segments per side so opposite errors
    # do not cancel each other. Coordinates are measured in the local eye frame.
    segments = np.stack([brow[:,:,:5].mean(-1),brow[:,:,5:].mean(-1)],axis=-1)
    return dict(brow=(brow-brow[rest].mean(0))*100,
                lift=(segments-segments[rest].mean(0)).reshape(-1,4)*100,
                lid=(el-el[rest].mean(0))*100,
                blink=(1-el/el[rest].mean(0))*100,
                yaw=delta[:,0], pitch=delta[:,1], roll=delta[:,2])


def metrics(data, reference, values, split):
    rest, voiced, blink = masks(data, split)
    actual, target = signals(values,rest), signals(reference,rest)
    scores = {}
    for key in target:
        select = voiced.copy()
        if key=="blink":
            select &= blink
        if key in ("lid","brow","lift"):
            select &= ~blink
        a, b = target[key][select], actual[key][select]
        if not a.size:
            raise ValueError("Missing active "+key)
        ac, bc = a-a.mean(0), b-b.mean(0)
        denom = np.linalg.norm(ac)*np.linalg.norm(bc)
        scores[key] = [float(np.abs(a-b).mean()), float(np.sum(ac*bc)/denom) if denom else 0.]
    return scores


def report(data, reference, directories, split):
    for folder in directories:
        scores = {who:metrics(data,reference,np.load(folder/who/"motion.npy"),split) for who in PEOPLE}
        print(folder.name,split,*(k.rjust(8) for k in scores["nala"]))
        for name,score in scores.items():
            print(name.ljust(14),*(f"{mae:8.3f}" for mae,corr in score.values()))
        averages = np.mean([list(s.values()) for s in scores.values()],axis=0)
        for title, numbers in zip(("MAE","correlation"),averages.T):
            print(title.ljust(14),*(f"{v:8.3f}" for v in numbers))
        (folder/(split+".json")).write_text(json.dumps(scores,indent=2))


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("clip",type=Path)
    parser.add_argument("unity",type=Path)
    parser.add_argument("trials",nargs="*",type=Path)
    parser.add_argument("--measure",action="store_true")
    parser.add_argument("--unity-output",type=Path)
    parser.add_argument("--probe",action="store_true")
    parser.add_argument("--split",choices=["fit","test"],default="fit")
    args = parser.parse_args()
    if args.measure:
        if not args.trials:
            measure_clip(args.clip,args.unity,True,output=args.unity_output)
        for folder in args.trials:
            for who in PEOPLE:
                measure_clip(args.clip,folder/who,False,args.probe)
    if args.trials and not args.probe:
        report(json.loads(args.clip.read_text()),np.load(args.unity/"motion.npy"),args.trials,args.split)
