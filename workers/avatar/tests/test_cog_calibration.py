import json
from types import SimpleNamespace

import numpy as np
import pytest
from pydantic import ValidationError

from app import main
from app.cog_calibration import (ACTIONS, Calibration, REFERENCE, channels, fit)
from app.cog_landmarks import EYES, geometry
from app.live_controls import RigFrame
from app.paired_clip import challenge, probes, protocol, target
from app.sera_rig import Muscles, POSES, face_delta, sera_face


def profile():
    basis = np.stack([face_delta(Muscles(**{k:1})).ravel() for k in ACTIONS])
    return Calibration(basis*.8, np.full(4,1.2), np.full((3,2),1.4), np.linspace(0,.85,7))


def test_geometry_and_17_channels():
    assert len(set(EYES.ravel())) == 62
    points = np.random.default_rng(15).normal(250,100,(478,2))
    a = geometry(points, np.eye(3))
    b = geometry(points*1.4+85, np.eye(3))
    np.testing.assert_allclose(a,b,atol=1e-7)
    c = channels(POSES["SharedSurprise"], .25,-.7,.4, [3,-2,1])
    assert c.shape == (17,)
    np.testing.assert_allclose(c[8:], [.25,.25,.7,0,0,.4,3,-2,1])
    with pytest.raises(ValidationError):
        RigFrame(cog="false")


def test_fit_limits_and_guard_against_missing_eyes():
    reference = json.loads(REFERENCE.read_text())
    rest = np.zeros(129)
    for eye in rest[:124].reshape(2,31,2):
        eye[12,1] = .35
    samples = {r["label"]:rest.copy() for r in probes()}
    with pytest.raises(ValueError, match="blink"):
        fit(samples, reference)
    for i in range(1,7):
        samples[f"blink{i}"][:124].reshape(2,31,2)[:,12,1] *= 1-i/6
    samples["yaw1"][126] = -3
    result = fit(samples, reference)
    assert np.all(np.diff(result.blink_curve)>=0)
    assert result.pose_gain[0,1] == 1.55
    assert np.all(result.gaze_gain == 1)
    samples["eye_wide"][0] = np.nan
    with pytest.raises(ValueError, match="Non-finite"):
        fit(samples,reference)


def test_static_manual_pcm_and_idle_use_profile_without_changing_classic():
    p = profile()
    command = RigFrame(muscles=POSES["SharedJoy"],head={"yaw_deg":5},gaze={"x":1})
    standard = main.rig_controls(command)
    tuned = main.rig_controls(command,p)
    assert tuned["delta_yaw"] == pytest.approx(7)
    assert standard["delta_yaw"] == 5
    assert np.max(abs(tuned["delta_exp"])) <= .0261
    assert not np.any(tuned["delta_exp"].reshape(21,3)[[6,12,17,19]])
    assert np.array_equal(standard["delta_exp"],main.rig_controls(command)["delta_exp"])
    live = main.live_target_controls(main.MotionPlan(),command.model_dump(),p)
    assert np.allclose(live["face"], p.face(command.muscles))
    assert np.allclose(live["gaze"], p.gaze(1,0))
    assert np.allclose(sera_face("demo","happy",1,.7,0,p.face),live["face"])
    idle = main.build_idle_ctrl_info(4,75,profile=p)
    assert any(np.any(c["delta_exp"]) for c in idle.values())
    wrapper = main.BlinkAwareMotionStitch(SimpleNamespace(setup=lambda:None))
    wrapper.calibration = p
    wrapper.setup()
    assert wrapper.calibration is None


def test_registration_invalidates_personal_fit_on_source_change(tmp_path,monkeypatch):
    worker = main.DittoLiveRuntime(SimpleNamespace(data_root=tmp_path))
    original = tmp_path / "input"
    original.write_bytes(b"first")
    worker.native_putback_mask = None
    worker.putback = SimpleNamespace()
    worker.sdk = SimpleNamespace(avatar_registrar=lambda *args,**kwargs: {"x_s_info_lst":[{}]},
                                 motion_stitch=SimpleNamespace())
    worker._register_avatar("a", original)
    monkeypatch.setattr(main, "calibrate", lambda probe:profile())
    first = worker.calibration("a")
    worker._register_avatar("a", original)
    assert worker.calibration("a") is first
    old = worker.idle_path("a", 0, True)
    assert old != worker.idle_path("a", 0)
    old.mkdir(parents=True)
    original.write_bytes(b"second")
    worker._register_avatar("a", original)
    assert not old.exists()
    assert "a" not in worker.calibrations
    assert worker.calibration("a") is not first


def test_clips_and_probe_partition():
    plan = protocol()
    assert (plan["start"],plan["holdout"],len(plan["frames"])) == (28,393,571)
    independent = challenge()
    assert len(independent["frames"]) == 260
    assert not set(r["label"] for r in probes()) & {r["label"] for r in independent["frames"][10:]}
    for row in plan["frames"] + independent["frames"]:
        target(row)
