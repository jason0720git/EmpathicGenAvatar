from types import SimpleNamespace

import numpy as np
import pytest

from app.listening_motion import idle_variant_policy, registered_head_mask
from app.main import DittoLiveRuntime, IDLE_FPS, build_idle_ctrl_info, idle_frame_count


@pytest.mark.parametrize("variant,peaks", [(3, {13: 2.5}), (5, {15: 5.0, 26: 4.1})])
def test_strokes_keep_source_pose_before_between_and_after(variant, peaks):
    controls = build_idle_ctrl_info(variant, 60, frame_offset=13)
    pitch = np.array([controls[13+i]["delta_pitch"] for i in range(60)])
    maxima = np.flatnonzero((pitch[1:-1] > pitch[:-2]+1e-9) & (pitch[1:-1] >= pitch[2:]-1e-9)) + 1
    assert list(maxima) == list(peaks)
    np.testing.assert_allclose(pitch[maxima], list(peaks.values()), atol=.13)
    assert np.all(pitch[:11] == 0) and abs(pitch[20])<1e-9 and np.all(pitch[32:] == 0)
    assert all(c["delta_roll"] == c["delta_yaw"] == 0 and not c["delta_exp"].any() for c in controls.values())
    policy = idle_variant_policy(variant, idle_frame_count(variant), IDLE_FPS)
    assert policy["cycles"] == len(peaks) and policy["frames"] == 60
    np.testing.assert_allclose([s["start_ms"] + s["down_ms"] for s in policy["nods"]], maxima*40, atol=20)


def test_registered_mask_preserves_face_tapers_upper_neck_and_anchors_shoulders():
    native = np.full((100, 100), .9, np.float32)
    mesh = np.zeros((1, 478, 3), np.float32)
    mesh[0, 10, 1], mesh[0, 152, 1] = .25, .70
    mesh[0, 234, 0], mesh[0, 454, 0] = .30, .70
    image = np.zeros((200, 200, 3), np.uint8)
    image[80, 120] = [20, 30, 40]
    def detect(crop):
        # Verify the mesh sees the registered crop, including affine translation.
        np.testing.assert_array_equal(crop[30, 60], [20, 30, 40])
        return mesh
    mask = registered_head_mask(native, image, np.array([[1., 0, 60], [0, 1., 50]]), detect)
    assert np.array_equal(mask[:63], native[:63])  # Eyes and mouth retain native blending.
    assert mask[70, 50] == native[70, 50]
    assert 0 < mask[77, 50] < native[77, 50]
    assert mask[77, 85] == 0 and np.all(mask[86:] == 0)
    assert np.all(np.diff(mask, axis=0) <= 0) and np.all(native == .9)


def test_sera_idle_and_cues_use_source_pose_while_other_portraits_keep_native_motion(monkeypatch, tmp_path):
    import app.main as main
    setup_args = []
    fake_sdk = SimpleNamespace(setup=lambda *a, **kw: setup_args.append(kw),
                               setup_Nd=lambda *a, **kw: None, run_chunk=lambda *a: None,
                               close=lambda: None)
    runtime = DittoLiveRuntime(SimpleNamespace(sampling_timesteps=1))
    runtime.native_putback_mask = np.ones((2, 2), np.float32)
    runtime.putback = SimpleNamespace()
    runtime.head_masks["demo-seoyeon"] = np.zeros((2, 2), np.float32)
    runtime.avatar_sources.update({"demo-seoyeon": {}, "other": {}})
    monkeypatch.setattr(runtime, "_load_sdk", lambda: fake_sdk)
    monkeypatch.setattr(main, "IdleJpegFrameSink", lambda *a, **kw: SimpleNamespace(frame_count=0, close=lambda: None))
    for variant in range(6):
        runtime._generate_idle_blocking("demo-seoyeon", variant, tmp_path)
        assert setup_args[-1]["use_d_keys"] == ()
        assert setup_args[-1]["drive_eye"]
        assert runtime.putback.mask_ori_float is runtime.head_masks["demo-seoyeon"]
    runtime._generate_idle_blocking("other", 3, tmp_path)
    assert setup_args[-1]["use_d_keys"] is None
    assert runtime.putback.mask_ori_float is runtime.native_putback_mask


