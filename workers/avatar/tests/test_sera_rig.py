import copy

import numpy as np
import pytest
from pydantic import ValidationError

from app.live_controls import ControlMessage, LiveControlState, RigFrame
from app.main import (BlinkAwareMotionStitch, MotionPlan, RealtimePcmTimeline, build_ditto_ctrl_info,
                      live_target_controls, rig_controls)
from app.sera_rig import POSES, Muscles, blink_track, blink_weight, face_delta, nod_pitch, sera_face


def test_all_poses_protect_pupils_centers_and_aperture():
    assert len(POSES) == 10 and len(Muscles.model_fields) == 11
    for pose in POSES.values():
        d = face_delta(pose)
        assert not np.any(d[[6, 11, 12, 15, 17, 18, 19, 20]])
        assert np.max(abs(d)) <= .023
    assert face_delta(Muscles(mouth_smile=1))[14, 1] < 0 < face_delta(Muscles(mouth_frown=1))[14, 1]
    assert not np.any(face_delta(Muscles(mouth_smile=1, mouth_frown=1)))
    assert not np.any(sera_face('plain', 'neutral', 1, .7, 1))
    np.testing.assert_allclose(sera_face('demo', 'surprise', 1, 3, .7), face_delta(POSES['SharedSurprise']))


@pytest.mark.parametrize('payload', [
    {'muscles':{'unknown':1}}, {'muscles':{'eye_squint':True}}, {'muscles':{'mouth_smile':1.1}},
    {'muscles':{'eye_wide':float('nan')}}, {'muscles':{},'expression':'sad'},
    {'closure':-1}, {'gesture':'jump'}, {'lock_head':'false'}])
def test_input_validation(payload):
    with pytest.raises(ValidationError):
        ControlMessage(type='control', seq=1, **payload)


def test_gesture_peaks_and_pause_spacing():
    assert blink_weight(0) == blink_weight(6) == 0 and blink_weight(3) == 1
    assert nod_pitch(.31) == pytest.approx(7) and nod_pitch(.62) == 0
    for speaking in (True, False):
        w = blink_track(1200, speaking, np.random.default_rng(1))
        peaks = np.where(w == 1)[0]
        assert len(peaks) > 15
        assert not w[0] and not w[-1]
        assert np.min(np.diff(peaks)) >= 6
        assert np.max(np.diff(peaks)) <= (46 if speaking else 66)
        assert np.max(abs(np.diff(w))) <= .5


def test_gestures_survive_slider_update_without_replaying_and_reset_clears_pose():
    state = LiveControlState(lambda p:live_target_controls(MotionPlan(),p),lambda _:None)
    state.receive({'type':'control','seq':1,'gesture':'blink','lock_head':True})
    state.receive({'type':'control','seq':2,'gesture':'nod','muscles':{'mouth_smile':.9}})
    state.receive({'type':'control','seq':3,'gaze':{'x':1}})
    frames=[state.apply({}, i*40) for i in range(32)]
    assert [i for i,c in enumerate(frames) if c.get('closure') == 1] == [3]
    assert frames[8]['delta_pitch'] > 6.9 and frames[17]['delta_pitch'] == 0
    assert frames[20]['pose_lock'] == 1
    assert frames[30]['delta_exp'].reshape(21,3)[14,1] < -.01
    assert frames[30]['independent_gaze'] and frames[30]['allow_smile_corners']
    state.receive({'type':'control.reset','seq':4})
    for i in range(32, 240):
        last=state.apply({}, i*40)
    assert last == {}


class Stitch:
    idx = 0
    relative_d = True
    drive_eye = True
    delta_eye_arr = np.zeros((2,63), np.float32)
    delta_eye_arr[1,34] = .014
    delta_eye_idx_list = [0]
    d0 = {'pitch':np.array([3.]),'t':np.array([.5])}

    def __call__(self, source, driver, **kwargs):
        self.idx += 1
        self.last_driver = driver
        self.last_drive_eye = self.drive_eye
        out = kwargs.get('delta_exp',np.zeros((1,63))).reshape(1,21,3).copy()
        out[:,17,:] = np.linalg.norm(out)
        return np.zeros_like(out),out


def test_eyelid_has_priority_over_gaze_and_blink_does_not_mutate_source():
    model = Stitch()
    wrapper = BlinkAwareMotionStitch(model)
    target = rig_controls(RigFrame(muscles=POSES['SharedSurprise'], gaze={'x':1,'y':1}, closure=1))
    saved = copy.deepcopy(target)
    driver = {'pitch':np.array([12.]),'t':np.array([1.]),'exp':np.array([.4])}
    _, out = wrapper({}, driver, **target, pose_lock=1)
    assert model.idx == 1 and model.drive_eye and not model.last_drive_eye
    assert model.last_driver['pitch'][0] == 3 and model.last_driver['exp'][0] == .4
    assert driver['pitch'][0] == 12 and np.array_equal(target['delta_exp'],saved['delta_exp'])
    assert not np.any(out[:,[13,16,17]]) and out[0,11,0] == 0
    assert out[0,11,1] == pytest.approx(.014*1.12)
    assert np.max(np.linalg.norm(out[:,[14,20]],axis=-1)) <= .01001


