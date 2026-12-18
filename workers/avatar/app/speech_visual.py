"""Optional offline matching when the actual Unity movie is also available.

This path deliberately consumes reference pixels from the full clip. Its results
must never be reported as validation of the control-only speech adapter.
"""
import argparse
import hashlib
import json
from pathlib import Path

import numpy as np

from .speech_fit import calibrate, project, response, ridge
from .speech_metrics import PEOPLE, signals, masks


def smooth(v):
    pad = np.pad(v,((2,2),(0,0)),mode="edge")
    return sum(w*pad[j:j+len(v)] for j,w in enumerate((.08,.22,.4,.22,.08)))


def refine(data, ref, base, probes, current, prior):
    rest, _, blink = masks(data,"fit")
    truth, seen = signals(ref,rest), signals(current,rest)
    _, _, _, jac = calibrate(data,ref,base,probes)
    pose = np.column_stack([truth[k]-seen[k] for k in ("pitch","yaw","roll")])
    # Approximate secondary apparent movement caused by rotating the head.
    # Correct in camera space, limiting changes and suppressing landmark jitter.
    move = np.clip(smooth(pose),[-6,-2,-2],[6,2,2])*.86
    move[rest] = 0
    error = response(truth)-response(seen)
    error -= move[:,0:1]*np.array([-.38]*4+[-.06]*2+[.42]*2+[-.17,.34,0])
    error[blink,:6] = 0
    # Do not enforce Unity's high resting aperture on a closed source mouth.
    # Restore only part of a mismatch in the time-varying oral contour.
    error[:,-1] += .14*6
    error[rest] = 0
    weight = np.array([1]*6+[1.7,1.7,1.3,1.,2.6])
    inverse = ridge((jac*weight).T,np.eye(len(weight)),1.).T
    coeff = (error*weight)@inverse
    limits = np.array([.64,.62,.55,.40,.56,1.14,1.2,.93,1.15])
    coeff = np.clip(coeff,-limits,limits)
    update = .54*coeff+.46*smooth(coeff)
    delta = np.clip(prior["delta"]+project(update),-.011,.011)
    # Camera pose is relative to the same idle frame as the semantic controls.
    offset = move*np.array([1.35,-1.18,-1.05])
    return dict(delta=delta,pose=prior["pose"],closure=prior["closure"],offset=offset)


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("clip","unity","baseline","probe","prior","current","output"):
        parser.add_argument(key,type=Path)
    args = parser.parse_args()
    data = json.loads(args.clip.read_text())
    args.output.mkdir(exist_ok=True,parents=True)
    for who in PEOPLE:
        samples = [np.load(p/who/"motion.npy") for p in (args.baseline,args.probe,args.current)]
        with np.load(args.prior/f"{who}.npz") as saved:
            digest = hashlib.sha256(args.clip.read_bytes()).hexdigest()
            if digest!=str(saved["clip"]):
                raise ValueError("Mismatched prior")
            track = refine(data,np.load(args.unity/"motion.npy"),*samples,saved)
        np.savez(args.output/f"{who}.npz",clip=digest,**track)
