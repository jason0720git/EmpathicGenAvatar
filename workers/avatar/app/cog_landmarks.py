"""Image-space counterpart of CogPortrait's upper-face geometry. All coordinates
are in eye widths, in a canthus frame, with x right and y down in the image.
No face images, absolute landmarks or fitted user data are written by the worker.
"""
from pathlib import Path

import numpy as np

# For each side: 16 lid contour points, 10 brow points, iris center and rim.
EYES = np.array([
    [33,246,161,160,159,158,157,173,133,155,154,153,145,144,163,7,
     46,53,52,65,55,70,63,105,66,107,468,469,470,471,472],
    [362,398,384,385,386,387,388,466,263,249,390,373,374,380,381,382,
     276,283,282,295,285,300,293,334,296,336,473,474,475,476,477],
])
POSE = ("yaw", "pitch", "roll")


def detector():
    import mediapipe as mp
    model = Path("/models/ditto/ditto_pytorch/aux_models/face_landmarker.task")
    if not model.is_file():
        model = Path("models/ditto/ditto_pytorch/aux_models/face_landmarker.task")
    opts = mp.tasks.vision.FaceLandmarkerOptions(
        base_options=mp.tasks.BaseOptions(model_asset_path=str(model)),
        output_facial_transformation_matrixes=True)
    return mp.tasks.vision.FaceLandmarker.create_from_options(opts)


def geometry(mesh, matrix):
    points = mesh[EYES]
    axis = points[:,8] - points[:,0]
    scale2 = (axis**2).sum(axis=1)
    if (scale2 < 64).any():
        raise ValueError("Eyes too small for automatic calibration")
    rot = np.stack((axis, np.column_stack((-axis[:,1], axis[:,0]))), axis=2)
    eyes = ((points - points[:,:1]) @ rot) / scale2[:,None,None]
    yaw, pitch, roll = np.rad2deg([np.arcsin(np.clip(-matrix[2,0], -1, 1)),
        np.arctan2(matrix[2,1], matrix[2,2]), np.arctan2(matrix[1,0], matrix[0,0])])
    left, right, upper, lower = mesh[[61,291,13,14]]
    axis = right-left
    # Distance to corner chord, insensitive to image tilt.
    curve = np.dot((upper+lower-left-right)*.5, [-axis[1],axis[0]]) / (axis@axis)
    gap = np.linalg.norm(upper-lower)/np.linalg.norm(axis)
    return np.r_[eyes.ravel(), curve, gap, yaw, pitch, roll]


def detect_mesh(tracker, rgb):
    import mediapipe as mp
    result = tracker.detect(mp.Image(image_format=mp.ImageFormat.SRGB, data=np.ascontiguousarray(rgb)))
    if not result.face_landmarks:
        raise ValueError("No face found in rendered calibration probe")
    mesh = np.array([(p.x*rgb.shape[1],p.y*rgb.shape[0]) for p in result.face_landmarks[0]])
    return mesh, np.asarray(result.facial_transformation_matrixes[0])


def measure(tracker, rgb):
    return geometry(*detect_mesh(tracker, rgb))


def features(samples):
    """Directional observables, evaluated relative to the same person's rest."""
    eyes = np.asarray(samples)[...,:124].reshape(*samples.shape[:-1],2,31,2)
    return np.concatenate([
        -eyes[..., [21,25],1].reshape(*samples.shape[:-1],4),
        eyes[...,12,1]-eyes[...,4,1],
        eyes[...,26,:].mean(axis=-2),
        samples[...,124:]
    ], axis=-1)
