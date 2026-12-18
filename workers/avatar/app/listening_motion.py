"""Source-relative listening strokes and Seoyeon's registered portrait matte."""
from dataclasses import asdict, dataclass

import cv2
import numpy as np

from .sera_rig import nod_pitch


@dataclass(frozen=True)
class NodStroke:
    start_ms: int
    peak_pitch_delta_deg: float
    down_ms: int
    up_ms: int
    preview: bool = False

    def pitch(self, seconds: float) -> float:
        elapsed = seconds - self.start_ms / 1000
        duration = (self.down_ms + self.up_ms) / 1000
        if self.preview:
            if not 0 < elapsed < duration:
                return 0.
            return float(self.peak_pitch_delta_deg * np.sin(np.pi * elapsed / duration) ** 2)
        return nod_pitch(elapsed, self.peak_pitch_delta_deg, duration)


# The camera matte is portrait-specific. Preserve the timing and amplitudes
# of SERA's short pause and continual speech gestures on every portrait.
LISTENING_NODS = {
    2: (NodStroke(2400, 1.6, 360, 360, True), NodStroke(10200, 1.2, 360, 360, True)),
    3: (NodStroke(400, 2.5, 125, 125),),
    5: (NodStroke(400, 5., 200, 200), NodStroke(860, 4.1, 200, 200)),
}


def idle_variant_policy(variant: int, frames: int, fps: int) -> dict:
    strokes = LISTENING_NODS.get(variant, ())
    return {"variant": variant, "frames": frames, "fps": fps, "cycles": len(strokes),
            "nods": [asdict(stroke) for stroke in strokes]}


def registered_head_mask(native_mask: np.ndarray, image: np.ndarray,
                         crop_to_source: np.ndarray, landmark478) -> np.ndarray:
    """Keep the native face/hair blend and fade to the photo across the upper neck.

    Ditto's original and generated crops share this registration. Only the paste
    alpha changes; the source, face geometry and decoded pixels are never moved.
    The face mesh is evaluated once per source using Ditto's existing detector.
    """
    height, width = native_mask.shape[:2]
    crop = cv2.warpAffine(image, crop_to_source[:2], (width, height),
                          flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP)
    mesh = np.asarray(landmark478(crop)).reshape(478, 3)
    brow_y, chin_y = mesh[10, 1], mesh[152, 1]
    cheek_left, cheek_right = sorted((mesh[234, 0], mesh[454, 0]))
    face_height = chin_y - brow_y
    face_width = cheek_right - cheek_left
    if not (.12 < face_height < .95 and .12 < face_width < .95):
        raise ValueError("Unexpected face mesh geometry for Seoyeon's head mask")
    y, x = np.ogrid[:height, :width]
    center_x = (cheek_left + cheek_right) / 2
    # Below the central jaw there is a little free neck. At the sides the
    # upper shoulders/collar meet the hair sooner, so taper earlier there.
    side = np.clip(np.abs(x / width - center_x) / (.5 * face_width), 0, 1)
    side = side * side * (3 - 2 * side)
    fade_from = chin_y + (.08 - .18 * side) * face_height
    weight = np.clip((fade_from + .24 * face_height - y / height) / (.24 * face_height), 0, 1)
    weight = weight * weight * (3 - 2 * weight)
    if native_mask.ndim == 3:
        weight = weight[..., None]
    return np.ascontiguousarray(native_mask * weight, dtype=np.float32)
