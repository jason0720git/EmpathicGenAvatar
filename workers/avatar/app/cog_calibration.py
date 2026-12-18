"""CogPortrait-inspired control compiler for Ditto, fitted in the subject's own eye frame.

We use measured SERA residual targets instead of FLAME and a local, regularized
inverse of Ditto instead of a trained video diffusion renderer. This is calibrated
once per registered source. Nothing in this module runs a detector per live frame.
"""
from dataclasses import dataclass
import json
from pathlib import Path

import numpy as np

from .cog_landmarks import POSE, detector, features, measure
from .sera_rig import Muscles, direct_gaze, face_delta

VERSION = "cog4"
ACTIONS = tuple(Muscles.model_fields)
# The first eight SERA actions + two blink sides, four nonnegative gaze
# directions, and signed head angles. Mouth actions live outside this vector.
UPPER = ACTIONS[:8]
DIRECTIONS = ("x-1", "x1", "y-1", "y1")
REFERENCE = Path(__file__).with_name("sera_targets.json")


def channels(face: Muscles, closure, x, y, head):
    return np.array([*(getattr(face,k) for k in UPPER), closure, closure,
                     max(-x,0), max(x,0), max(-y,0), max(y,0), *head], np.float32)


def reference_targets(samples, names):
    """Export action derivatives only. Exclude neutral geometry and every test frame."""
    response = {name: sample-samples[0] for name, sample in zip(names, samples)}
    flat = features(samples)
    lid = flat[:,4:6].mean(axis=1)
    return dict(actions={k: response[k][:126].round(5).tolist() for k in UPPER},
                gaze={k: features(response[k])[6:8].round(5).tolist() for k in DIRECTIONS},
                pose={k: [round(float(response[k+str(sign)][126+j]),4) for sign in (-1,1)]
                      for j,k in enumerate(POSE)},
                blink=(1-lid[-6:]/lid[0]).round(5).tolist())


def weighted(observation):
    """One unit of error is a change in the width of one eye or mouth."""
    eyes = observation[:124].reshape(2,31,2)
    # Canthi and peripheral brow vertices inform the fit, central eyelid
    # aperture gets additional weight to preserve squints while lifting brows.
    return np.r_[eyes[:,:16].ravel()/np.sqrt(32), eyes[:,16:26].ravel()/np.sqrt(20),
                 eyes[:,26:].ravel()/np.sqrt(10),
                 (eyes[:,12,1]-eyes[:,4,1])*.68, observation[124]*1.1, observation[125]*1.3]


@dataclass(frozen=True)
class Calibration:
    basis: np.ndarray
    gaze_gain: np.ndarray
    pose_gain: np.ndarray
    blink_curve: np.ndarray
    tilt: tuple[float,float] = (0., 0.)

    def summary(self):
        return {"version":VERSION, "gaze":self.gaze_gain.round(3).tolist(),
                "tilt": [round(t,3) for t in self.tilt], "head":self.pose_gain.round(3).tolist(), "blink":self.blink_curve.round(3).tolist()}

    def _face(self, upper, muscles):
        mouth = np.array([muscles.mouth_smile, muscles.mouth_frown, muscles.mouth_dimple], np.float32)
        d = (upper @ self.basis[:8] + mouth @ self.basis[8:]).reshape(21,3)
        return np.clip(d, -.026, .026)

    def _gaze(self, directions):
        left, right, down, up = directions * self.gaze_gain
        compensation = self.tilt @ directions[:2]
        return direct_gaze(right-left, np.clip(up-down+compensation, -1.18, 1.18))

    def face(self, muscles):
        # Audio and live controls advance the actions and gaze on separate clocks.
        upper = np.array([getattr(muscles,k) for k in UPPER], np.float32)
        return self._face(upper, muscles)

    def gaze(self, x, y):
        return self._gaze(np.array([max(-x,0),max(x,0),max(-y,0),max(y,0)], np.float32))

    def compile_frame(self, frame):
        state = channels(frame.muscles, frame.closure, frame.gaze.x, frame.gaze.y,
                         [getattr(frame.head, k+"_deg") for k in POSE])
        delta = self._face(state[:8], frame.muscles) + self._gaze(state[10:14])
        # Ditto's native blink vector is binocular.
        result = dict(delta_exp=delta.reshape(1,63), closure=float(state[8:10].mean()),
                      **{"delta_"+k:float(v) for k,v in zip(POSE, state[14:])})
        self.adjust(result)
        return result

    def adjust(self, kwargs):
        # Applied after gesture layering so automatic and one-shot nods / blinks agree.
        for j, axis in enumerate(POSE):
            key = "delta_"+axis
            if key in kwargs:
                angle = kwargs[key]
                kwargs[key] = float(angle*self.pose_gain[j,int(angle>=0)])
        closure = kwargs.get("closure")
        if closure is not None:
            w = np.interp(closure, np.linspace(0,1,7), self.blink_curve)
            # Unity adds a blink on top of the active squint. Ditto fades
            # that squint out, so restore some of the missing closure.
            if closure > 0 and "delta_exp" in kwargs:
                d = kwargs["delta_exp"].reshape(21,3)
                squint = np.clip(-d[13,1]/.009, 0, 1)
                w += min(.17, .04+.13*squint)*squint*min(1,closure*1.5)
            kwargs["closure"] = min(1.,float(w))
        # An open eye follows the lid driver vertically even at zero gaze.
        # Correct this only where the original gaze command has headroom.
        if "delta_exp" in kwargs and kwargs.get("rig_face", True):
            d = kwargs["delta_exp"].reshape(21,3).copy()
            trim = np.clip(-d[13,1]*.17,-.0017,.0012)
            d[[11,15],1] += trim * max(0.,1-abs(d[11,1])/.006)
            kwargs["delta_exp"] = d.reshape(1,63)


