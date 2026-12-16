"""Fixed-source Ditto GPU audit. Run in the TRT10 worker, not the API environment."""
import argparse
import json
from pathlib import Path

import cv2
import mediapipe as mp
import numpy as np

def measure(detector, rgb):
    result = detector.detect(mp.Image(image_format=mp.ImageFormat.SRGB, data=np.ascontiguousarray(rgb)))
    if not result.face_landmarks:
        raise RuntimeError('No face landmarks')
    p = np.array([(v.x*rgb.shape[1], v.y*rgb.shape[0]) for v in result.face_landmarks[0]])
    def dist(i, j):
        return np.linalg.norm(p[i]-p[j])
    def iris(i, a, b):
        x, y = p[b]-p[a]
        return (np.array([[x, y], [-y, x]]) @ (p[i]-p[a])) / dist(a, b)**2
    rotation = np.asarray(result.facial_transformation_matrixes[0])[:3, :3]
    pitch, yaw, roll = np.rad2deg([np.arctan2(rotation[2, 1], rotation[2, 2]),
                                  np.arcsin(np.clip(-rotation[2, 0], -1, 1)),
                                  np.arctan2(rotation[1, 0], rotation[0, 0])])
    x, y = (iris(468, 33, 133)+iris(473, 362, 263))/2
    width = dist(61, 291)
    scores = {c.category_name: c.score for c in result.face_blendshapes[0]}
    return dict(scores, pitch=pitch, yaw=yaw, roll=roll, iris_x=x, iris_y=y,
                open_r=dist(159, 145)/dist(33, 133), open_l=dist(386, 374)/dist(362, 263),
                outer_r=dist(70, 33)/dist(33, 133), outer_l=dist(300, 263)/dist(362, 263),
                inner=dist(107, 133)/dist(33, 133)+dist(336, 362)/dist(362, 263),
                knit=dist(107, 336)/dist(33, 263), gap=dist(13, 14)/width,
                corner=(p[13, 1]+p[14, 1]-p[61, 1]-p[291, 1])/(2*width))


