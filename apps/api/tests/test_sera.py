import asyncio
import json

import pytest

from app.behavior import BehaviorPlanner
from app.gaussian_realtime import GaussianProposal
from app.native_a2f import NativeA2F
from app.sera import SeraAffect, grounded, segments


def plans(text, **overrides):
    fields = dict(emotion="happy", intensity=.8, move="acknowledge", stance="celebrate",
                  positive_unit=1, confidence=.62, demonstration=False)
    fields.update(overrides)
    ditto = BehaviorPlanner().from_affect(SeraAffect(**fields).resolve(text)).motion_plan
    gaussian = GaussianProposal(**fields, head={"yaw": 5}, gaze={"x": 1}).to_behavior(text)
    return ditto, gaussian


def test_current_turn_evidence_is_an_entire_unquoted_unit():
    text = "친구가 “응, 기뻐!”라고 했어요.\n저도 정말 좋아요!"
    assert segments(text) == ["친구가 “응,", "기뻐!", "”라고 했어요.", "저도 정말 좋아요!"]
    assert [grounded(text, n) for n in range(6)] == [False, False, False, False, True, False]
    assert not grounded("와" * 97, 1)
    assert not grounded("!!", 1)
    assert not grounded("“" + "가" * 540 + ". 정말 기뻐요! ”", 2)
    assert grounded("It’s great. I'm happy!", 2)
    assert grounded("“기뻐요!” 기뻐요! 기뻐요!", 3)


def test_recent_listening_nod_gates_automatic_receipt_only_until_audio_onset():
    plan = SeraAffect(emotion='happy', intensity=.8, move='acknowledge', stance='celebrate',
                      positive_unit=1, confidence=.9, demonstration=False)
    planner = BehaviorPlanner()
    args = dict(affect=plan, requested=None, motion_override=False, listening_nod_age_ms=800)
    busy = planner.resolve(**args, conversation_elapsed_ms=399).motion_plan
    clear = planner.resolve(**args, conversation_elapsed_ms=400).motion_plan
    assert busy.nod is None and clear.nod.amplitude_deg == 7
    assert busy == clear.model_copy(update={'nod': None})
    assert planner.resolve(affect=plan, requested=clear, motion_override=True, listening_nod_age_ms=0).motion_plan == clear


def test_celebration_needs_grounding_on_both_renderers():
    ditto, gaussian = plans("합격해서 정말 기뻐요!")
    assert ditto.expression == gaussian.emotion == "happy"
    assert ditto.stance == gaussian.stance == "celebrate"
    assert ditto.nod.duration_ms == 620 and gaussian.nod
    assert ditto.temporal_policy == "sera"
    assert gaussian.gaze.x == pytest.approx(.32 + .44 * .8)
    quiet_ditto, quiet_gaussian = plans("안녕하세요.", stance="plain", positive_unit=0)
    assert quiet_ditto.intensity == quiet_gaussian.intensity == .20
    for text in ("", "“축하합니다”"):
        ditto, gaussian = plans(text)
        assert ditto.stance == gaussian.stance == "plain"
        assert ditto.expression == gaussian.emotion == "neutral"
        assert ditto.intensity == gaussian.intensity == .25


@pytest.mark.parametrize("kwargs", [dict(move="repair"), dict(move="protect"), dict(confidence=.61)])
def test_safety_repair_and_low_confidence_override_requested_demonstration(kwargs):
    ditto, gaussian = plans("활짝 웃어 주세요.", demonstration=True, **kwargs)
    assert ditto.expression == gaussian.emotion == "neutral"
    assert ditto.nod is None and not gaussian.nod
    assert ditto.gaze.x == gaussian.gaze.x == gaussian.head.yaw == 0
    assert not ditto.expression_test


def test_demo_and_support_are_distinct_from_celebration():
    ditto, gaussian = plans("웃어 주세요.", demonstration=True, positive_unit=0)
    assert ditto.expression_test and gaussian.move is None
    assert ditto.temporal_policy == "sera" and ditto.stance == "plain" and ditto.gaze.mode == "pupil"
    assert ditto.expression == gaussian.emotion == "happy"
    assert ditto.nod is None and not gaussian.nod
    ditto, gaussian = plans("힘들어요.", move="reflect", stance="comfort", positive_unit=0)
    assert ditto.expression == gaussian.emotion == "sad"
    assert ditto.nod is None and not gaussian.nod


@pytest.mark.parametrize("bad", [dict(move="celebrate"), dict(confidence=True), dict(intensity="0.8"),
                                 dict(positive_unit=-1), dict(demonstration="false"), dict(extra="x")])
def test_malformed_tool_reply_keeps_voice_available_without_using_a_partial_plan(bad):
    fields = dict(emotion="happy", intensity=.8, move="acknowledge", stance="celebrate",
                  positive_unit=1, confidence=.9, demonstration=False)
    for model in (SeraAffect, GaussianProposal):
        result = model.from_tool(json.dumps({**fields, **bad}))
        assert result.confidence == 0 and result.emotion == "neutral" and not result.allows_receipt


def test_missing_native_sdk_is_visible_without_fallback(tmp_path):
    bridge = NativeA2F(tmp_path)
    asyncio.run(bridge.start())
    assert not bridge.health()["ready"]
    assert "SeraFaceBridge.exe" in bridge.health()["error"]
    assert not bridge.endpoint
