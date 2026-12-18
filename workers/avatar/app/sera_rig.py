"""SERA face targets in Ditto's source-relative implicit coordinates (25 fps)."""
from __future__ import annotations

from typing import Annotated

import numpy as np
from pydantic import BaseModel, ConfigDict, Field

Unit = Annotated[float, Field(strict=True, ge=0, le=1, allow_inf_nan=False)]


class Muscles(BaseModel):
    """Complete facial layer. Unspecified actions return to rest."""
    model_config = ConfigDict(extra='forbid', frozen=True)
    brow_inner_up: Unit = 0
    brow_outer_up_left: Unit = 0
    brow_outer_up_right: Unit = 0
    brow_down: Unit = 0
    brow_compress: Unit = 0
    eye_wide: Unit = 0
    eye_squint: Unit = 0
    cheek_squint: Unit = 0
    mouth_smile: Unit = 0
    mouth_frown: Unit = 0
    mouth_dimple: Unit = 0


# Speech-compatible subset of EmpathicEmotion.DemonstrationPoses.
POSES = {
    'PensivePondering': Muscles(brow_compress=.38, eye_squint=.32, brow_inner_up=.18),
    'GentleReassurance': Muscles(mouth_smile=.36, cheek_squint=.32, brow_inner_up=.25),
    'Neutral': Muscles(mouth_smile=.5, cheek_squint=.28, eye_squint=.10, brow_inner_up=.02),
    'CompassionateConcern': Muscles(brow_inner_up=.90, brow_down=.70, brow_compress=.26,
                                    eye_squint=.50, mouth_frown=.50),
    'SharedJoy': Muscles(mouth_smile=.68, mouth_dimple=.20, cheek_squint=.34, eye_squint=.20, brow_inner_up=.02),
    'SharedSurprise': Muscles(brow_inner_up=.72, brow_outer_up_left=.68, brow_outer_up_right=.68, eye_wide=.50),
    'SharedSadness': Muscles(brow_inner_up=.90, brow_down=.60, mouth_frown=.80, eye_squint=.40),
    'SharedAnger': Muscles(brow_down=1, brow_compress=.42, eye_squint=.80),
    'SharedFear': Muscles(brow_inner_up=.72, brow_outer_up_left=.58, brow_outer_up_right=.58,
                          brow_down=.32, eye_wide=.48),
    'SharedDisgust': Muscles(brow_down=.70, brow_compress=.30, eye_squint=.60, mouth_frown=.30),
}


def face_delta(face: Muscles) -> np.ndarray:
    """Local finite-difference calibration on two portraits. Never drive the jaw."""
    d = np.zeros((21, 3), np.float32)
    left, right = face.brow_outer_up_left, face.brow_outer_up_right
    # Counter the opposite brow only for the asymmetric component. Keep
    # bilateral poses identical; projected brow motion also needs pupil trim.
    side = left-right
    left -= .35*max(0, -side)
    right -= .55*max(0, side)
    pull = .015*face.brow_compress + .006*face.brow_down
    d[1, 0] = min(.023, pull - .018*right)
    d[2, 0] = max(-.023, -pull + .018*left)
    d[1, 1] = .012*face.brow_inner_up + .004*right - .008*face.brow_down
    d[2, 1] = -.012*face.brow_inner_up - .004*left + .009*face.brow_down
    # The two lid axes are coupled. The second one also changes the smile.
    opening = face.eye_wide - .62*face.eye_squint
    d[13, 1] = .012*opening - .004*face.cheek_squint
    d[16, 1] = .004*opening
    d[[3, 7], 1] = -.008*face.cheek_squint
    d[3, 0], d[7, 0] = -.009*face.mouth_dimple, .009*face.mouth_dimple
    corner = face.mouth_smile - face.mouth_frown
    # 20.y opens the mouth even with protected center points. 5.y and 14.y
    # change curvature with much less impact on the neutral lip gap.
    d[5, 1] = -.004*max(0, corner)
    d[14, 1] = -.016*corner - .005*face.mouth_dimple
    return d


