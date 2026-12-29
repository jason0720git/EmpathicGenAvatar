"""07 head/face motion bank. Degrees, normalized pupil offsets and muscle strengths."""

import sys
from pathlib import Path

import numpy as np

# pitch yaw roll gazeX gazeY smile innerBrow wide. Positive pitch nods down.
BANK = {
    "consider": (0.7, -2.6, -1.3, -0.38, 0.13, 0.04, 0.28, 0.07),
    "ack": (3.2, 0.4, 0.3, 0.02, -0.08, 0.13, 0.10, 0.03),
    "surprise": (-2.4, 1.1, 0.6, 0.09, 0.12, 0.42, 0.55, 0.36),
    "celebrate": (2.1, -0.8, 1.7, -0.06, 0, 0.65, 0.18, 0.08),
    "recall": (-0.7, 2.8, 0.6, 0.42, 0.19, 0, 0.19, 0.02),
    "concern": (1.2, -0.7, -3.1, -0.04, -0.08, 0, 0.51, 0),
    "reassure": (2.5, 0.6, -0.4, 0.05, 0, 0.22, 0.23, 0.01),
    "welcome": (-1.1, 1.4, 2.4, 0.11, 0.05, 0.52, 0.29, 0.15),
}
# Five Korean prompts. Frame indices are fixture cues, not inferred intent.
EVENTS = [
    (33, "consider", 39),
    (92, "ack", 29),
    (178, "welcome", 52),
    (303, "surprise", 51),
    (354, "celebrate", 44),
    (397, "ack", 27),
    (518, "recall", 57),
    (568, "ack", 31),
    (633, "consider", 37),
    (761, "concern", 79),
    (829, "reassure", 45),
    (905, "ack", 28),
    (1010, "welcome", 63),
    (1047, "ack", 26),
    (1139, "celebrate", 46),
]


def motion(n, mode):
    t = np.arange(n)
    out = np.zeros((n, 8))
    # Continuous low-amplitude drift keeps the per-event rest pose connected.
    out[:, 0] = 0.41 * np.sin(0.071 * t) + 0.22 * np.sin(0.119 * t)
    out[:, 1] = 0.66 * np.sin(0.049 * t) + 0.22 * np.sin(0.084 * t)
    out[:, 2] = 0.48 * np.sin(0.033 * t)
    for center, name, width in EVENTS:
        for axis, amplitude in enumerate(BANK[name]):
            if mode == "head" and axis >= 3:
                continue
            peak = center - (4 if axis in (3, 4) else 0)
            u = t - peak
            r = np.clip(1 - abs(u) / np.where(u < 0, 0.41 * width, 0.59 * width), 0, 1)
            out[:, axis] += amplitude * r**3 * (10 - 15 * r + 6 * r * r)
    return out


def render(mode):
    import pilot
    from live import Live, Muscles, direct_gaze, face_delta

    if mode == "hybrid":
        setup = Live.setup

        def use_clip(self, source, output, **kw):
            self.source_index = lambda i: i
            kw["smo_k_s"] = 1
            setup(self, str(Path(__file__).with_name("clip.mp4")), output, **kw)
            assert len(self.source_info["x_s_info_lst"]) == 1170

        Live.setup = use_clip
    original = Live.setup_Nd

    def set_track(self, *args, **kwargs):
        track = kwargs.get("ctrl_info")
        if track and mode != "base":
            x = motion(len(track), mode)
            assert len(track) == 1170
            for i, (pitch, yaw, roll, gx, gy, smile, brow, wide) in enumerate(x):
                row = track[i]
                row.update(
                    delta_pitch=float(pitch),
                    delta_yaw=float(yaw),
                    delta_roll=float(roll),
                )
                if mode != "head":
                    muscles = Muscles(
                        mouth_smile=smile,
                        brow_inner_up=brow,
                        eye_wide=wide,
                        cheek_squint=0.3 * smile,
                    )
                    row["delta_exp"] += (
                        face_delta(muscles) + direct_gaze(gx, gy)
                    ).reshape(1, 63)
            np.savetxt(Path(__file__).with_name(mode + ".csv"), x)
        return original(self, *args, **kwargs)

    Live.setup_Nd = set_track
    try:
        pilot.render("E")
    finally:
        Live.setup_Nd = original
        if mode == "hybrid":
            Live.setup = setup


if __name__ == "__main__":
    render(sys.argv[1])