def test_speech_clock_generates_the_planned_face_only_after_real_pcm():
    model = Stitch()
    wrapper = BlinkAwareMotionStitch(model)
    plan = MotionPlan(temporal_policy='sera', stance='celebrate', expression='happy', intensity=.88)
    controls = build_ditto_ctrl_info(plan, 100)
    timeline = RealtimePcmTimeline(lead_frames=25)
    timeline.append(np.full(640*50,3000,np.int16))
    wrapper.set_speech_timeline(timeline,0,'happy','celebrate',.88)
    frames=[wrapper({}, {}, **controls[i])[1] for i in range(48)]
    assert not np.any(frames[24][:,[1,2,5,14]])
    assert frames[43][0,14,1] < -.005 and not np.any(frames[43][:,17])
    assert len(wrapper.protection_stats['sera_samples']) == 2
    assert model.idx == 48


def test_explicit_preset_in_auto_turn_has_full_speech_safe_gain():
    patch={'expression':'happy','intensity':1}
    auto=live_target_controls(MotionPlan(temporal_policy='sera',stance='plain'),patch)
    manual=live_target_controls(MotionPlan(expression_test=True),patch)
    np.testing.assert_allclose(auto['face'],manual['face'])


def test_speech_accents_and_release_use_the_last_spoken_face_as_absolute_anchor():
    model = Stitch()
    wrapper = BlinkAwareMotionStitch(model)
    timeline = RealtimePcmTimeline(lead_frames=0, tail_frames=25)
    samples = np.full(640*32, 24000, np.int16)
    samples[-640:] = 0
    timeline.append(samples)
    timeline.finish()
    wrapper.set_speech_timeline(timeline, 0, 'happy', 'celebrate', .8)
    controls = build_ditto_ctrl_info(MotionPlan(temporal_policy='sera', stance='celebrate'), 57)
    faces = [wrapper({}, {}, **controls[i])[1] for i in range(57)]
    # A single quiet sample should not cause a full scale smile rebound.
    assert abs(faces[31][0,14,1] - faces[30][0,14,1]) < .001
    assert faces[31][0,1,1] != 0
    for i in (32, 38, 44, 50, 56):
        assert faces[i][0,1,1] == pytest.approx(faces[31][0,1,1] * timeline.boundary_weight(i), abs=1e-7)


def test_causal_pose_filter_keeps_explicit_nod_and_speech_articulation_intact():
    inner = Stitch()
    inner.d0 = {'pitch':np.zeros((1,66), np.float32), 't':np.zeros((1,3), np.float32)}
    adapter = BlinkAwareMotionStitch(inner)
    timeline = RealtimePcmTimeline(lead_frames=0)
    timeline.append(np.ones(640*40, np.int16))
    adapter.set_pose_timeline(timeline, 0)
    poses = []
    for i in range(40):
        x = (-1.)**i
        driver = {k:np.full_like(v,x) for k,v in inner.d0.items()}
        driver['exp'] = np.full((1,63),x,np.float32)
        kwargs = {'delta_pitch':7.}
        result = adapter._ease_pose({}, driver, kwargs)
        assert kwargs['delta_pitch'] == 7.
        assert result['exp'] is driver['exp']
        assert result['pitch'].dtype == np.float32 and result['pitch'].shape == (1,66)
        assert np.all(driver['pitch'] == x)
        poses.append(result['pitch'][0,0])
        inner.idx += 1
    assert max(np.abs(poses)) < .11
    adapter._reset_turn()
    assert adapter.pose_timeline is None and not adapter.pose_filter


def test_manual_happy_nod_and_speaking_blinks_do_not_start_in_the_silent_handoff():
    from app.main import NodIntent
    plan = MotionPlan(expression='happy', expression_test=True,
                      nod=NodIntent(start_ms=420,duration_ms=560))
    frames = build_ditto_ctrl_info(plan, 150, frame_offset=13, hold_expression_end=True)
    assert all(c['delta_pitch'] == 0 for i,c in frames.items() if i < 13+25+10)
    assert max(c['delta_pitch'] for c in frames.values()) > 4.5
    plan = MotionPlan(temporal_policy='sera', stance='celebrate')
    frames = build_ditto_ctrl_info(plan, 150, frame_offset=13, hold_expression_end=True)
    assert all(frames[i]['closure'] == 0 for i in range(13, 13+25+16))
    assert any(c.get('closure') == 1 for c in frames.values())
