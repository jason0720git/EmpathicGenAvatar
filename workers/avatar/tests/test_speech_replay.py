import copy

import numpy as np
import pytest

from app.cog_calibration import Calibration
from app.speech_fit import apply, fit, project, perturb, export_profile, reuse_profile
from app.speech_metrics import metrics, masks
from app.speech_replay import control, Replay, LEAD


def clip():
    names = [key+"_"+side for key in (
        "Brow_Raise_Inner","Brow_Raise_Outer","Brow_Drop","Brow_Compress","Eye_Blink","Eye_Wide",
        "Eye_Squint","Cheek_Raise","Mouth_Smile","Mouth_Frown","Mouth_Dimple","Mouth_Stretch",
        "Mouth_Press","Mouth_Funnel_Up","Mouth_Pucker_Up") for side in ("L","R")]+["Jaw_Open","Mouth_Close"]
    def make(i):
        w = dict.fromkeys(names,0)
        w["Brow_Raise_Outer_L"] = i/2
        w["Mouth_Smile_L"] = w["Mouth_Smile_R"] = 40
        w["Eye_Blink_L"] = w["Eye_Blink_R"] = 75 if i%9==8 else 0
        return dict(weights=list(w.values()),level=.1,turn=i//25,head=dict(x=0,y=0,z=7),
                    left=dict(x=-4,y=6),right=dict(x=-4,y=6))
    return dict(names=names,frames=[make(i) for i in range(125)])


def test_preserve_rendered_weights_angles_and_clocks():
    data = clip()
    row = control(data["frames"][8],data["names"])
    assert row.head.roll_deg==7 and row.muscles.mouth_smile==.4
    assert row.gaze.x==-.5 and row.gaze.y==.5
    assert row.closure==.75 and row.muscles.brow_outer_up_left==.04
    p = Calibration(np.zeros((11,63)),np.ones(4),np.ones((3,2)),np.linspace(0,1,7))
    replay = Replay(data,p)
    first = replay.apply({},40*LEAD,1)
    assert first["closure"]==0 and first["pose_lock"]==1
    assert replay.apply({},40*(LEAD+8),1)["closure"]==pytest.approx(.75)
    assert replay.used=={0,8}
    off = Replay(data,p,without_policy=True)
    assert all(not np.any(t["delta_exp"]) and t["closure"]==t["delta_roll"]==0 for t in off.frames)
    n = len(data["frames"])
    residual = dict(delta=np.zeros((n,21,3)), pose=np.ones((n,3)), closure=np.ones(n))
    residual["delta"][1,14,1] = .01
    with pytest.raises(ValueError, match="residual"):
        Replay(data,p,residual)
    assert first["preserve_speech_lips"] and first["allow_smile_corners"]
    assert not project(perturb(25))[:,[6,12,17,19]].any()
    bad = copy.deepcopy(data["frames"][0])
    bad["head"]["z"] = 120
    with pytest.raises(ValueError, match="angle"):
        control(bad,data["names"])


def test_holdout_pixels_cannot_change_the_profile_or_replayed_targets(tmp_path):
    data = clip()
    ref = np.random.default_rng(44).normal(0,.03,(125,132))
    ref[:,131] = .5
    ref[:,[25,87]] = .34
    baseline = ref.copy()
    baseline[:,129:131] += np.linspace(0,.05,125)[:,None]
    pilot = baseline[:66].copy()
    pilot[:,43] += perturb(66)[:,0]*.01
    params = fit(data,ref,baseline,pilot,[baseline,baseline])
    edited = ref.copy()
    edited[75:] += .123
    alt = fit(data,edited,baseline,pilot,[baseline,baseline])
    for a,b in zip(params,alt):
        np.testing.assert_array_equal(a,b)
    first,second = apply(data,params,baseline),apply(data,alt,baseline)
    export_profile(tmp_path/"profile.npz",params)
    reused = reuse_profile(tmp_path/"profile.npz",data,baseline)
    assert np.isfinite(first["delta"]).all()
    for k in first:
        np.testing.assert_array_equal(first[k],second[k])
        np.testing.assert_array_equal(first[k],reused[k])
    # Arbitrary changes to articulation controls and mouth measurements cannot
    # affect the calibrated track or its metrics.
    oral = copy.deepcopy(data)
    for item in oral["frames"]:
        for j,name in enumerate(oral["names"]):
            if name.startswith(("Jaw_", "Mouth_Close", "Mouth_Press","Mouth_Funnel","Mouth_Pucker","Mouth_Stretch")):
                item["weights"][j] = 91
    edited = ref.copy()
    edited[:,124:126] = 55
    edited[:,129:] = -45
    variant = fit(oral,edited,baseline,pilot,[baseline,baseline])
    for a,b in zip(params,variant):
        np.testing.assert_array_equal(a,b)
    np.testing.assert_array_equal(apply(oral,variant,baseline)["delta"],first["delta"])
    assert not first["delta"][:,[6,12,14,17,19,20]].any()
    assert control(oral["frames"][1],oral["names"]) == control(data["frames"][1],data["names"])
    with pytest.raises(ValueError,match="training turns"):
        fit(data,ref,baseline,baseline[:80],[baseline])
    scores = metrics(data,ref,baseline,"test")
    assert set(scores) == {"brow","lift","lid","blink","yaw","pitch","roll"}
    assert all(mae==0 for mae,_ in scores.values())
    assert not np.any(masks(data,"fit")[1]&masks(data,"test")[1])