def test_quiet_loops_drift_slowly_join_at_rest_and_avoid_double_blinks():
    from app.sera_rig import blink_track
    for variant in (0, 1):
        track = build_idle_ctrl_info(variant, 400)
        pose = np.array([[c[k]*c['boundary_alpha'] for k in ('delta_pitch','delta_yaw','delta_roll')]
                         for c in track.values()])
        assert np.max(np.abs(pose)) < 1
        assert np.max(np.abs(np.diff(pose,axis=0))) < .07
        assert np.max(np.abs(pose[[0,-1]])) == 0
        assert np.ptp(pose[:,1]) > 1
        blinks = blink_track(400, False, np.random.default_rng(672+variant), quiet=True)
        peaks = np.where(blinks==1)[0]
        assert 3 <= len(peaks) <= 5
        assert np.min(np.diff(peaks)) >= 66 and not np.any(blinks[-32:])


def test_alternate_loop_requires_complete_matching_manifest_and_never_includes_cues(tmp_path):
    import json
    from app.main import idle_playlist
    first, second = tmp_path/'a', tmp_path/'b'
    first.mkdir()
    second.mkdir()
    paths = [first/'0000.jpg']
    paths[0].touch()
    def write(directory, variant, sha):
        (directory/'motion-policy.json').write_text(json.dumps({'variant':variant,'source_sha256':sha}))
    write(first,0,'a')
    write(second,1,'a')
    assert idle_playlist(first,0,paths,second)==paths
    extra = second/'0000.jpg'
    extra.touch()
    assert idle_playlist(first,0,paths,second)==paths+[extra]
    assert idle_playlist(first,3,paths,second)==paths
    write(second,1,'old')
    assert idle_playlist(first,0,paths,second)==paths


def test_sera_idle_smile_is_separate_from_zero_and_matches_across_cues():
    from app.main import apply_sera_idle, POSES, face_delta

    expected = face_delta(POSES['Neutral']).reshape(1,63) * .752
    assert np.linalg.norm(expected) > 0
    for variant in range(6):
        count = idle_frame_count(variant)
        controls = build_idle_ctrl_info(variant, count)
        for i in (0, count-1):
            row = controls[i]
            row['closure'] = .5
            apply_sera_idle(row, i, variant)
            np.testing.assert_allclose(row['delta_exp'], expected, atol=1e-8)
            assert row['closure'] == row['delta_pitch'] == row['delta_yaw'] == row['delta_roll'] == 0
            assert row['allow_smile_corners'] and row['preserve_speech_lips']
        if variant == 3:
            controls[13]['closure'] = .9
            apply_sera_idle(controls[13], 13, variant)
            assert controls[13]['closure'] == .9 and controls[13]['delta_pitch'] > 2.4


def test_neutral_sera_does_not_inherit_mouth_correction_from_previous_avatar():
    from app.main import REST_MOUTH_GAIN

    runtime = DittoLiveRuntime(SimpleNamespace(sampling_timesteps=1))
    runtime.native_putback_mask = None
    runtime.putback = SimpleNamespace()
    runtime.head_masks['demo-seoyeon'] = np.ones((2,2), np.float32)
    runtime.sdk = SimpleNamespace(motion_stitch=SimpleNamespace())
    runtime.avatar_sources.update({'demo-seoyeon':{}, 'other':{}})
    for key, gain in [('other', REST_MOUTH_GAIN), ('demo-seoyeon', 0), ('other', REST_MOUTH_GAIN)]:
        runtime._source_for_render(key)
        assert runtime.sdk.motion_stitch.rest_mouth_gain == gain


def test_streaming_speech_uses_calibrated_offset_and_preserves_benchmark_profiles():
    from app.main import DittoRealtimeRuntime, DITTO_PREROLL_FRAMES

    preroll = DittoRealtimeRuntime._preroll_frames_for
    assert preroll('quality') == preroll('fast') == 11
    assert preroll('fast_preroll9') == 9 and preroll('fast_preroll5') == 5
    assert DITTO_PREROLL_FRAMES == 13
