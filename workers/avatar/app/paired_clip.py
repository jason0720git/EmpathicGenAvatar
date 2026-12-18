"""Common 25 fps test controls, independent of both renderers."""
import argparse
import json
from pathlib import Path

import numpy as np

from .sera_rig import Muscles, POSES, blink_weight, nod_pitch


def target(row):
    from .live_controls import RigFrame
    return RigFrame(muscles=dict(zip(row["keys"], row["weights"])),
                    head={axis+"_deg": row[axis] for axis in ("yaw","pitch","roll")},
                    gaze={"x":row["x"],"y":row["y"]}, closure=row["closure"])


def frame(label, muscles=None, yaw=0, pitch=0, roll=0, x=0, y=0, closure=0):
    m = muscles or {}
    return dict(label=label, keys=list(m), weights=list(m.values()), yaw=yaw, pitch=pitch,
                roll=roll, x=x, y=y, closure=closure)


def probes():
    yield frame("rest")
    for action in Muscles.model_fields:
        yield frame(action, {action: 1.})
    for name, v in zip(("x","y","yaw","pitch","roll"), (1,1,10,8,5)):
        for sign in (-1,1):
            yield frame(name+str(sign), **{name:sign*v})
    for k in range(1,7):
        yield frame("blink"+str(k), closure=k/6)


def clip(holdout=False):
    yield from (frame("rest") for _ in range(10))
    if holdout:
        # Novel strengths, asymmetric brows, compound pose, moving gaze and double blink.
        cases = [
            ("wonder", dict(brow_inner_up=.42, brow_outer_up_left=.7, eye_wide=.36), -6,-4,2,.8,.4),
            ("thinking", dict(brow_compress=.41, brow_outer_up_right=.6, eye_squint=.28), 8,5,-3,-.78,-.48),
            ("sympathy", dict(brow_inner_up=.76, brow_down=.3, mouth_frown=.49, cheek_squint=.2), -4,3,4,.12,-.45),
            ("relief", dict(eye_squint=.26, cheek_squint=.55, mouth_smile=.81), 4,-2,-3,-.48,.32)]
        for name, m, yaw, pitch, roll, x, y in cases:
            for i in range(42):
                t = float(np.sin(np.pi*.5*min(1,i/10,(41-i)/10))**2)
                g = float(np.sin(np.pi*min(1,max(0,i-6)/32)))
                c = max(blink_weight(i-12), blink_weight(i-21)) if name in ("thinking","relief") else 0.
                yield frame(name, {k:v*t for k,v in m.items()}, yaw*t,pitch*t,roll*t,x*g,y*g,c)
        return
    for name in ("SharedJoy","SharedSadness","SharedAnger","SharedSurprise","CompassionateConcern"):
        m = POSES[name].model_dump(exclude_defaults=True)
        for i in range(32):
            t = float(np.sin(np.pi*.5*min(1,i/9,(31-i)/9))**2)
            yield frame(name, {k:v*t for k,v in m.items()})
    for i in range(32):
        yield frame("blink", closure=max(blink_weight(i-6), blink_weight(i-16)))
    for i in range(50):
        g = float(np.sin(2*np.pi*i/49))
        yield frame("gaze", x=g, y=float(.78*np.sin(4*np.pi*i/49)))
    for i in range(44):
        g = float(np.sin(2*np.pi*i/43))
        yield frame("yaw", yaw=11*g, x=.83*g)
    for i in range(44):
        g = float(np.sin(2*np.pi*i/43))
        yield frame("pitch_roll", pitch=9*g, roll=-5*g)
    for i in range(25):
        yield frame("nod", pitch=nod_pitch(.04*i-.12))


def challenge():
    """Independent trajectory, frozen before the fourth fit. Alternating look and turn."""
    frames = [frame("rest") for _ in range(10)]
    for i, label in enumerate(("GentleReassurance","SharedFear","PensivePondering","SharedDisgust","Neutral")):
        m = POSES[label].model_dump(exclude_defaults=True)
        for k in range(50):
            t = float(np.sin(np.pi*k/49)**2)
            g = float(np.sin(2*np.pi*k/49))
            side = (-1)**i
            frames.append(frame(label, {key:v*t*.87 for key,v in m.items()},
                yaw=side*9*t, pitch=g*5.5, roll=side*3.5*g,
                x=side*g*.76, y=side*t*.58,
                closure=blink_weight(k-(12 if i%2 else 22), 4 if i%2 else 6)))
    return dict(fps=25, start=0, holdout=0, challenge=True, frames=frames)


def protocol():
    reference, validation, test = list(probes()), list(clip()), list(clip(True))
    return dict(fps=25, start=len(reference), holdout=len(reference)+len(validation),
                frames=reference+validation+test)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--challenge", action="store_true")
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    (args.output/"clip.json").write_text(json.dumps(challenge() if args.challenge else protocol()), encoding="utf8")