def direct_gaze(x: float, y: float) -> np.ndarray:
    """Manual pupil range. X is screen right. Y is up, with lid compensation at stitch."""
    d = np.zeros((21, 3), np.float32)
    d[[11, 15], 0] = x * (.007 if x < 0 else .006)
    d[[11, 15], 1] = -.006*y
    return d


def sera_face(stance: str, expression: str, intensity: float, age: float, energy: float, encode=face_delta) -> np.ndarray:
    """Companion display with separate brow, cheek and corner attack times."""
    def ease(start, end):
        t = min(1., max(0., (age-start)/(end-start)))
        return t*t*(3-2*t)

    # Corrections, neutral fallback and factual answers must not inherit a smile.
    if not intensity or expression == 'neutral' and stance != 'encourage':
        return face_delta(Muscles())
    if stance == 'demo':
        # Intentional requests hold the named display rather than releasing
        # a brief spontaneous reaction (notably surprise).
        name = {'happy':'SharedJoy', 'sad':'SharedSadness', 'surprise':'SharedSurprise',
                'angry':'SharedAnger', 'disgust':'SharedDisgust', 'fear':'SharedFear'}.get(expression)
        face = POSES[name] if name else Muscles(mouth_dimple=.68, brow_compress=.35)
        intensity *= ease(0, .32)
    elif stance == 'celebrate':
        up = ease(0, .32)
        face = Muscles(brow_outer_up_left=.48*up, brow_outer_up_right=.45*up,
                       eye_squint=.24*up, cheek_squint=.74*ease(.09, .49),
                       mouth_smile=.98*ease(.14, .57)*(1-.22*ease(.94, 2.04))*(1-.32*energy),
                       mouth_dimple=.12*ease(.14, .57))
    elif stance == 'comfort':
        relax = 1-(1-.75*energy)*(.29*ease(.65, 2.35)+.19*ease(2.1, 7.6))
        face = Muscles(brow_inner_up=.80*ease(.035, .57)*relax, brow_compress=.36*ease(0, .48),
                       eye_squint=.34*ease(.09, .69), cheek_squint=.28*ease(.09, .69),
                       mouth_frown=.36*ease(.14, .79)*relax)
    elif stance == 'surprise':
        face = POSES['SharedSurprise']
        intensity *= ease(0, .19)*(1-ease(.55, 1.35))
    elif stance == 'encourage':
        face = POSES['GentleReassurance']
        intensity *= ease(0, .32)
    else:
        key = {'happy':'Neutral', 'sad':'SharedSadness', 'angry':'SharedAnger', 'fear':'SharedFear',
               'surprise':'SharedSurprise', 'disgust':'SharedDisgust'}.get(expression)
        face = POSES[key] if key else Muscles(mouth_dimple=.40, brow_compress=.22)
        intensity *= ease(0, .32)*(1-.44*ease(.7, 1.6)*(1-.75*energy))
    return encode(face)*intensity


def blink_weight(frame: int, duration: int = 6) -> float:
    """Triangular closure including an exactly sampled peak at 25 fps."""
    return max(0., 1-abs(2*frame/duration-1))


def nod_pitch(age: float, degrees: float = 7, duration: float = .62) -> float:
    if age < 0 or age >= duration:
        return 0.
    return float(degrees*np.sin(np.pi*(.5-.5*np.cos(np.pi*age/duration))))


def blink_track(frames: int, speaking: bool = True, rng=None, *, quiet: bool = False) -> np.ndarray:
    """SERA BaseBlink. Sample intervals from reopening, with at most one doublet."""
    rng = rng or np.random.default_rng()
    track = np.zeros(frames, np.float32)
    cursor = 0
    double = False
    while cursor < frames:
        gap = (.08, .16) if double else (.9, 1.6) if speaking else (1.4, 2.4)
        if quiet:
            gap = (2.65, 4.35)
        cursor += round(rng.uniform(*gap)*25)
        duration = int(rng.choice([4, 6]))
        if cursor + duration >= frames - (32 if quiet else 0):
            break
        track[cursor:cursor+duration+1] = [blink_weight(f, duration) for f in range(duration+1)]
        cursor += duration
        double = not quiet and not double and rng.random() < .25
    return track