def audit(runtime, detector, avatar, args):
    from .main import (CacheStore, MotionPlan, DITTO_EMOTION_INDEX,
                       build_ditto_ctrl_info, rig_controls, render_rig)
    from .live_controls import RigFrame
    from .sera_rig import POSES, Muscles, blink_weight, nod_pitch, sera_face
    out = args.output / avatar
    out.mkdir(parents=True, exist_ok=True)
    source_path = CacheStore(runtime.config.data_root / 'avatar-cache').get(avatar)['source_path']
    runtime._register_avatar(avatar, Path(source_path))
    sdk = runtime._load_sdk()
    source = runtime.avatar_sources[avatar]
    results = {}
    def render(name, control):
        rgb = render_rig(sdk, source, control)
        results[name] = measure(detector, rgb)
        cv2.imwrite(str(out / (name+'.jpg')), cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR),
                    [cv2.IMWRITE_JPEG_QUALITY, 97])

    for name in ['neutral'] + [n for n in DITTO_EMOTION_INDEX if n != 'neutral']:
        for strength in ([0] if name == 'neutral' else [.5, 1]):
            plan = MotionPlan(expression=name, expression_test=True, intensity=strength)
            render(f'v5-{name}-{strength}', build_ditto_ctrl_info(plan, 60)[10])
    for name, pose in POSES.items():
        render(name, rig_controls(RigFrame(muscles=pose)))
    for key in Muscles.model_fields:
        for value in (.5, 1):
            render(f'{key}-{value}', rig_controls(RigFrame(muscles={key:value})))
    for axis, bound in [('yaw_deg',12), ('pitch_deg',10), ('roll_deg',6)]:
        for sign in (-1,1):
            render(f'{axis}-{sign}', rig_controls(RigFrame(head={axis:sign*bound})))
    for axis in ('x','y'):
        for sign in (-1,1):
            render(f'gaze-{axis}-{sign}', rig_controls(RigFrame(gaze={axis:sign})))
    for sign in (-1,1):
        for ratio in (.6, 1., 1.4, 1.8):
            control = rig_controls(RigFrame(gaze={'y':sign}))
            control['independent_gaze'] = False
            delta = control['delta_exp'].reshape(21,3)
            delta[13,1], delta[16,1] = delta[11,1]*ratio, delta[11,1]*.35
            render(f'comp-{sign}-{ratio}', control)
    for yaw in (-10, 10):
        for gaze in (-1, 0, 1):
            render(f'coupled-{yaw}-{gaze}', rig_controls(RigFrame(head={'yaw_deg':yaw}, gaze={'x':gaze})))
    for i in range(7):
        render(f'blink-{i}', rig_controls(RigFrame(muscles=POSES['SharedSurprise'], gaze={'x':.8},
                                                   closure=blink_weight(i))))
    for i in range(17):
        render(f'nod-{i}', rig_controls(RigFrame(head={'pitch_deg':nod_pitch(i*.04)})))
    for stance, emotion in [('celebrate','happy'), ('comfort','sad'), ('surprise','surprise')]:
        for t in (.30,.70,1.25,2.00):
            control = rig_controls(RigFrame())
            control['delta_exp'] = sera_face(stance, emotion, .9, t, .5).reshape(1, 63)
            render(f'{stance}-{t}', control)
    for sign in (-1, 1):
        for muscle in ('eye_wide','eye_squint'):
            render(f'combined-{muscle}-{sign}', rig_controls(RigFrame(muscles={muscle:1},
                                                                    gaze={'x':sign,'y':sign})))
    if args.maps:
        with np.load(args.maps, allow_pickle=False) as maps:
            rows = dict(zip(maps['au_names'], maps['W']))
        for name in ['browInnerUp','browOuterUp','browDown','eyeSquint','eyeWide','mouthSmile','mouthFrown','mouthDimple']:
            delta = rows[name] if name in rows else rows[name+'Left']+rows[name+'Right']
            control = rig_controls(RigFrame())
            control['independent_gaze'] = control['rig_face'] = False
            control['delta_exp'] = delta.reshape(1, 63)
            render(f'map-{name}', control)
    if args.sweep:
        for amount in (-.010, -.007, -.004, .004, .007, .010):
            for axis in (0, 1):
                control = rig_controls(RigFrame())
                control['independent_gaze'] = control['rig_face'] = False
                control['delta_exp'].reshape(21, 3)[[11, 15], axis] = amount
                render(f'iris{axis}-{amount}', control)
        for dy in (.0,.003,.006,.009):
            for z in (0, -.004, -.008):
                control = rig_controls(RigFrame())
                d = control['delta_exp'].reshape(21, 3)
                d[14,1], d[5,1], d[20,2] = .013, dy, z
                render(f'lower-{dy}-{z}', control)
        for i in (0, 1, 2, 3, 4, 5, 7, 8, 9, 10, 13, 14, 16, 18, 20):
            for axis in range(3):
                for sign in (-1, 1):
                    d = np.zeros((21, 3), np.float32)
                    d[i, axis] = sign*.010
                    render(f'p{i}-{axis}-{sign}', dict(delta_exp=d.reshape(1, 63), preserve_speech_lips=True,
                                                       allow_smile_corners=i in (14, 20)))
    (out / 'scores.json').write_text(json.dumps(results, indent=2, default=float))
    print(avatar, len(results), flush=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--avatars', nargs='+', default=['demo-seoyeon','demo-doyun'])
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--maps', type=Path)
    parser.add_argument('--sweep', action='store_true')
    parser.add_argument('--web', action='store_true', help='Read displayed frames from sera_rig_e2e.cjs')
    args = parser.parse_args()
    model = Path('/models/ditto/ditto_pytorch/aux_models/face_landmarker.task')
    if not model.exists():
        model = Path('models/ditto/ditto_pytorch/aux_models/face_landmarker.task')
    options = mp.tasks.vision.FaceLandmarkerOptions(
        base_options=mp.tasks.BaseOptions(model_asset_path=str(model)),
        output_face_blendshapes=True, output_facial_transformation_matrixes=True)
    with mp.tasks.vision.FaceLandmarker.create_from_options(options) as detector:
        if args.web:
            frames = json.loads((args.output/'frames.json').read_text())
            for frame in frames:
                jpg = cv2.imread(str(args.output / f"{frame['pts']}.jpg"))
                frame.update(measure(detector, cv2.cvtColor(jpg, cv2.COLOR_BGR2RGB)))
            (args.output/'scores.json').write_text(json.dumps(frames, indent=2, default=float))
            return
        from .main import DittoLiveRuntime, WorkerConfig
        runtime = DittoLiveRuntime(WorkerConfig.from_env())
        for avatar in args.avatars:
            audit(runtime, detector, avatar, args)


if __name__ == '__main__':
    main()