def fit(samples, reference):
    """Damped inverse of a per-avatar finite difference response, anchored at v1."""
    rest = samples["rest"]
    if not all(np.isfinite(v).all() for v in samples.values()):
        raise ValueError("Non-finite landmark observation")
    response = {k: v-rest for k,v in samples.items()}
    observed = np.array([weighted(response[k]) for k in UPPER])
    expected = np.array([weighted(np.asarray(reference["actions"][k])) for k in UPPER])
    basis = np.array([face_delta(Muscles(**{k:1})).ravel() for k in ACTIONS])
    # Preserve the original mouth basis for articulation. Fit only the upper face.
    a = observed
    update = np.linalg.solve(a@a.T + .036**2*np.eye(len(a)), a@(expected-a).T).T
    basis[:8] += np.clip(update,-.75,.95) @ basis[:8]
    # Saturation is strongest where the two brow and lid drivers overlap.
    # Limit leakage to adjacent regions on simultaneous action requests.
    basis[:5,[40,49]] *= .38
    basis[5:8,[3,4,6,7]] *= .35
    basis[0] *= 1.15
    basis[3] *= .93
    gains = []
    for j,k in enumerate(DIRECTIONS):
        index = j//2
        seen = features(response[k])[6+index]
        goal = reference["gaze"][k][index]
        gains.append(np.clip(.18+.82*goal/seen,.55,1.48) if goal*seen>0 and abs(seen)>.009 else 1.)
    pose = np.ones((3,2))
    for j,k in enumerate(POSE):
        for b,sign in enumerate((-1,1)):
            goal = reference["pose"][k][b]
            seen = response[k+str(sign)][126+j]
            if seen*goal>0 and abs(seen)>2:
                pose[j,b] = np.clip(goal/seen,.8,1.55)
    # Restrict amplification of roll, where the measured gain is near
    # one and the monocular pose estimator is sensitive to expression.
    pose[2] = 1 + .45*(pose[2]-1)
    aperture = features(rest)[4:6].mean()
    if aperture < .12:
        raise ValueError("Eyes are not sufficiently open for automatic calibration")
    closed = [1-features(samples[f"blink{i}"])[4:6].mean()/aperture for i in range(1,7)]
    xp = np.maximum.accumulate([0,*closed])
    if xp[-1] < .4:
        raise ValueError("Unreliable measured blink")
    curve = np.interp([0,*reference["blink"]], xp, np.linspace(0,1,7))
    curve[0] = 0
    return Calibration(basis, np.array(gains), pose, curve)


def refine_gaze(profile, samples, second, reference):
    # Horizontal motion can pull a pupil vertically. Probe again at the
    # corrected amplitude before estimating the small off-axis term.
    gain = profile.gaze_gain.copy()
    tilt = []
    for index, key in enumerate(DIRECTIONS):
        axis = index//2
        seen = features(second[key]-samples["rest"])[6:8]
        goal = reference["gaze"][key]
        if abs(seen[axis]) > .01 and seen[axis]*goal[axis] > 0:
            gain[index] *= np.clip(1+.6*(goal[axis]/seen[axis]-1), .88,1.12)
        if not axis:
            slope = max(.02, abs(features(samples["y1"]-samples["y-1"])[7])/2)
            tilt.append(float(np.clip(.72*(seen[1]-goal[1])/slope,-.35,.52)))
    return Calibration(profile.basis, np.clip(gain,.45,1.58), profile.pose_gain,
                       profile.blink_curve, tuple(tilt))


def calibrate(render):
    from .paired_clip import probes
    reference = json.loads(REFERENCE.read_text(encoding="utf8"))
    with detector() as tracker:
        samples = {row["label"]: measure(tracker, render(row, None)) for row in probes()}
        profile = fit(samples, reference)
        second = {row["label"]: measure(tracker, render(row, profile))
                  for row in probes() if row["label"] in DIRECTIONS}
    return refine_gaze(profile, samples, second, reference)
