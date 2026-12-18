from __future__ import annotations

import asyncio
import contextlib
import copy
import hashlib
import json
import os
import queue
import re
import secrets
import shutil
import subprocess
import struct
import sys
import threading
import time
import traceback
import uuid
import wave
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

import cv2
import numpy as np
from fastapi import FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, Response, StreamingResponse
from pydantic import BaseModel, Field
from .live_controls import LiveControlState, RigFrame
from .cog_calibration import Calibration, calibrate, VERSION as COG_VERSION
from .sera_rig import Muscles, POSES, blink_track, direct_gaze, face_delta, nod_pitch, sera_face
from .companion_expression import COMPANION_EXPRESSION_POLICY, SOBIA_REFERENCE_COMMIT, CompanionExpression
from .listening_motion import LISTENING_NODS, idle_variant_policy, registered_head_mask


class PrepareIn(BaseModel):
    avatar_id: str = Field(min_length=1, max_length=128)
    avatar_version: int = Field(ge=1)
    source_path: str
    quality: dict | None = None


class RigIn(BaseModel):
    avatar_id: str = Field(min_length=1, max_length=128)
    source_path: str
    target: RigFrame


class IdleIn(PrepareIn):
    """One-shot full-frame idle-loop preparation for an approved avatar."""

    cog: bool = False
    variants: int = Field(default=6, ge=1, le=6)


class RenderIn(BaseModel):
    avatar_id: str = Field(min_length=1, max_length=128)
    turn_id: str = Field(min_length=1, max_length=128)
    session_id: str | None = None
    audio_path: str | None = None
    audio_streaming: bool = False
    text: str = Field(default="", max_length=4_000)
    # Deliberately a named product preset, never an arbitrary client-supplied
    # diffusion-step count. This keeps the quality baseline reproducible.
    render_profile: Literal["quality", "fast", "fast_preroll9", "fast_preroll5"] = "quality"
    motion_plan: "MotionPlan | None" = None


class HeadPose(BaseModel):
    yaw_deg: float = Field(default=0, ge=-12, le=12)
    pitch_deg: float = Field(default=0, ge=-10, le=10)
    roll_deg: float = Field(default=0, ge=-6, le=6)


class GazeIntent(BaseModel):
    mode: Literal["head_cue", "pupil"] = "head_cue"
    pattern: Literal["hold", "avert_return"] = "hold"
    x: float = Field(default=0, ge=-1, le=1)
    y: float = Field(default=0, ge=-1, le=1)


class NodIntent(BaseModel):
    start_ms: int = Field(default=300, ge=0, le=10_000)
    duration_ms: int = Field(default=460, ge=260, le=1_200)
    amplitude_deg: float = Field(default=5, ge=2, le=8)


class MotionPlan(BaseModel):
    """The worker-side bounded affect plan used by the Ditto adapter."""

    expression: Literal["angry", "disgust", "fear", "happy", "neutral", "sad", "surprise", "contempt"] = "neutral"
    intensity: float = Field(default=0.35, ge=0, le=1)
    expression_test: bool = False
    expression_render_mode: Literal["off", "native", "legacy", "speech_safe"] = "speech_safe"
    cog: bool = False
    temporal_policy: Literal["steady", "sobia", "sera"] = "steady"
    stance: Literal["plain", "comfort", "steady", "encourage", "celebrate", "surprise"] | None = None
    head: HeadPose = Field(default_factory=HeadPose)
    gaze: GazeIntent = Field(default_factory=GazeIntent)
    nod: NodIntent | None = None


# Native Ditto order, shared by the UI and affect function schema.
DITTO_EMOTION_INDEX = {name: index for index, name in enumerate(
    ("angry", "disgust", "fear", "happy", "neutral", "sad", "surprise", "contempt")
)}
PRESET_VERSION = "native8-speech-protected-v5-smile"
# Based on vendor/LivePortrait/src/gradio_pipeline.py's smile, eyebrow and
# lip-variation controls. Ditto uses 21 implicit 3D keypoints, flattened to 63.
# Affect presets keep pupil controls untouched; explicit pupil mode is separate.
# Only calibrated positive y offsets at 13/16
# widen lids; the adapter below attenuates those offsets during native blinks.
PROTECTED_EYE_POINTS = (11, 15, 18)
PUPIL_CONTROL_POINTS = (11, 15)
GAZE_CONTROL_VERSION = "liveportrait-pupil-opt-in-v1"
LID_CONTROL_POINTS = (13, 16)
SPEECH_LIP_POINTS = (6, 12, 14, 17, 19, 20)
SPEECH_CENTER_POINTS = (6, 12, 17, 19)
SMILE_CORNER_POINTS = (14, 20)
SMILE_CORNER_MAX_DELTA = 0.010
# Accepted v2 presets (smile, eyebrow). Retuned states use independent sparse
# combinations below rather than variations of the same eyebrow scalar.
FACIAL_PRESETS = {
    "angry": (-0.20, -12.0),
    "disgust": (0.0, -19.0),
    "happy": (1.0, 0.0),
    "neutral": (0.0, 0.0),
}
# FACS-inspired targets, empirically measured implicit coordinates, not AUs.
# See docs/native8-expression-presets.md and calibrate_affect.py.
FACIAL_COMPONENTS = {
    "fear": {(1, 0): .020, (2, 0): -.020, (1, 1): .010, (2, 1): -.010,
             (13, 1): .005, (16, 1): .002, (14, 1): .006, (20, 2): .007},
    "sad": {(1, 0): .012, (2, 0): -.012, (1, 1): .016, (2, 1): -.009,
            (14, 1): .022, (20, 1): .004, (3, 1): .003, (7, 1): .003},
    "surprise": {(1, 1): .009, (2, 1): -.009, (13, 1): .010, (16, 1): .006},
    "contempt": {(20, 0): .024, (20, 2): .008, (14, 1): -.003,
                 (3, 1): .009, (7, 1): -.014},
}


def facial_template(name: str) -> np.ndarray:
    d = np.zeros((21, 3), dtype=np.float32)
    if name in FACIAL_COMPONENTS:
        for (point, axis), value in FACIAL_COMPONENTS[name].items():
            d[point, axis] = value
        return d.reshape(1, 63)
    smile, brow = FACIAL_PRESETS[name]
    for point, value in ((20, -0.01), (14, -0.02), (17, 0.0065),
                         (3, -0.0035), (7, -0.0035)):
        d[point, 1] += smile * value
    d[17, 2] += smile * 0.003
    if brow > 0:
        d[1, 1] += brow * 0.001
        d[2, 1] -= brow * 0.001
    else:
        d[1, 0] -= brow * 0.001
        d[2, 0] += brow * 0.001
        d[1, 1] += brow * 0.0003
        d[2, 1] -= brow * 0.0003
    if name == "disgust":
        # Unequal brow contraction and a small asymmetric corner downturn.
        d[1] *= 0.6
        d[14, 1] = 0.004
        d[20, 1] = 0.008
    # Keep the accepted Happy/Angry presets, but do not impose lip-center
    # offsets in the retuned states.
    if name not in {"happy", "angry"}:
        d[[6, 12, 17, 19]] = 0
    d[list(PROTECTED_EYE_POINTS)] = 0
    return d.reshape(1, 63)


DITTO_AFFECT_DELTA_EXP = {name: facial_template(name) for name in DITTO_EMOTION_INDEX}


def affect_residual_gain(plan: MotionPlan) -> float:
    return 1.0 if plan.expression_test else (0.65 if plan.expression in FACIAL_COMPONENTS else 0.35)


# LivePortrait's small lip-variation-three control, not jaw opening. Applied
# after speech protection and boundary blending so all states share one rest
# contour. Keep this conservative: large center-lip offsets break closures.
REST_MOUTH_GAIN = 2.0
REST_MOUTH_PROFILE = "lower-lip-relax-v1"


def rest_mouth_offset(scale, gain: float) -> np.ndarray:
    delta = np.zeros((1, 21, 3), dtype=np.float32)
    amount = float(np.clip(gain, 0, 2))
    delta[0, 19, 1] = amount * .001
    delta[0, 19, 2] = amount * .0001
    delta[0, 17, 1] = amount * -.0001
    # Ditto transform_keypoint uses s * (R * kp + exp) + t: expression
    # offsets are scaled, NOT rotated. Leave source warp coordinates intact.
    return delta * np.asarray(scale, dtype=np.float32).reshape(-1, 1, 1)


class BlinkAwareMotionStitch:
    """Keep the bounded lid-opening residual from opposing native blinks.

    Wrap the upstream component without mutating vendor files or its cached
    frame controls. Unknown/no-blink schedules leave the residual unchanged.
    """
    def __init__(self, inner, rest_mouth_gain: float = 0.0):
        self.inner = inner
        self.rest_mouth_gain = float(np.clip(rest_mouth_gain, 0, 2))
        self.boundary_timeline = None
        self.boundary_preroll = 0
        self.calibration = None
        self._reset_turn()

    def _reset_turn(self):
        self.speech_energy = 0.
        self.pose_timeline = None
        self.pose_filter = {}
        self.live_preroll = 0
        self.speech_timeline = None
        self.speech_stance = None
        self.speech_face = np.zeros((21, 3), np.float32)
        self.speech_gain = 0.0
        self.speech_start_frame = None
        self.speech_expression = "neutral"
        self.speech_performance = None
        self.shape_expression = True
        self.last_speech_pupil = None
        self.live_controls = None
        self.live_timeline = None
        self.protection_stats = {"frames": 0, "peak_removed_lip_delta": 0.0}

    def setup(self, *args, **kwargs):
        self.boundary_timeline = None
        self.calibration = None
        self._reset_turn()
        return self.inner.setup(*args, **kwargs)

    def set_pose_timeline(self, timeline, preroll):
        self.pose_timeline = timeline
        self.pose_preroll = preroll

    def _ease_pose(self, source, driver, kwargs):
        # A two-stage causal filter follows slow changes without duplicating
        # syllable beats. Filter only the driver's pose, before SERA gestures,
        # calibration and manual controls. Never filter expression or PCM.
        frame = self.inner.idx - self.pose_preroll
        weight = self.pose_timeline.boundary_weight(frame)
        for key in ("delta_yaw", "delta_pitch", "delta_roll"):
            if key in kwargs:
                kwargs[key] *= weight
        reference = self.inner.d0 if self.inner.relative_d else source
        if reference is None:
            return driver
        eased = driver.copy()
        for key in ("yaw", "pitch", "roll", "t"):
            if key not in driver or key not in reference:
                continue
            origin = reference[key]
            first, second = self.pose_filter.get(key, (origin, origin))
            first = first + .42 * (driver[key] - first)
            second = second + .42 * (first - second)
            self.pose_filter[key] = (first, second)
            eased[key] = origin + (.56 * weight) * (second - origin)
        return eased

    def set_boundary_timeline(self, timeline, preroll):
        self.boundary_timeline = timeline
        self.boundary_preroll = preroll

    def set_speech_timeline(self, timeline, preroll, expression='neutral', stance=None, intensity=0,
                            *, turn_key=None, shape_expression=True):
        self.speech_intensity = intensity
        self.speech_stance = stance
        self.speech_timeline = timeline
        self.speech_preroll = preroll
        self.speech_expression = expression
        # A turn key selects the regional controller only on the legacy SOBIA path.
        self.speech_performance = (CompanionExpression(expression, intensity, turn_key)
                                   if stance is None and turn_key is not None and shape_expression else None)
        self.shape_expression = shape_expression

    def set_live_controls(self, controls, preroll, timeline=None):
        self.live_controls = controls
        self.live_preroll = preroll
        self.live_timeline = timeline

    def __getattr__(self, name):
        return getattr(self.inner, name)

    def __call__(self, x_s_info, x_d_info, **kwargs):
        if self.speech_timeline is not None and "delta_exp" in kwargs:
            frame = self.inner.idx - self.speech_preroll
            rms = self.speech_timeline.frame_rms(frame)
            energy = float(np.clip((20*np.log10(max(rms or 0, 1e-7))+54)/35, 0, 1))
            if rms is not None and self.speech_start_frame is None:
                self.speech_start_frame = frame
            elapsed = max(0,frame-(self.speech_start_frame if self.speech_start_frame is not None else frame))*.04
            if self.speech_stance:
                if rms is not None:
                    # Integrate accents, avoiding a fresh grimace on every 40 ms sample.
                    tau = .14 if energy > self.speech_energy else .22
                    self.speech_energy += (energy-self.speech_energy)*(1-np.exp(-.04/tau))
                    self.speech_face = sera_face(self.speech_stance, self.speech_expression,
                                                 self.speech_intensity, elapsed, self.speech_energy,
                                                 self.calibration.face if self.calibration else face_delta)
                # Report actual rendered control samples separately from the
                # provisional preallocation (streaming duration is still unknown).
                if rms is not None:
                    visible = frame-self.speech_start_frame
                    if visible in (8, 18, 31, 50):
                        self.protection_stats.setdefault("sera_samples", []).append({
                            "speech_ms": visible*40, "rms": rms,
                            "face_norm": float(np.linalg.norm(self.speech_face)),
                            "brow_y": float(self.speech_face[1, 1]),
                            "lid_y": float(self.speech_face[13, 1]),
                            "corner_y": float(self.speech_face[14, 1])})
                kwargs['allow_smile_corners'] = True
            elif self.speech_performance is None and self.shape_expression:
                settle_phase = float(np.clip((elapsed-.8)/1.2,0,1))
                settle = 1-.12*settle_phase*settle_phase*(3-2*settle_phase)
                # One entrance/settle trajectory per utterance, not one emotional
                # peak per syllable. The energy contribution is deliberately small.
                target = (.95+.05*energy)*settle if rms is not None else 0.0
                attack = .28 if self.speech_expression == 'happy' else .55 if self.speech_expression in ('sad','fear') else .42
                tau = attack if target > self.speech_gain else .60
                self.speech_gain += (target-self.speech_gain)*(1-np.exp(-.04/tau))
            adjusted = kwargs["delta_exp"].copy().reshape(21,3)
            # Modulate selected affect only; preserve independent pupil intent.
            affect_points = [i for i in range(21) if i not in PROTECTED_EYE_POINTS]
            if self.speech_stance:
                # Scale the last spoken face once. Compounding this envelope
                # across the tail used to drop the expression halfway through.
                adjusted[affect_points] = self.speech_face[affect_points] * self.speech_timeline.boundary_weight(frame)
            elif self.speech_performance is not None:
                adjusted = self.speech_performance.apply(adjusted, rms)
            elif self.shape_expression:
                adjusted[affect_points] *= self.speech_gain
            # Streaming allocation is provisional. A short actual response can
            # end mid-glance: return pupil intent during its known silent tail.
            if rms is not None:
                self.last_speech_pupil = adjusted[[11, 15]].copy()
            else:
                # Do not start a scheduled glance after speech already ended.
                adjusted[[11, 15]] = self.last_speech_pupil if self.last_speech_pupil is not None else 0
            adjusted[[11, 15]] *= self.speech_timeline.boundary_weight(frame)
            kwargs["delta_exp"] = adjusted.reshape(1,63)
        if self.pose_timeline is not None:
            x_d_info = self._ease_pose(x_s_info, x_d_info, kwargs)
        if self.live_controls is not None:
            live_frame = self.inner.idx-self.live_preroll
            # The SDK still stitches overlap/padding after the last packet.
            # Those frames have no browser PTS to acknowledge. Waiting for
            # them stalls the return to idle until the feedback timeout.
            if self.live_timeline is None or self.live_timeline.accepts_video(live_frame*40):
                self.live_controls.wait_for_frame(live_frame*40)
                boundary_weight = self.live_timeline.boundary_weight(live_frame) if self.live_timeline is not None else 1
                kwargs = self.live_controls.apply(kwargs, live_frame*40, boundary_weight)
        if self.calibration:
            self.calibration.adjust(kwargs)
        # Attenuate the audio driver's pose before the source-relative mix.
        # Explicit offsets, nod timing and articulation are still applied.
        lock = kwargs.pop('pose_lock', 0)
        if lock:
            reference = getattr(self.inner, 'd0', None) if self.inner.relative_d else x_s_info
            if reference is not None:
                x_d_info = x_d_info.copy()
                for key in ('yaw', 'pitch', 'roll', 't'):
                    if key in reference and key in x_d_info:
                        x_d_info[key] = x_d_info[key]*(1-lock) + reference[key]*lock
        # Keep source eye masks set by setup. During direct control we inject
        # the calibrated eye displacement once and skip Ditto's pose-follow
        # correction in BOTH stitch passes. Never mutate a cached blink array.
        closure = kwargs.pop('closure', None)
        independent = kwargs.pop('independent_gaze', False)
        blink = getattr(self.inner, 'delta_eye_arr', None)
        rig_face = kwargs.pop('rig_face', self.speech_stance is not None)
        if (closure is not None or independent or rig_face) and getattr(self.inner, 'drive_eye', False) and blink is not None:
            native = np.asarray(blink).reshape(-1, 21, 3)
            norms = np.linalg.norm(native.reshape(len(native), -1), axis=1)
            peak = int(norms.argmax())
            if closure is None:
                schedule = self.inner.delta_eye_idx_list
                stage = schedule[self.inner.idx % len(schedule)]
                closure = float(norms[stage] / max(norms[peak], 1e-8))
                displacement = native[stage]
            else:
                displacement = native[peak] * (1.12*closure)
            delta = np.array(kwargs.get('delta_exp', np.zeros((1,63))), dtype=np.float32).reshape(21, 3)
            if rig_face:
                # Correct measured horizontal pupil drift of unilateral brow lifts.
                # Avoid oversteering at the extremes of explicit gaze.
                trim = .12*(delta[1, 0]+delta[2, 0])
                delta[[11, 15], 0] += trim * max(0., 1-abs(float(delta[11, 0]))/.007)
            if independent:
                # In this model the vertical pupil controls also lift/drop the lids.
                # Counter the aperture change without cancelling squint or blink.
                vertical = delta[11, 1]
                delta[13, 1] += 1.16*vertical
                delta[16, 1] += .48*vertical
            eye = [11, 13, 15, 16, 18]
            delta[eye] = delta[eye]*(1-closure) + displacement[eye]
            kwargs['delta_exp'] = delta.reshape(1, 63)
            self.inner.drive_eye = False
            try:
                return self._stitch(x_s_info, x_d_info, kwargs)
            finally:
                self.inner.drive_eye = True
        return self._stitch(x_s_info, x_d_info, kwargs)

    def _stitch(self, x_s_info, x_d_info, kwargs):
        protect = kwargs.pop("preserve_speech_lips", False)
        smile_corners = kwargs.pop("allow_smile_corners", False)
        boundary_alpha = kwargs.pop("boundary_alpha", None)
        if self.boundary_timeline is not None:
            boundary_alpha = self.boundary_timeline.boundary_weight(self.inner.idx - self.boundary_preroll)
        baseline = None
        if protect:
            # Two tiny stitching passes, NOT two Audio2Motion/decoder passes.
            # Replay the same state so relative motion, fade and blink advance
            # exactly once. Preserve the audio-only final lip keypoints.
            keys = ("idx", "d0", "fade_dst", "pose_s", "x_s", "scale_ratio", "use_d_keys")
            saved = {k: copy.deepcopy(getattr(self.inner, k)) for k in keys if hasattr(self.inner, k)}
            base_kwargs = {k: v for k, v in kwargs.items() if k != "delta_exp"}
            try:
                _, baseline = self.inner(x_s_info, copy.deepcopy(x_d_info), **base_kwargs)
                baseline = baseline.copy()
            finally:
                for key, value in saved.items():
                    setattr(self.inner, key, value)
        delta = kwargs.get("delta_exp")
        blink = getattr(self.inner, "delta_eye_arr", None)
        schedule = getattr(self.inner, "delta_eye_idx_list", None)
        if (delta is not None and (np.any(delta.reshape(21, 3)[list(LID_CONTROL_POINTS), 1])
                                  or np.any(delta.reshape(21, 3)[list(PUPIL_CONTROL_POINTS)]))
                and blink is not None and schedule is not None and len(schedule)
                and getattr(self.inner, "drive_eye", False)):
            norms = np.linalg.norm(np.asarray(blink).reshape(len(blink), -1), axis=1)
            peak = float(np.max(norms))
            if peak > 0:
                index = schedule[self.inner.idx % len(schedule)]
                weight = float(np.clip(1 - norms[index] / peak, 0, 1))
                adjusted = delta.copy().reshape(21, 3)
                adjusted[list(LID_CONTROL_POINTS), 1] *= weight
                adjusted[list(PUPIL_CONTROL_POINTS)] *= weight
                kwargs["delta_exp"] = adjusted.reshape(1, 63)
        result = self.inner(x_s_info, x_d_info, **kwargs)
        if baseline is not None:
            source, driving = result
            driving = driving.copy()
            removed = float(np.max(np.abs(driving[:, SPEECH_LIP_POINTS] - baseline[:, SPEECH_LIP_POINTS])))
            protected = SPEECH_CENTER_POINTS if smile_corners else SPEECH_LIP_POINTS
            driving[:, protected] = baseline[:, protected]
            if smile_corners:
                # Bound the final displacement, including stitch coupling and
                # pose rotation. Never add a lip-center/jaw-opening residual.
                offsets = driving[:, SMILE_CORNER_POINTS] - baseline[:, SMILE_CORNER_POINTS]
                lengths = np.linalg.norm(offsets, axis=-1, keepdims=True)
                offsets *= np.minimum(1.0, SMILE_CORNER_MAX_DELTA / np.maximum(lengths, 1e-8))
                driving[:, SMILE_CORNER_POINTS] = baseline[:, SMILE_CORNER_POINTS] + offsets
                self.protection_stats["smile_corner_frames"] = self.protection_stats.get("smile_corner_frames", 0) + 1
                self.protection_stats["peak_corner_delta"] = max(self.protection_stats.get("peak_corner_delta", 0.0), float(np.max(np.linalg.norm(offsets, axis=-1))))
            self.protection_stats["frames"] += 1
            self.protection_stats["peak_removed_lip_delta"] = max(self.protection_stats["peak_removed_lip_delta"], removed)
            result = (source, driving)
        if boundary_alpha is not None:
            source, driving = result
            alpha = float(np.clip(boundary_alpha, 0, 1))
            # Close the actual implicit-coordinate loop, not just the pose
            # offsets. No RGB crossfade or reversed eye-blink playback.
            result = (source, source + alpha * (driving - source))
        if self.rest_mouth_gain:
            source, driving = result
            # A constant rest-contour bias preserves audio-driven coordinate
            # differences and native head motion. Do not reset it at loop or
            # talk boundaries, and do not let lip protection remove it.
            result = (source, driving + rest_mouth_offset(x_s_info["scale"], self.rest_mouth_gain))
        return result
# Silent loops and offline exports keep the original frontend + overlap
# offset. For streamed speech the frontend already slices its context.
# Calibrate against the emitted PCM and pixels (docs/sera-neutral-body.md).
DITTO_CHUNKSIZE = (3, 5, 2)
DITTO_PREROLL_FRAMES = 13
DITTO_SPEECH_PREROLL_FRAMES = 11
# Increment whenever the generated idle media semantics change, so existing
# cached loops cannot mask a behavior fix in a browser session.
IDLE_ASSET_VERSION = 18  # Neutral portrait plus a removable SERA warmth layer.
IDLE_FPS = 25
IDLE_FRAME_COUNT = 400  # 16 seconds, not a slowed-down 8-second clip
# Real talking turns reserve a small silent motion bridge at each edge. The
# browser receives these frames, but never receives silent PCM for the lead.
# 1000 ms at 25 fps; match browser ENTRY_MIX_MS / EXIT_TAIL_MS.
# Extra silence gives geometry time to settle without touching spoken frames.
DITTO_TURN_LEAD_FRAMES = 25
DITTO_TURN_TAIL_FRAMES = 25


def pupil_gaze_delta(gaze: GazeIntent) -> np.ndarray:
    """Conservative LivePortrait implicit pupil offsets, not gaze-angle tracking.

    Preserve upstream asymmetric horizontal coefficients and the net vertical
    pupil coefficient (-.0005) after its blink compensation. Omit its extra
    lid deformation: native Ditto blinks and calibrated affect own the lids.
    Normalized intent maps to +/-4 upstream slider units, NOT degrees.
    """
    delta = np.zeros((21, 3), dtype=np.float32)
    if gaze.mode == "pupil":
        x, y = gaze.x * 4.0, gaze.y * 4.0
        delta[11, 0] = x * (0.0007 if x > 0 else 0.001)
        delta[15, 0] = x * (0.001 if x > 0 else 0.0007)
        delta[[11, 15], 1] = y * -0.0005
    return delta.reshape(1, 63)


def gaze_aversion_weight(seconds: float, start: float = 2.0) -> float:
    """A single brief glance: 360ms outward, 440ms hold, 600ms return.

    Timing is an engineering preset, not inferred attention or a clinical rule.
    Outside the event the additional pupil offset is exactly zero.
    """
    t = seconds - start
    if t < 0 or t >= 1.4:
        return 0.0
    phase = min(1.0, t / .36, (1.4 - t) / .60)
    return float(phase * phase * (3 - 2 * phase))


def build_ditto_ctrl_info(plan: MotionPlan, frame_count: int, fps: int = 25, frame_offset: int = 0, hold_expression_end: bool = False, profile: Calibration | None = None) -> dict[int, dict[str, float | np.ndarray]]:
    """Convert safe turn-level controls into Ditto's documented frame controls.

    Legacy head cues remain the default. Opt-in pupil intent is independent
    of head offsets and affect intensity, with a smooth onset/release.
    """
    if frame_count <= 0:
        return {}
    if fps <= 0 or frame_offset < 0:
        raise ValueError("fps must be positive and frame_offset nonnegative")
    gaze_yaw = plan.gaze.x * 3.0 if plan.gaze.mode == "head_cue" else 0.0
    gaze_pitch = -plan.gaze.y * 2.0 if plan.gaze.mode == "head_cue" else 0.0
    base = {
        "delta_yaw": float(np.clip(plan.head.yaw_deg + gaze_yaw, -12, 12)),
        "delta_pitch": float(np.clip(plan.head.pitch_deg + gaze_pitch, -10, 10)),
        "delta_roll": plan.head.roll_deg,
    }
    total_frames = frame_count + frame_offset
    controls: dict[int, dict[str, float | np.ndarray]] = {frame: dict(base) for frame in range(total_frames)}
    template = DITTO_AFFECT_DELTA_EXP[plan.expression].copy()
    if plan.expression_render_mode in {"off", "native"}:
        template[:] = 0
    elif plan.expression_render_mode == "speech_safe":
        template.reshape(21, 3)[list(SPEECH_LIP_POINTS)] = 0
        if plan.expression == "happy":
            # Recover a bounded smile without the legacy point-17 aperture
            # and depth changes that compete with consonant closure.
            points = template.reshape(21, 3)
            points[14, 1] = -0.014
            points[20, 1] = -0.008
            points[[3, 7], 1] = -0.005
        for control in controls.values():
            control["preserve_speech_lips"] = True
            if plan.expression == "happy" and plan.intensity > 0:
                control["allow_smile_corners"] = True
    if profile and plan.expression_render_mode == "speech_safe" and plan.expression != "neutral":
        template = sera_face("demo", plan.expression, 1., 1., 0., profile.face).reshape(1,63)
        for control in controls.values():
            control["rig_face"] = True
            control["allow_smile_corners"] = True
    if plan.temporal_policy == "sera" and plan.stance and plan.expression_render_mode == "speech_safe":
        # Dynamic face coefficients are filled at stitch time from actual PCM.
        template[:] = 0
    if plan.intensity > 0 and np.any(template):
        residual_gain = affect_residual_gain(plan)
        attack_frames = max(4, round(0.16 * fps))
        release_frames = max(6, round(0.22 * fps))
        for frame in range(frame_offset, total_frames):
            visible_frame = frame - frame_offset
            attack = min(1.0, (visible_frame + 1) / attack_frames)
            release = 1.0 if hold_expression_end else min(1.0, (total_frames - frame) / release_frames)
            residual = template * (residual_gain * plan.intensity * min(attack, release))
            if plan.expression == "surprise":
                # A reaction peaks early and settles to a raised-brow tone;
                # it never creates a held-open jaw or repeats every sentence.
                seconds = visible_frame / fps
                residual *= 0.85 + 0.15 * np.exp(-max(0.0, seconds - 0.5) / 0.7)
            controls[frame]["delta_exp"] = residual
    gaze_delta = ((profile.gaze if profile else direct_gaze)(plan.gaze.x, plan.gaze.y).reshape(1, 63)
                  if (profile or plan.temporal_policy == 'sera') and plan.gaze.mode == 'pupil'
                  else pupil_gaze_delta(plan.gaze))
    if np.any(gaze_delta):
        ramp_frames = max(2, round(.24 * fps))
        for frame in range(frame_offset, total_frames):
            attack = min(1.0, (frame - frame_offset) / ramp_frames)
            release = 1.0 if hold_expression_end else min(1.0, (total_frames - 1 - frame) / ramp_frames)
            phase = min(attack, release)
            weight = phase * phase * (3 - 2 * phase)
            if plan.gaze.pattern == "avert_return":
                # Skip rather than truncate an event when known audio is short.
                # SERA times a glance from the first PCM frame. The streaming
                # timeline also contains silent motion bridges at both ends.
                padded = plan.temporal_policy == "sera" and hold_expression_end
                elapsed = frame - frame_offset - (DITTO_TURN_LEAD_FRAMES if padded else 0)
                spoken = frame_count - (DITTO_TURN_LEAD_FRAMES + DITTO_TURN_TAIL_FRAMES if padded else 0)
                weight *= gaze_aversion_weight(elapsed / fps) if spoken / fps >= 3.64 else 0.0
            controls[frame]["delta_exp"] = controls[frame].get("delta_exp", 0) + gaze_delta * weight
    if profile or plan.temporal_policy == "sera":
        # On a padded turn the first blink is timed from actual speech,
        # away from the initial receipt nod and the moving idle eyelids.
        lead = min(frame_count, DITTO_TURN_LEAD_FRAMES) if hold_expression_end else 0
        closures = np.zeros(frame_count, np.float32)
        closures[lead:] = blink_track(frame_count-lead)
        for i, closure in enumerate(closures):
            control = controls[i + frame_offset]
            control["closure"] = float(closure)
            if plan.gaze.mode == "pupil":
                control["independent_gaze"] = True
            if plan.expression_render_mode == "speech_safe":
                control.setdefault("delta_exp", np.zeros((1, 63), np.float32))
    if plan.nod is None:
        return controls

    start_frame = frame_offset + round(plan.nod.start_ms / 1_000 * fps)
    if hold_expression_end and (plan.temporal_policy == "sera" or plan.expression_test):
        # Even the manual Happy test's nod must not peak inside the idle handoff.
        start_frame += DITTO_TURN_LEAD_FRAMES
    duration_frames = max(2, round(plan.nod.duration_ms / 1_000 * fps))
    end_frame = start_frame + duration_frames
    # A short utterance must not squeeze a planned nod into a few frames.
    if end_frame > total_frames:
        return controls
    for frame in range(start_frame, end_frame):
        phase = (frame - start_frame) / max(1, end_frame - start_frame - 1)
        # Smooth 0 → peak → 0 pitch envelope. The amplitude is bounded by
        # NodIntent, so camera-derived noise cannot create a violent motion.
        envelope = (nod_pitch(phase, 1, 1) if plan.temporal_policy == "sera"
                    else float(np.sin(np.pi * phase) ** 2))
        controls[frame]["delta_pitch"] = float(np.clip(base["delta_pitch"] + plan.nod.amplitude_deg * envelope, -10, 10))
    return controls


def build_ditto_emotion_condition(plan: MotionPlan, frame_count: int) -> np.ndarray:
    """Blend neutral and one named Ditto condition by affect intensity.

    Passing a frame sequence uses Ditto's documented ``emo`` ndarray path.
    This makes intensity meaningful for its coarse emotion conditioning as
    well as for the private ``delta_exp`` residual preset.
    """

    neutral = np.zeros(8, dtype=np.float32)
    neutral[4] = 8
    target = np.zeros(8, dtype=np.float32)
    # Fear/Surprise native conditioning can impose a smiling/open-jaw bias
    # even when our lip residual is zero. Use neutral audio motion for those
    # speaking states; the distinct brow residual still expresses the affect.
    motion_expression = plan.expression
    if plan.expression_render_mode in {"off", "speech_safe"} or (plan.expression_render_mode == "legacy" and plan.expression in {"fear", "surprise"}):
        motion_expression = "neutral"
    target[DITTO_EMOTION_INDEX[motion_expression]] = 8
    # Match upstream ConditionHandler's stable softmax label vectors, then
    # interpolate in probability space so intensity=0 is truly neutral.
    neutral = np.exp(neutral - neutral.max())
    neutral /= neutral.sum()
    target = np.exp(target - target.max())
    target /= target.sum()
    condition_intensity = plan.intensity
    if plan.expression_test and plan.expression != "neutral" and plan.intensity > 0:
        # The 25% and 50% manual buttons must still be visually diagnostic.
        condition_intensity = min(1.0, 0.35 + 0.65 * plan.intensity)
    blend = neutral * (1 - condition_intensity) + target * condition_intensity
    return np.repeat(blend.reshape(1, 8), max(1, frame_count), axis=0)


def record_ditto_affect_diagnostic(data_root: Path, payload: dict[str, object]) -> None:
    """Append a content-free record of the exact affect sent to Ditto.

    The control-plane decision log proves what was requested.  This companion
    worker log proves the tensor and frame controls that reached the Ditto SDK,
    without retaining dialogue text or audio.
    """

    try:
        destination = data_root / "telemetry" / "ditto-affect-applied.jsonl"
        destination.parent.mkdir(parents=True, exist_ok=True)
        line = json.dumps({"at": time.time(), **payload}, ensure_ascii=False, separators=(",", ":"))
        with destination.open("a", encoding="utf-8") as stream:
            stream.write(line + "\n")
    except OSError as error:
        # Diagnostics must never make the speech/video path unavailable.
        print(f"Ditto affect diagnostic write failed: {error}", flush=True)


def live_target_controls(base: MotionPlan, patch: dict, profile: Calibration | None = None) -> dict:
    """Compile only owned channels; keep Audio2Motion conditioning unchanged."""
    target = {}
    if 'expression' in patch or 'intensity' in patch:
        plan = base.model_copy(update={
            'expression':patch.get('expression',base.expression),
            'intensity':patch.get('intensity',base.intensity),
            'expression_render_mode':'speech_safe', 'expression_test':True, 'temporal_policy':'steady',
            'gaze':GazeIntent(mode='pupil'),
            'head':HeadPose(),'nod':None,
        })
        control = build_ditto_ctrl_info(plan,50,hold_expression_end=True,profile=profile)[25]
        target['face'] = np.asarray(control.get('delta_exp',np.zeros((1,63))),dtype=np.float32).reshape(21,3)
        target['expression'] = plan.expression
        if profile:
            target['muscles'] = True
    if 'muscles' in patch:
        target['face'] = (profile.face if profile else face_delta)(Muscles.model_validate(patch['muscles']))
        target['muscles'] = True
    if 'lock_head' in patch:
        target['lock_head'] = patch['lock_head']
        if patch['lock_head'] and 'head' not in patch:
            target['head'] = np.zeros(3, np.float32)
    if 'closure' in patch:
        target['closure'] = patch['closure']
    if 'gaze' in patch:
        target['gaze'] = (profile.gaze if profile else direct_gaze)(**patch['gaze'])
    if 'head' in patch:
        target['head'] = np.array([patch['head'][key] for key in ('yaw_deg','pitch_deg','roll_deg')],np.float32)
    return target


def idle_playlist(directory: Path, variant: int, paths: list[Path], alternate: Path) -> list[Path]:
    """Alternate quiet loops only when their source and renderer match."""
    if variant not in (0, 1):
        return paths
    try:
        first, second = (json.loads((folder / "motion-policy.json").read_text(encoding="utf8"))
                         for folder in (directory, alternate))
        if first.get("variant") != variant or second.get("variant") != 1-variant:
            return paths
        if not first.get("source_sha256") or {**first, "variant": 1-variant} != second:
            return paths
    except (OSError, ValueError, AttributeError):
        return paths
    extra = [alternate / path.name for path in paths]
    return paths + extra if all(path.is_file() for path in extra) else paths


def idle_frame_count(variant: int) -> int:
    return {3: 60, 4: 75, 5: 60}.get(variant, IDLE_FRAME_COUNT)


def rig_controls(target: RigFrame, profile: Calibration | None = None) -> dict:
    if profile:
        return dict(profile.compile_frame(target), preserve_speech_lips=True,
                    allow_smile_corners=True, independent_gaze=True, rig_face=True)
    compiled = live_target_controls(MotionPlan(), target.model_dump())
    yaw, pitch, roll = compiled['head'].tolist()
    return dict(delta_exp=(compiled['face'] + compiled['gaze']).reshape(1, 63),
                delta_yaw=yaw, delta_pitch=pitch, delta_roll=roll,
                preserve_speech_lips=True, allow_smile_corners=True,
                closure=target.closure, independent_gaze=True, rig_face=True)


def render_rig(sdk, source, controls: dict) -> np.ndarray:
    """Source pose and expression held constant, through the real TRT warp and decoder."""
    info = source['x_s_info_lst'][0]
    sdk.motion_stitch.setup(N_d=100, relative_d=False, drive_eye=True,
                            delta_eye_arr=sdk.default_kwargs['delta_eye_arr'],
                            delta_eye_open_n=-1, x_s_info=info)
    xs, xd = sdk.motion_stitch(info, copy.deepcopy(info), **controls)
    return sdk.decode_f3d(sdk.warp_f3d(source['f_s_lst'][0], xs, xd)).astype(np.uint8)


def build_idle_ctrl_info(variant: int, frame_count: int, frame_offset: int = 0, profile: Calibration | None = None) -> dict[int, dict[str, float | np.ndarray]]:
    """A conservative, seamless idle trajectory in Ditto's pose space.

    The paths return to their start position so browser-side looping does not
    create a pose jump. Mouth movement remains audio-driven and therefore
    stays closed for the silent idle signal.
    """
    def look(x, y):
        if profile:
            return profile.gaze(x, y).reshape(1,63)
        return pupil_gaze_delta(GazeIntent(mode="pupil", x=x, y=y))

    if variant in (3, 4, 5):
        controls = {}
        for frame in range(frame_count + frame_offset):
            t = max(0, frame-frame_offset) / IDLE_FPS
            pitch = sum(stroke.pitch(t) for stroke in LISTENING_NODS.get(variant, ()))
            gaze = look(.45,-.1) * (gaze_aversion_weight(t,.4) if variant == 4 else 0)
            edge = float(np.clip(min((frame-frame_offset)/8,(frame_count-1-(frame-frame_offset))/8),0,1))
            controls[frame] = {"delta_pitch":float(pitch), "delta_yaw":0., "delta_roll":0.,
                               "delta_exp":gaze, "preserve_speech_lips":True,
                               "boundary_alpha":edge*edge*(3-2*edge)}
        return controls
    controls: dict[int, dict[str, float]] = {}
    phase_offset = (0.0, 0.7, 1.4)[variant % 3]
    for frame in range(frame_count + frame_offset):
        visible_frame = max(0, frame - frame_offset)
        gaze_delta = None
        t = visible_frame / IDLE_FPS
        if variant in (0, 1):
            # Small postural shifts at independent tempos. boundary_alpha
            # brings position and velocity to rest at both clip joins.
            side = 1 if variant == 0 else -1
            yaw = side * (.76*np.sin(.52*t + phase_offset) + .21*np.sin(1.14*t))
            breath = np.sin(1.42*t + .38*np.sin(.65*t) + phase_offset)
            pitch = .26*breath + .35*np.sin(.73*t - phase_offset)
            roll = side * (.28*np.sin(.44*t - .7) + .09*breath)
        else:
            # Only the explicit listening preview carries scheduled cues.
            progress = visible_frame / max(1, frame_count - 1)
            phase = 2 * np.pi * progress
            envelope = np.sin(np.pi * progress) ** 2
            yaw = 0.8 * envelope * np.sin(phase + phase_offset)
            pitch = 0.38 * envelope * np.sin(phase * 0.5 + phase_offset) + 0.16 * envelope * np.sin(phase * 2)
            roll = 0.22 * envelope * np.sin(phase * 0.7 + phase_offset)
            pitch += sum(stroke.pitch(t) for stroke in LISTENING_NODS[2])
            gaze_delta = look(.55,-.15) * gaze_aversion_weight(t, start=5.0)
        controls[frame] = {
            "boundary_alpha": float((lambda t: t*t*t*(10+t*(-15+6*t)))(min(1.0, visible_frame / 40, (frame_count-1-visible_frame) / 40))),
            "delta_yaw": float(yaw),
            "delta_pitch": float(pitch),
            "delta_roll": float(roll),
        }
        if gaze_delta is not None:
            controls[frame]["delta_exp"] = gaze_delta
            controls[frame]["preserve_speech_lips"] = True
    return controls


def apply_sera_idle(control: dict, frame: int, variant: int, profile: Calibration | None = None) -> None:
    """Layer Companion's warm Neutral over a truly unposed source.

    Close the movement envelope before adding warmth. Otherwise every loop
    boundary and every listening cue briefly resets the smile to zero.
    """
    edge = control.pop("boundary_alpha")
    for key in ("delta_yaw", "delta_pitch", "delta_roll", "closure"):
        control[key] *= edge
    t = frame / IDLE_FPS
    # The endpoints always meet at the same expression, including short cues.
    gain = .94 + edge * (.04*np.sin(.71*t) + .02*np.sin(.31*t))
    if variant >= 2:
        gain = .94 + edge * (-.04 + .06*np.sin(np.pi*min(t/1.8, 1.)))
    encode = profile.face if profile else face_delta
    smile = encode(POSES["Neutral"]).reshape(1, 63) * np.float32(.80*gain)
    control.update(delta_exp=smile + control.get("delta_exp", 0)*edge,
                   allow_smile_corners=True, preserve_speech_lips=True, rig_face=True)


def idle_blink_open_frames(variant: int) -> list[int]:
    """Fallback open-frame schedule for the vendor blink setup.

    The explicit per-frame SERA closure track takes precedence on playback.
    """

    patterns = (
        [58, 83, 62, 87],
        [71, 59, 88, 74],
        [79, 67, 55, 90],
    )
    return patterns[variant % len(patterns)]


class CancelIn(BaseModel):
    session_id: str = Field(min_length=1, max_length=128)


@dataclass(frozen=True)
class WorkerConfig:
    data_root: Path
    mode: Literal["stub", "ditto_batch", "ditto_live", "ditto_realtime", "musetalk_live"]
    ditto_root: Path
    model_root: Path
    config_path: Path
    sampling_timesteps: int
    fast_sampling_timesteps: int
    warm_media_path: bool
    profile_first_turn: bool
    musetalk_root: Path
    musetalk_model_root: Path
    musetalk_batch_size: int
    liveportrait_root: Path
    liveportrait_model_root: Path
    liveportrait_motion_frames: int
    shared_token: str | None = None

    @classmethod
    def from_env(cls) -> "WorkerConfig":
        mode = os.getenv("AVATAR_RENDER_MODE", "stub").lower()
        if mode not in {"stub", "ditto_batch", "ditto_live", "ditto_realtime", "musetalk_live"}:
            raise ValueError("AVATAR_RENDER_MODE must be stub, ditto_batch, ditto_live, ditto_realtime, or musetalk_live")
        # Ditto's public default is aimed at offline quality.  Four steps is
        # our explicit conversational preset: it materially reduces the
        # first-audio-frame wait while retaining enough denoising for the
        # small, front-facing live-avatar plane.  Deployments can raise this
        # independently for a quality tier.
        sampling_timesteps = int(os.getenv("DITTO_SAMPLING_TIMESTEPS", "4"))
        if not 1 <= sampling_timesteps <= 50:
            raise ValueError("DITTO_SAMPLING_TIMESTEPS must be between 1 and 50")
        fast_sampling_timesteps = int(os.getenv("DITTO_FAST_SAMPLING_TIMESTEPS", "2"))
        if not 1 <= fast_sampling_timesteps < sampling_timesteps:
            raise ValueError("DITTO_FAST_SAMPLING_TIMESTEPS must be at least 1 and lower than DITTO_SAMPLING_TIMESTEPS")
        return cls(
            data_root=Path(os.getenv("AVATAR_DATA_ROOT", "/data")).resolve(),
            mode=mode,
            ditto_root=Path(os.getenv("DITTO_ROOT", "/opt/ditto")).resolve(),
            model_root=Path(os.getenv("DITTO_MODEL_ROOT", "/models/ditto/ditto_pytorch")).resolve(),
            config_path=Path(os.getenv("DITTO_CONFIG", "/models/ditto/ditto_cfg/v0.4_hubert_cfg_pytorch.pkl")).resolve(),
            sampling_timesteps=sampling_timesteps,
            fast_sampling_timesteps=fast_sampling_timesteps,
            warm_media_path=os.getenv("DITTO_WARM_MEDIA_PATH", "false").strip().lower() in {"1", "true", "yes"},
            profile_first_turn=os.getenv("DITTO_PROFILE_FIRST_TURN", "false").strip().lower() in {"1", "true", "yes"},
            musetalk_root=Path(os.getenv("MUSETALK_ROOT", "/opt/musetalk")).resolve(),
            musetalk_model_root=Path(os.getenv("MUSETALK_MODEL_ROOT", "/models/musetalk")).resolve(),
            musetalk_batch_size=max(1, int(os.getenv("MUSETALK_BATCH_SIZE", "8"))),
            liveportrait_root=Path(os.getenv("LIVEPORTRAIT_ROOT", "/opt/liveportrait")).resolve(),
            liveportrait_model_root=Path(os.getenv("LIVEPORTRAIT_MODEL_ROOT", "/models/liveportrait")).resolve(),
            liveportrait_motion_frames=max(12, min(150, int(os.getenv("LIVEPORTRAIT_MOTION_FRAMES", "50")))),
            shared_token=os.getenv("WORKER_SHARED_TOKEN") or None,
        )


class CacheStore:
    def __init__(self, root: Path):
        self.root = root

    def setup(self) -> None:
        self.root.mkdir(parents=True, exist_ok=True)

    def save(self, avatar_id: str, body: dict) -> None:
        self._path(avatar_id).write_text(json.dumps(body, ensure_ascii=False), encoding="utf-8")

    def get(self, avatar_id: str) -> dict:
        path = self._path(avatar_id)
        if not path.is_file():
            raise KeyError(avatar_id)
        return json.loads(path.read_text(encoding="utf-8"))

    def delete(self, avatar_id: str) -> None:
        self._path(avatar_id).unlink(missing_ok=True)

    def _path(self, avatar_id: str) -> Path:
        safe = hashlib.sha256(avatar_id.encode()).hexdigest()
        return self.root / f"{safe}.json"


class DittoBatchRuntime:
    """Safe subprocess adapter for upstream Ditto batch inference.

    `stream_pipeline_online.StreamSDK` is the correct primitive for the
    production media path. This validation renderer uses the official CLI so
    it stays reliable while the LiveKit frame publisher is integrated.
    """

    def __init__(self, config: WorkerConfig):
        self.config = config
        self.processes: dict[str, asyncio.subprocess.Process] = {}

    async def synthesize(self, text: str, output: Path) -> Path:
        """Create a local WAV without an account or a cloud TTS dependency.

        eSpeak NG is the functional Korean default for this GPU POC. Replace
        it with the CosyVoice service before public product deployment.
        """
        process = await asyncio.create_subprocess_exec(
            "espeak-ng", "-v", "ko", "-s", "165", "-w", str(output), text,
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
        )
        _, stderr = await process.communicate()
        if process.returncode != 0 or not output.is_file() or output.stat().st_size < 128:
            detail = stderr.decode("utf-8", errors="replace")[-500:]
            raise HTTPException(status_code=502, detail=f"Local TTS failed: {detail or 'no audio output'}")
        return output

    async def render(self, body: RenderIn, source: Path, output: Path) -> None:
        audio = safe_data_path(self.config.data_root, body.audio_path) if body.audio_path else output.with_suffix(".wav")
        if not body.audio_path:
            await self.synthesize(body.text, audio)
        if not audio.is_file() or audio.suffix.lower() not in {".wav", ".flac", ".mp3"}:
            raise HTTPException(status_code=422, detail="audio_path must be a readable WAV/FLAC/MP3 inside AVATAR_DATA_ROOT")
        inference = self.config.ditto_root / "inference.py"
        if not inference.is_file() or not self.config.model_root.is_dir() or not self.config.config_path.is_file():
            raise HTTPException(status_code=503, detail="Ditto source or checkpoint mount is incomplete; see workers/avatar/README.md")
        command = [
            sys.executable,
            str(inference),
            "--data_root", str(self.config.model_root),
            "--cfg_pkl", str(self.config.config_path),
            "--audio_path", str(audio),
            "--source_path", str(source),
            "--output_path", str(output),
        ]
        process = await asyncio.create_subprocess_exec(
            *command,
            cwd=str(self.config.ditto_root),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        key = body.session_id or body.turn_id
        self.processes[key] = process
        _, stderr = await process.communicate()
        self.processes.pop(key, None)
        if process.returncode != 0 or not output.is_file():
            detail = stderr.decode("utf-8", errors="replace")[-1_000:]
            raise HTTPException(status_code=502, detail=f"Ditto inference failed: {detail or 'no output'}")

    async def cancel(self, session_id: str) -> None:
        process = self.processes.get(session_id)
        if process and process.returncode is None:
            process.terminate()
            try:
                await asyncio.wait_for(process.wait(), timeout=1.5)
            except TimeoutError:
                process.kill()


class MjpegFrameSink:
    """Thread-safe bridge from Ditto's online writer to an HTTP MJPEG stream."""

    def __init__(self, loop: asyncio.AbstractEventLoop, frames: asyncio.Queue[bytes], expected_frames: int | None = None, packet_sink=None, playback_started: asyncio.Event | None = None, skip_initial_frames: int = 0, pace_output: bool = True):
        self.loop = loop
        self.frames = frames
        # Ditto's online pipeline needs causal context and may flush additional
        # motion after the supplied waveform.  Media playback, however, must
        # have exactly the same duration as the WAV served to the browser.
        self.expected_frames = expected_frames
        self.skip_initial_frames = skip_initial_frames
        self.pace_output = pace_output
        self.packet_sink = packet_sink
        self.playback_started = playback_started
        self.started_at = time.monotonic()
        self.first_frame_at: float | None = None
        self.frame_count = 0
        self.source_frame_count = 0
        self.dropped_preroll_frames = 0
        self.dropped_tail_frames = 0
        self.next_emit_at = self.started_at

    def __call__(self, frame_rgb: np.ndarray, fmt: str = "rgb") -> None:
        self.source_frame_count += 1
        if self.source_frame_count <= self.skip_initial_frames:
            self.dropped_preroll_frames += 1
            return
        if self.expected_frames is not None and self.frame_count >= self.expected_frames:
            self.dropped_tail_frames += 1
            return
        # Live Ditto emits any generated burst immediately; the browser owns
        # the 25-fps playout clock and absorbs GPU jitter in its buffer.
        if self.pace_output:
            now = time.monotonic()
            if self.next_emit_at > now:
                time.sleep(self.next_emit_at - now)
            self.next_emit_at = max(self.next_emit_at, time.monotonic()) + 1 / 25
        if self.first_frame_at is None:
            self.first_frame_at = time.monotonic()
            if self.playback_started is not None:
                self.loop.call_soon_threadsafe(self.playback_started.set)
        self.frame_count += 1
        frame_bgr = cv2.cvtColor(frame_rgb, cv2.COLOR_RGB2BGR) if fmt == "rgb" else frame_rgb
        ok, encoded = cv2.imencode(".jpg", frame_bgr, [cv2.IMWRITE_JPEG_QUALITY, 86])
        if ok:
            frame = encoded.tobytes()
            pts_ms = (self.frame_count - 1) * 40
            self.loop.call_soon_threadsafe(self._replace_latest, frame)
            if self.packet_sink is not None:
                self.loop.call_soon_threadsafe(self.packet_sink, "video", pts_ms, frame)

    def _replace_latest(self, frame: bytes) -> None:
        # Live media must prefer the newest frame rather than accumulating lag.
        with contextlib.suppress(asyncio.QueueEmpty):
            self.frames.get_nowait()
        with contextlib.suppress(asyncio.QueueFull):
            self.frames.put_nowait(frame)

    def close(self) -> None:
        # Completion is observed from the render task. Do not put an end
        # sentinel into the latest-frame queue: a late browser subscriber
        # would otherwise receive only that sentinel and render a blank stage.
        return None


class DiscardFrameSink:
    """Warm Ditto's GPU path without retaining or encoding synthetic frames."""

    def __call__(self, frame_rgb: np.ndarray, fmt: str = "rgb") -> None:
        return None

    def close(self) -> None:
        return None


class IdleJpegFrameSink:
    """Persist idle frames using the exact JPEG codec used by live Ditto."""

    def __init__(self, output_dir: Path, expected_frames: int, skip_initial_frames: int = 0) -> None:
        self.output_dir = output_dir
        self.expected_frames = expected_frames
        self.skip_initial_frames = skip_initial_frames
        self.source_frame_count = 0
        self.frame_count = 0

    def __call__(self, frame_rgb: np.ndarray, fmt: str = "rgb") -> None:
        self.source_frame_count += 1
        if self.source_frame_count <= self.skip_initial_frames or self.frame_count >= self.expected_frames:
            return
        frame_bgr = cv2.cvtColor(frame_rgb, cv2.COLOR_RGB2BGR) if fmt == "rgb" else frame_rgb
        ok, encoded = cv2.imencode(".jpg", frame_bgr, [cv2.IMWRITE_JPEG_QUALITY, 86])
        if not ok:
            raise RuntimeError("Could not encode idle JPEG frame")
        (self.output_dir / f"{self.frame_count:04d}.jpg").write_bytes(encoded.tobytes())
        self.frame_count += 1

    def close(self) -> None:
        if self.frame_count != self.expected_frames:
            raise RuntimeError(
                f"Idle Ditto render was incomplete ({self.frame_count}/{self.expected_frames} frames)"
            )


@dataclass
class LiveTurn:
    frames: asyncio.Queue[bytes]
    audio: Path
    task: asyncio.Task[None]
    packets: asyncio.Queue[tuple[str, int, bytes]] | None = None
    websocket_connected: asyncio.Event | None = None
    playback_started: asyncio.Event | None = None
    video_pts: asyncio.Queue[int] | None = None
    controls: LiveControlState | None = None
    control_events: asyncio.Queue[dict] | None = None
    calibration: Calibration | None = None


class DittoLiveRuntime:
    """Persistent online Ditto runtime.

    Models are loaded once per worker and each approved avatar is registered
    once at preparation time. A turn produces JPEG frames directly; it never
    waits for FFmpeg to encode a complete MP4.
    """

    def __init__(self, config: WorkerConfig):
        self.config = config
        self.sdk = None
        self.head_masks: dict[str, np.ndarray] = {}
        self.avatar_sources: dict[str, object] = {}
        self.calibrations: dict[str, Calibration] = {}
        self.source_digests: dict[str, bytes] = {}
        self.warmed_avatars: set[str] = set()
        self.turns: dict[str, LiveTurn] = {}
        self.lock = asyncio.Lock()

    def _load_sdk(self):
        if self.sdk is None:
            sys.path.insert(0, str(self.config.ditto_root))
            from stream_pipeline_online import StreamSDK
            self.sdk = StreamSDK(str(self.config.config_path), str(self.config.model_root))
            self.putback = self.sdk.putback
            self.native_putback_mask = self.putback.mask_ori_float
            self.sdk.motion_stitch = BlinkAwareMotionStitch(self.sdk.motion_stitch, rest_mouth_gain=REST_MOUTH_GAIN)
        return self.sdk

    def _register_avatar(self, avatar_id: str, source: Path) -> None:
        digest = hashlib.sha256(source.read_bytes()).digest()
        if avatar_id in self.avatar_sources and self.source_digests.get(avatar_id) == digest:
            return
        sdk = self._load_sdk()
        # This is exactly the source-registration portion of StreamSDK.setup.
        source_info = sdk.avatar_registrar(
            str(source), max_dim=1920, n_frames=-1,
            crop_scale=2.3, crop_vx_ratio=0, crop_vy_ratio=-0.125,
            crop_flag_do_rot=True,
        )
        if len(source_info["x_s_info_lst"]) > 1:
            from core.atomic_components.avatar_registrar import smooth_x_s_info_lst
            source_info["x_s_info_lst"] = smooth_x_s_info_lst(source_info["x_s_info_lst"], smo_k=13)
        if avatar_id in self.source_digests and self.source_digests[avatar_id] != digest:
            self.discard_idle(avatar_id)
        if avatar_id == "demo-seoyeon" and source_info["is_image_flag"]:
            self.head_masks[avatar_id] = registered_head_mask(
                self.native_putback_mask, source_info["img_rgb_lst"][0], source_info["M_c2o_lst"][0],
                sdk.avatar_registrar.source2info.landmark478,
            )
        else:
            self.head_masks.pop(avatar_id, None)
        self.avatar_sources[avatar_id] = source_info
        self.source_digests[avatar_id] = digest
        self.warmed_avatars.discard(avatar_id)
        self.calibrations.pop(avatar_id, None)

    def discard_idle(self, avatar_id: str):
        for variant in range(6):
            for cog in (False, True):
                directory = self.idle_path(avatar_id, variant, cog)
                if directory.is_dir():
                    shutil.rmtree(directory)

    def calibration(self, avatar_id: str) -> Calibration:
        # Caller holds the SDK lock. All probes finish before setting up a stream.
        from .paired_clip import target
        if avatar_id not in self.calibrations:
            sdk, source = self._load_sdk(), self._source_for_render(avatar_id)
            def probe(row, profile):
                return render_rig(sdk, source, rig_controls(target(row), profile))
            try:
                self.calibrations[avatar_id] = calibrate(probe)
            except (ValueError, FileNotFoundError, np.linalg.LinAlgError) as exc:
                raise HTTPException(422, "Unable to calibrate portrait") from exc
        return self.calibrations[avatar_id]

    def _preview_blocking(self, avatar_id: str, source: Path, target: RigFrame) -> bytes:
        self._register_avatar(avatar_id, source)
        profile = self.calibration(avatar_id) if target.cog else None
        rgb = render_rig(self._load_sdk(), self._source_for_render(avatar_id), rig_controls(target, profile))
        ok, jpg = cv2.imencode('.jpg', cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR), [cv2.IMWRITE_JPEG_QUALITY, 96])
        if not ok:
            raise RuntimeError('Cannot encode rig preview')
        return jpg.tobytes()

    async def preview(self, avatar_id: str, source: Path, target: RigFrame) -> bytes:
        if self.lock.locked():
            raise HTTPException(409, 'Ditto GPU busy')
        async with self.lock:
            return await self._locked_call(self._preview_blocking, avatar_id, source, target)

    @staticmethod
    async def _locked_call(func, *args):
        # The shared TensorRT buffers remain in use after client disconnect.
        task = asyncio.create_task(asyncio.to_thread(func, *args))
        try:
            return await asyncio.shield(task)
        except asyncio.CancelledError:
            await task
            raise

    def _source_for_render(self, avatar_id: str):
        # The runtime lock serializes setup/render across avatars. Always restore
        # the native matte when switching to an avatar without a registered one.
        self.putback.mask_ori_float = self.head_masks.get(avatar_id, self.native_putback_mask)
        # The shared SDK also carries a contour correction for the older
        # portraits. The new Sera has closed lips at rest without that bias.
        if self.sdk is not None:
            self.sdk.motion_stitch.rest_mouth_gain = 0. if avatar_id in self.head_masks else REST_MOUTH_GAIN
        return self.avatar_sources[avatar_id]

    def _warm_avatar(self, avatar_id: str, loop: asyncio.AbstractEventLoop) -> None:
        """Move lazy CUDA/ONNX/PyTorch work out of the first spoken turn.

        Ditto creates its per-turn workers lazily.  Without this small silent
        pass, the first conversational turn pays for allocator setup, kernel
        selection and the first Audio2Motion execution before it can emit a
        frame. Avatar preparation already runs before the avatar is marked
        ready, so this is the right place to pay that one-time cost.

        ``DITTO_WARM_MEDIA_PATH=true`` enables an extended experiment that
        also primes color conversion, JPEG encoding, and the event-loop packet
        callback. It remains opt-in because the first experiment did not lower
        Ditto's intrinsic first-frame inference time enough to justify adding
        this work to every session preparation by default.
        """
        if avatar_id in self.warmed_avatars:
            return
        sdk = self._load_sdk()
        chunksize = DITTO_CHUNKSIZE
        window_samples = int(sum(chunksize) * 0.04 * 16000) + 80
        started = time.monotonic()
        warm_plan = MotionPlan()
        if self.config.warm_media_path:
            frames: asyncio.Queue[bytes] = asyncio.Queue(maxsize=1)
            # One emitted frame is enough to warm the visible delivery path.
            # The bounded queue and no-op packet consumer retain no media and
            # never expose this silent dry-run to a browser.
            sink: MjpegFrameSink | DiscardFrameSink = MjpegFrameSink(
                loop,
                frames,
                expected_frames=1,
                packet_sink=lambda _kind, _pts, _payload: None,
                skip_initial_frames=DITTO_PREROLL_FRAMES,
                pace_output=False,
            )
            warm_frames = DITTO_PREROLL_FRAMES + 12
            ctrl_info = build_ditto_ctrl_info(warm_plan, warm_frames, frame_offset=DITTO_PREROLL_FRAMES)
            warm_windows = 6
        else:
            sink = DiscardFrameSink()
            warm_frames = 10
            ctrl_info = {}
            warm_windows = 2
        sdk.setup(
            "", "", frame_sink=sink, source_info=self._source_for_render(avatar_id), online_mode=True,
            sampling_timesteps=self.config.sampling_timesteps,
            emo=build_ditto_emotion_condition(warm_plan, warm_frames + DITTO_PREROLL_FRAMES), ctrl_info=ctrl_info,
        )
        try:
            sdk.setup_Nd(warm_frames, ctrl_info=ctrl_info)
            silence = np.zeros((window_samples,), dtype=np.float32)
            for _ in range(warm_windows):
                sdk.run_chunk(silence, chunksize)
                if self.config.warm_media_path and isinstance(sink, MjpegFrameSink) and sink.frame_count:
                    break
        finally:
            sdk.close()
            sink.close()
        self.warmed_avatars.add(avatar_id)
        print(
            "Ditto avatar warm-up: " + json.dumps({
                "avatar_id": avatar_id,
                "elapsed_ms": round((time.monotonic() - started) * 1000, 1),
                "media_path_enabled": self.config.warm_media_path,
                "source_frames": sink.source_frame_count if isinstance(sink, MjpegFrameSink) else 0,
                "jpeg_frames": sink.frame_count if isinstance(sink, MjpegFrameSink) else 0,
                "packet_callback_warmed": isinstance(sink, MjpegFrameSink) and sink.frame_count > 0,
            }, ensure_ascii=False, sort_keys=True),
            flush=True,
        )

    async def prepare(self, avatar_id: str, source: Path) -> None:
        async with self.lock:
            await self._locked_call(self._register_avatar, avatar_id, source)
            await self._locked_call(self._warm_avatar, avatar_id, asyncio.get_running_loop())
            if self.config.warm_media_path:
                # Deliver the callback scheduled by MjpegFrameSink before a
                # turn may reuse this prepared avatar.
                await asyncio.sleep(0)

    def idle_path(self, avatar_id: str, variant: int, cog: bool = False) -> Path:
        safe_avatar = hashlib.sha256(avatar_id.encode("utf-8")).hexdigest()[:24]
        version = str(IDLE_ASSET_VERSION) + ("-"+COG_VERSION if cog else "")
        return self.config.data_root / "idle" / f"{safe_avatar}-r{version}-v{variant}"

    async def prepare_idle(self, avatar_id: str, source: Path, variants: int = 6, cog: bool = False) -> list[Path]:
        """Generate immutable, full-frame idle variants once per avatar."""
        await self.prepare(avatar_id, source)
        async with self.lock:
            profile = await self._locked_call(self.calibration, avatar_id) if cog else None
            outputs: list[Path] = []
            digest = self.source_digests[avatar_id].hex()
            for variant in range(variants):
                output = self.idle_path(avatar_id, variant, cog)
                count = idle_frame_count(variant)
                manifest = output / "motion-policy.json"
                metadata = {
                    **idle_variant_policy(variant, count, IDLE_FPS), "cache_revision": IDLE_ASSET_VERSION,
                    "avatar_id": avatar_id, "source_sha256": digest, "renderer": self.config.config_path.name,
                    "sampling_timesteps": self.config.sampling_timesteps, "registered_head_mask": avatar_id in self.head_masks,
                }
                metadata["calibration"] = COG_VERSION if cog else None
                if (output / f"{count-1:04d}.jpg").is_file() and manifest.is_file():
                    try:
                        if json.loads(manifest.read_text(encoding="utf-8")) == metadata:
                            outputs.append(output)
                            continue
                    except (ValueError, OSError):
                        pass
                output.mkdir(parents=True, exist_ok=True)
                await self._locked_call(self._generate_idle_blocking, avatar_id, variant, output, profile)
                manifest.write_text(json.dumps(metadata), encoding="utf-8")
                outputs.append(output)
            return outputs

    def _generate_idle_blocking(self, avatar_id: str, variant: int, output: Path, profile: Calibration | None = None) -> None:
        started = time.monotonic()
        sdk = self._load_sdk()
        frame_count = idle_frame_count(variant)
        sink = IdleJpegFrameSink(output, expected_frames=frame_count, skip_initial_frames=DITTO_PREROLL_FRAMES)
        ctrl_info = build_idle_ctrl_info(variant, frame_count, frame_offset=DITTO_PREROLL_FRAMES, profile=profile)
        blink_open_frames = idle_blink_open_frames(variant)
        anchored = avatar_id in self.head_masks
        idle_blinks = blink_track(frame_count, speaking=False, rng=np.random.default_rng(672+variant),
                                  quiet=anchored and variant in (0, 1))
        for i, closure in enumerate(idle_blinks):
            control = ctrl_info[i+DITTO_PREROLL_FRAMES]
            control['closure'] = float(closure)
            if anchored:
                apply_sera_idle(control, i, variant, profile)
            if profile:
                control['independent_gaze'] = True
                profile.adjust(control)
        # An exact all-zero waveform is discarded by Ditto's streaming HuBERT
        # frontend and never reaches the motion pipeline. A very-low-energy,
        # deterministic breath signal keeps the model clock running without
        # producing visible speech articulation.
        sample_count = frame_count * 640
        sample_clock = np.arange(sample_count, dtype=np.float32) / 16_000.0
        rng = np.random.default_rng(10_000 + variant)
        breath = (
            0.0009 * np.sin(2 * np.pi * (0.14 + variant * 0.015) * sample_clock)
            + 0.00025 * rng.standard_normal(sample_count, dtype=np.float32)
        )
        silence = breath.astype(np.float32, copy=False)
        try:
            sdk.setup(
                "", "", frame_sink=sink, source_info=self._source_for_render(avatar_id), online_mode=True,
                sampling_timesteps=self.config.sampling_timesteps, drive_eye=True,
                # The synthetic breath is a clock, not an acoustic performance.
                # Preserve Sera's rest mouth. Offsets and blinks follow mixing.
                use_d_keys=() if anchored else None,
                delta_eye_open_n=blink_open_frames,
                emo=build_ditto_emotion_condition(MotionPlan(expression="neutral", intensity=0), frame_count + DITTO_PREROLL_FRAMES), ctrl_info=ctrl_info,
            )
            sdk.setup_Nd(frame_count, ctrl_info=ctrl_info)
            chunksize = DITTO_CHUNKSIZE
            window_samples = int(sum(chunksize) * 0.04 * 16000) + 80
            stride_samples = chunksize[1] * 640
            padded = np.concatenate([np.zeros((chunksize[0] * 640,), dtype=np.float32), silence])
            for start in range(0, len(padded), stride_samples):
                chunk = padded[start:start + window_samples]
                if len(chunk) < window_samples:
                    chunk = np.pad(chunk, (0, window_samples - len(chunk)))
                sdk.run_chunk(chunk, chunksize)
        finally:
            sdk.close()
            sink.close()
        print(
            "Ditto idle loop generated: "
            + json.dumps(
                {
                    "avatar_id": avatar_id,
                    "variant": variant,
                    "frames": sink.frame_count,
                    "blink_open_frames": blink_open_frames,
                    "blink_count": int(np.count_nonzero(idle_blinks == 1)),
                    "elapsed_ms": round((time.monotonic() - started) * 1000, 1),
                },
                ensure_ascii=False,
                sort_keys=True,
            ),
            flush=True,
        )

    async def synthesize(self, text: str, output: Path) -> Path:
        process = await asyncio.create_subprocess_exec(
            "espeak-ng", "-v", "ko", "-s", "165", "-w", str(output), text,
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
        )
        _, stderr = await process.communicate()
        if process.returncode != 0 or not output.is_file():
            raise HTTPException(status_code=502, detail=f"Local TTS failed: {stderr.decode(errors='replace')[-300:]}")
        return output

    async def start(self, body: RenderIn, source: Path, audio_dir: Path) -> tuple[str, str]:
        await self.prepare(body.avatar_id, source)
        audio = audio_dir / f"{body.turn_id}-{uuid.uuid4().hex[:8]}.wav"
        await self.synthesize(body.text, audio)
        frames: asyncio.Queue[bytes] = asyncio.Queue(maxsize=1)
        packets: asyncio.Queue[tuple[str, int, bytes]] = asyncio.Queue(maxsize=1024)
        video_pts: asyncio.Queue[int] = asyncio.Queue(maxsize=1024)
        websocket_connected = asyncio.Event()
        playback_started = asyncio.Event()
        # Construct the turn before its task runs so the WebSocket route can
        # attach immediately after the render REST response.
        placeholder = asyncio.create_task(asyncio.sleep(0), name=f"ditto-live-placeholder-{body.turn_id}")
        turn = LiveTurn(
            frames=frames, audio=audio, task=placeholder, packets=packets,
            websocket_connected=websocket_connected, playback_started=playback_started, video_pts=video_pts,
        )
        task = asyncio.create_task(self._run(body, audio, turn), name=f"ditto-live-{body.turn_id}")
        turn.task = task
        self.turns[body.turn_id] = turn
        task.add_done_callback(self._report_task_error)
        # `/avatar-stream/` is a websocket-only nginx route directly to this
        # private worker. Audio PCM and JPEG frames share PTS=0 in one socket.
        return f"/avatar-stream/v1/live/{body.turn_id}", f"/v1/assets/audio/{audio.name}"

    @staticmethod
    def _report_task_error(task: asyncio.Task[None]) -> None:
        if task.cancelled():
            return
        error = task.exception()
        if error is not None:
            print("Ditto live turn failed:", repr(error), flush=True)
            traceback.print_exception(error)

    async def _run(self, body: RenderIn, audio: Path, turn: LiveTurn) -> None:
        # The browser opens the socket immediately after REST returns. Waiting
        # briefly prevents the first video/audio packets from being produced
        # before it has a consumer; legacy MJPEG requests still work after the
        # timeout, but do not activate PCM streaming.
        assert turn.websocket_connected is not None and turn.playback_started is not None and turn.packets is not None and turn.video_pts is not None
        with contextlib.suppress(TimeoutError):
            await asyncio.wait_for(turn.websocket_connected.wait(), timeout=2.0)

        def packet_sink(kind: str, pts_ms: int, payload: bytes) -> None:
            if not turn.websocket_connected.is_set():
                return
            with contextlib.suppress(asyncio.QueueFull):
                turn.packets.put_nowait((kind, pts_ms, payload))
            if kind == "video":
                # Audio is allowed to advance only after its matching visual
                # timestamp has actually left Ditto's renderer. This converts
                # transient GPU frame stalls into backpressure, never A/V drift.
                with contextlib.suppress(asyncio.QueueFull):
                    turn.video_pts.put_nowait(pts_ms)

        audio_task = asyncio.create_task(self._pump_pcm(audio, turn), name=f"ditto-audio-{body.turn_id}") if turn.websocket_connected.is_set() else None
        async with self.lock:
            loop = asyncio.get_running_loop()
            # The browser receives the original WAV. Use its wall-clock
            # duration, rather than the internal 16 kHz resampled array, as
            # the authoritative 25-fps video duration.
            with wave.open(str(audio), "rb") as wav:
                expected_frames = max(1, int(np.ceil(wav.getnframes() / wav.getframerate() * 25)))
            sink = MjpegFrameSink(
                loop, turn.frames, expected_frames=expected_frames,
                packet_sink=packet_sink, playback_started=turn.playback_started,
                skip_initial_frames=DITTO_PREROLL_FRAMES, pace_output=False,
            )
            try:
                await asyncio.to_thread(self._run_blocking, body, audio, sink)
            finally:
                sink.close()
                first = None if sink.first_frame_at is None else round(sink.first_frame_at - sink.started_at, 3)
                print(
                    f"Ditto live turn metrics: first_frame_s={first} frames={sink.frame_count} "
                    f"expected_frames={expected_frames} dropped_preroll_frames={sink.dropped_preroll_frames} "
                    f"dropped_tail_frames={sink.dropped_tail_frames}",
                    flush=True,
                )
        if audio_task is not None:
            await audio_task
        if turn.websocket_connected.is_set():
            await turn.packets.put(("end", 0, b""))

    async def _pump_pcm(self, audio: Path, turn: LiveTurn) -> None:
        """Send fixed 40 ms PCM packets using the same PTS as Ditto frames."""
        assert turn.packets is not None and turn.playback_started is not None and turn.video_pts is not None
        with wave.open(str(audio), "rb") as wav:
            raw = wav.readframes(wav.getnframes())
            channels, width, sample_rate = wav.getnchannels(), wav.getsampwidth(), wav.getframerate()
        if channels == 1 and width == 2 and sample_rate == 16000:
            samples = np.frombuffer(raw, dtype=np.int16)
        else:
            import librosa
            normalized, _ = librosa.load(str(audio), sr=16000, mono=True)
            samples = np.clip(normalized * 32767.0, -32768, 32767).astype(np.int16)
        await turn.playback_started.wait()
        chunk_samples = 640  # 40 ms at 16 kHz = one 25 fps video tick
        for start in range(0, len(samples), chunk_samples):
            pts_ms = start * 1000 // 16000
            while True:
                video_pts = await turn.video_pts.get()
                if video_pts >= pts_ms:
                    break
            await turn.packets.put(("audio", pts_ms, samples[start:start + chunk_samples].tobytes()))

    def _run_blocking(self, body: RenderIn, audio: Path, sink: MjpegFrameSink) -> None:
        sdk = self._load_sdk()
        with wave.open(str(audio), "rb") as wav:
            raw = wav.readframes(wav.getnframes())
            channels, width, sample_rate = wav.getnchannels(), wav.getsampwidth(), wav.getframerate()
        if channels == 1 and width == 2 and sample_rate == 16000:
            samples = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
        else:
            # eSpeak defaults to 22.05 kHz. Ditto's HuBERT streaming frontend
            # is fixed at 16 kHz, so normalize the short local TTS clip here.
            import librosa
            samples, _ = librosa.load(str(audio), sr=16000, mono=True)
        # Online mode consumes 0.405 s (6,480 samples) chunks. setup_Nd lets
        # the eye/motion controls know the intended length before frames flow.
        frame_count = max(1, int(np.ceil(len(samples) / 640)))
        motion_plan = body.motion_plan or MotionPlan()
        # Keep the controls on the same source-frame clock as Ditto, then
        # shift user-visible timed gestures past the causal preroll too.
        ctrl_info = build_ditto_ctrl_info(
            motion_plan, frame_count, frame_offset=DITTO_PREROLL_FRAMES,
        )
        sdk.setup(
            "", "", frame_sink=sink, source_info=self._source_for_render(body.avatar_id), online_mode=True,
            sampling_timesteps=self.config.sampling_timesteps,
            emo=build_ditto_emotion_condition(motion_plan, frame_count + DITTO_PREROLL_FRAMES),
            ctrl_info=ctrl_info,
        )
        # `setup_Nd` is the requested speech length. StreamSDK itself emits
        # the causal overlap in addition to this length; the frame sink trims
        # that overlap, so extending N_d here would make the turn overrun.
        sdk.setup_Nd(frame_count, ctrl_info=ctrl_info)
        # Match upstream inference.py exactly: the HuBERT streaming model
        # consumes a 6,480-sample context window but advances by 3,200 samples
        # (five 25-fps video frames). Advancing by a full window silently
        # drops half the audio and makes the face stop far before its TTS.
        chunksize = DITTO_CHUNKSIZE
        window_samples = int(sum(chunksize) * 0.04 * 16000) + 80  # 6480
        stride_samples = chunksize[1] * 640  # 3200 / 0.2 seconds
        # Do not append a full valid-clip of silence here. It makes the online
        # renderer generate 2.8 seconds of tail motion beyond the WAV, then
        # causes video to slow down/catch up relative to the browser audio.
        # The final padded window below is enough to flush the supplied speech.
        padded = np.concatenate([
            np.zeros((chunksize[0] * 640,), dtype=np.float32),
            samples,
        ])
        for start in range(0, len(padded), stride_samples):
            chunk = padded[start:start + window_samples]
            if len(chunk) < window_samples:
                chunk = np.pad(chunk, (0, window_samples - len(chunk)))
            sdk.run_chunk(chunk, chunksize)
        sdk.close()

    async def cancel(self, session_id: str) -> None:
        for turn_id, turn in list(self.turns.items()):
            if turn_id.startswith(session_id) or not turn.task.done():
                turn.task.cancel()

    def stream(self, turn_id: str):
        turn = self.turns.get(turn_id)
        if turn is None:
            raise KeyError(turn_id)

        async def body():
            while True:
                try:
                    frame = await asyncio.wait_for(turn.frames.get(), timeout=0.25)
                except TimeoutError:
                    if turn.task.done():
                        break
                    continue
                yield b"--frame\r\nContent-Type: image/jpeg\r\nContent-Length: " + str(len(frame)).encode() + b"\r\n\r\n" + frame + b"\r\n"
        return body()


class RealtimePcmTimeline:
    """Audio-owned PTS timeline shared by the realtime TTS and Ditto paths.

    The renderer may generate JPEGs in bursts.  This object releases 40-ms
    PCM packets only after their matching video PTS has been accepted, so a
    fast GPU burst can never leave the mouth running after the audio ends.
    """

    def __init__(self, lead_frames: int = 0, tail_frames: int = 0) -> None:
        self._samples = np.zeros((0,), dtype=np.int16)
        self._lead_frames = lead_frames
        self._tail_frames = tail_frames
        self._complete = False
        self._cancelled = False
        self._next_packet_sample = 0
        self._lock = threading.Lock()

    def append(self, samples: np.ndarray) -> None:
        if not len(samples):
            return
        with self._lock:
            if self._complete:
                raise ValueError('cannot append PCM after timeline completion')
            self._samples = np.concatenate([self._samples, samples.astype(np.int16, copy=False)])

    def finish(self) -> None:
        with self._lock:
            self._complete = True

    def frame_count(self) -> int:
        """Number of 25-fps video frames required by the registered PCM."""
        with self._lock:
            speech_frames = max(1, int(np.ceil(len(self._samples) / 640)))
            return self._lead_frames + speech_frames + self._tail_frames

    def final_timing(self) -> dict | None:
        """Exact immutable padded video endpoint, never an unfinished estimate."""
        with self._lock:
            if not self._complete or self._cancelled:
                return None
            speech_frames = max(1,int(np.ceil(len(self._samples)/640)))
            tail_start = (self._lead_frames+speech_frames)*40
            return {'type':'stream.timing','tail_start_ms':tail_start,
                    'video_end_ms':tail_start+self._tail_frames*40}

    def frame_rms(self, frame: int) -> float | None:
        """Only the current 40ms PCM window; no future accents or stale turn state."""
        start = (frame-self._lead_frames)*640
        with self._lock:
            if start < 0 or start >= len(self._samples) or self._cancelled:
                return None
            samples = self._samples[start:start+640].astype(np.float32)/32768
        return float(np.sqrt(np.mean(samples*samples)))

    def cancel(self) -> None:
        with self._lock:
            self._cancelled = True
            self._complete = True

    def boundary_weight(self, frame: int) -> float:
        """Anchor only silent lead/tail; never damp speech articulation.

        Consult the live PCM endpoint for streaming responses, not the
        provisional 750-frame control allocation.
        """
        with self._lock:
            if frame < self._lead_frames:
                t = float(np.clip(frame / max(1, self._lead_frames - 1), 0, 1))
            elif self._complete and self._tail_frames:
                speech_end = self._lead_frames + max(1, int(np.ceil(len(self._samples) / 640)))
                t = float(np.clip(1 - (frame - speech_end) / max(1, self._tail_frames - 1), 0, 1))
            else:
                t = 1.0
            return t*t*t*(10+t*(-15+6*t))

    def accepts_video(self, pts_ms: int) -> bool:
        with self._lock:
            if self._cancelled:
                return False
            if not self._complete:
                return True
            # Do not call frame_count() here: it takes the same non-reentrant
            # lock and would deadlock exactly when the closing bridge begins.
            speech_frames = max(1, int(np.ceil(len(self._samples) / 640)))
            total_frames = self._lead_frames + speech_frames + self._tail_frames
            return pts_ms < total_frames * 40

    def audio_packets_through(self, pts_ms: int) -> list[tuple[int, bytes]]:
        """Return PCM blocks that have a matching generated video frame."""
        packets: list[tuple[int, bytes]] = []
        with self._lock:
            visible_frames = max(0, (pts_ms // 40) + 1 - self._lead_frames)
            max_sample = min(len(self._samples), visible_frames * 640)
            while self._next_packet_sample < max_sample:
                start = self._next_packet_sample
                end = min(start + 640, len(self._samples))
                pts = (self._lead_frames * 640 + start) * 1000 // 16_000
                packets.append((pts, self._samples[start:end].tobytes()))
                self._next_packet_sample = end
        return packets


@dataclass
class RealtimeTurnMetrics:
    """Monotonic, worker-side timings for one Ditto Realtime turn."""

    started_at: float = field(default_factory=time.monotonic)
    marks: dict[str, float] = field(default_factory=dict)
    lock: threading.Lock = field(default_factory=threading.Lock)

    def mark(self, name: str, at: float | None = None) -> None:
        with self.lock:
            self.marks.setdefault(name, at if at is not None else time.monotonic())

    def as_milliseconds(self, **extra: int | float | None) -> dict[str, int | float | None]:
        with self.lock:
            values: dict[str, int | float | None] = {
                name: round((timestamp - self.started_at) * 1000, 1)
                for name, timestamp in self.marks.items()
            }
        return {**values, **extra}


class ObservedCallable:
    """Add a best-effort wall-clock probe around a vendor pipeline callable."""

    def __init__(self, target, stage: str, observer):
        self._target = target
        self._stage = stage
        self._observer = observer

    def __call__(self, *args, **kwargs):
        started_at = time.monotonic()
        result = self._target(*args, **kwargs)
        self._observer(self._stage, started_at, time.monotonic())
        return result

    def __getattr__(self, name: str):
        return getattr(self._target, name)


class DittoRealtimeRuntime(DittoLiveRuntime):
    """Ditto online mode fed by incremental TTS PCM instead of a complete WAV.

    This is intentionally a separate worker mode from ``ditto_live``.  The
    stable renderer remains the rollback/reference path; this runtime tests
    the production-shaped sequence: first sentence TTS → Ditto PCM chunks →
    timestamped JPEG/PCM packets.  eSpeak is retained only as an offline-free
    TTS adapter for the prototype and can be replaced with a streaming neural
    TTS service without changing the media clock.
    """

    def __init__(self, config: WorkerConfig):
        super().__init__(config)
        self._session_turns: dict[str, str] = {}
        self._timelines: dict[str, RealtimePcmTimeline] = {}
        self._profile_lock = threading.Lock()
        self._profile_first_turn_pending = config.profile_first_turn

    def _take_profile_slot(self) -> bool:
        """Enable detailed stage timing for exactly one explicitly opted-in turn."""
        with self._profile_lock:
            if not self._profile_first_turn_pending:
                return False
            self._profile_first_turn_pending = False
            return True

    def _sampling_timesteps_for(self, render_profile: str) -> int:
        return self.config.fast_sampling_timesteps if render_profile == "fast" else self.config.sampling_timesteps

    @staticmethod
    def _preroll_frames_for(render_profile: str) -> int:
        # These variants only alter which initial causal-context frames are
        # presented; they do not claim to reduce upstream model computation.
        # They are benchmark-only until first-phoneme quality and sync pass.
        return {"fast_preroll9": 9, "fast_preroll5": 5}.get(render_profile, DITTO_SPEECH_PREROLL_FRAMES)

    def _write_pipeline_profile(
        self,
        turn_id: str,
        started_at: float,
        events: list[tuple[str, float, float]],
        first_frame_at: float | None,
    ) -> None:
        """Persist a compact, semantic timing trace without retaining media."""
        by_stage: dict[str, list[tuple[float, float]]] = {}
        for stage, began, ended in events:
            by_stage.setdefault(stage, []).append((began, ended))
        stages = {
            stage: {
                "calls": len(values),
                "first_started_ms": round((values[0][0] - started_at) * 1000, 1),
                "first_finished_ms": round((values[0][1] - started_at) * 1000, 1),
                "first_duration_ms": round((values[0][1] - values[0][0]) * 1000, 1),
                "total_duration_ms": round(sum(ended - began for began, ended in values) * 1000, 1),
            }
            for stage, values in by_stage.items()
        }
        payload = {
            "turn_id": turn_id,
            "sampling_timesteps": self.config.sampling_timesteps,
            "first_frame_ms": None if first_frame_at is None else round((first_frame_at - started_at) * 1000, 1),
            "stages": stages,
            "note": "Thread wall-times overlap by design; use first_finished_ms to locate the first-frame critical path.",
        }
        output_dir = self.config.data_root / "benchmarks" / "profiles"
        output_dir.mkdir(parents=True, exist_ok=True)
        output = output_dir / f"{turn_id}-pipeline.json"
        output.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        print("Ditto realtime pipeline profile: " + json.dumps({**payload, "path": str(output)}, ensure_ascii=False, sort_keys=True), flush=True)

    @staticmethod
    def _speech_segments(text: str) -> list[str]:
        # Give the first renderer call enough phonetic context (~0.3 s) while
        # not waiting for a long answer. Korean punctuation is included.
        parts = [part.strip() for part in re.split(r"(?<=[.!?。！？])\\s+", text.strip()) if part.strip()]
        if not parts:
            return []
        segments: list[str] = []
        for part in parts:
            while len(part) > 42:
                cut = max(part.rfind(" ", 18, 42), 18)
                segments.append(part[:cut].strip())
                part = part[cut:].strip()
            if part:
                segments.append(part)
        return segments

    async def _synthesize_pcm(self, text: str, output: Path) -> np.ndarray:
        await self.synthesize(text, output)
        with wave.open(str(output), "rb") as wav:
            raw = wav.readframes(wav.getnframes())
            channels, width, sample_rate = wav.getnchannels(), wav.getsampwidth(), wav.getframerate()
        if channels == 1 and width == 2 and sample_rate == 16_000:
            return np.frombuffer(raw, dtype=np.int16).copy()
        import librosa
        normalized, _ = librosa.load(str(output), sr=16_000, mono=True)
        return np.clip(normalized * 32767.0, -32768, 32767).astype(np.int16)

    async def start(self, body: RenderIn, source: Path, audio_dir: Path) -> tuple[str, str | None]:
        # Session creation has already warmed this registration. Keep the
        # defensive prepare call for direct worker clients/restarts.
        await self.prepare(body.avatar_id, source)
        calibrated = None
        if body.motion_plan and body.motion_plan.cog:
            async with self.lock:
                calibrated = await self._locked_call(self.calibration, body.avatar_id)
        frames: asyncio.Queue[bytes] = asyncio.Queue(maxsize=1)
        packets: asyncio.Queue[tuple[str, int, bytes]] = asyncio.Queue(maxsize=1024)
        websocket_connected = asyncio.Event()
        playback_started = asyncio.Event()
        turn = LiveTurn(
            frames=frames,
            audio=audio_dir / f"{body.turn_id}.realtime.wav", calibration=calibrated,
            task=asyncio.create_task(asyncio.sleep(0), name=f"ditto-realtime-placeholder-{body.turn_id}"),
            packets=packets,
            websocket_connected=websocket_connected,
            playback_started=playback_started,
            video_pts=asyncio.Queue(maxsize=1024),
        )
        if os.getenv('DITTO_LIVE_CONTROLS','0') == '1':
            turn.control_events = asyncio.Queue(maxsize=128)
            loop = asyncio.get_running_loop()
            def applied(event):
                def enqueue():
                    with contextlib.suppress(asyncio.QueueFull):
                        turn.control_events.put_nowait(event)
                loop.call_soon_threadsafe(enqueue)
            turn.controls = LiveControlState(lambda patch: live_target_controls(body.motion_plan or MotionPlan(),patch,turn.calibration),applied)
        timeline = RealtimePcmTimeline(DITTO_TURN_LEAD_FRAMES, DITTO_TURN_TAIL_FRAMES)
        metrics = RealtimeTurnMetrics()
        task = asyncio.create_task(self._run_realtime(body, turn, timeline, metrics, audio_dir), name=f"ditto-realtime-{body.turn_id}")
        turn.task = task
        self.turns[body.turn_id] = turn
        self._timelines[body.turn_id] = timeline
        if body.session_id:
            self._session_turns[body.session_id] = body.turn_id
        task.add_done_callback(self._report_task_error)
        if turn.controls:
            task.add_done_callback(lambda _: turn.controls.close())
        return f"/avatar-stream/v1/live/{body.turn_id}", None

    async def _run_realtime(
        self, body, turn, timeline, metrics, audio_dir,
    ) -> None:
        # One SDK owns mutable TensorRT contexts. Keep the same lock used by
        # prepare/idle until the native thread has really exited, including
        # cancellation: cancelling to_thread does NOT stop the native work.
        async with self.lock:
            await self._run_realtime_exclusive(body, turn, timeline, metrics, audio_dir)

    async def _run_realtime_exclusive(
        self,
        body: RenderIn,
        turn: LiveTurn,
        timeline: RealtimePcmTimeline,
        metrics: RealtimeTurnMetrics,
        audio_dir: Path,
    ) -> None:
        assert turn.websocket_connected is not None and turn.packets is not None
        with contextlib.suppress(TimeoutError):
            await asyncio.wait_for(turn.websocket_connected.wait(), timeout=2.0)
        if not turn.websocket_connected.is_set():
            return
        metrics.mark("socket_connected")

        pcm_input: queue.Queue[np.ndarray | None] = queue.Queue()
        render_task: asyncio.Task[None] | None = None
        async def finish_audio():
            timeline.finish()
            timing = timeline.final_timing()
            if timing is not None and turn.control_events is not None:
                # Pacing limits generation lead to < the full silent tail.
                # Announce PCM-owned bounds now; binary END still means every
                # frame has been emitted, and must not start the tail blend.
                await turn.control_events.put(timing)
        try:
            # An external voice file (Marin/Reatime bridge) is authoritative:
            # Ditto and browser packets must consume exactly the same samples.
            if body.audio_path and body.audio_streaming:
                external = safe_data_path(self.config.data_root, body.audio_path)
                done = external.with_suffix(".done")
                metrics.mark("external_audio_stream_ready")
                render_task = asyncio.create_task(
                    asyncio.to_thread(self._run_realtime_sdk, asyncio.get_running_loop(), body, turn, timeline, metrics, pcm_input),
                    name=f"ditto-realtime-sdk-{body.turn_id}",
                )
                # Begin the model's motion history with neutral audio before
                # streamed speech arrives. These frames are visual lead-in,
                # not browser audio, and therefore do not add lip-sync lag.
                pcm_input.put(np.zeros((DITTO_TURN_LEAD_FRAMES * 640,), dtype=np.int16))
                offset = 0
                while True:
                    if external.is_file():
                        length = external.stat().st_size
                        readable = length - (length - offset) % 2
                        if readable > offset:
                            with external.open("rb") as stream:
                                stream.seek(offset)
                                chunk = stream.read(readable - offset)
                            pcm = np.frombuffer(chunk, dtype=np.int16).copy()
                            timeline.append(pcm)
                            pcm_input.put(pcm)
                            offset = readable
                            metrics.mark("external_audio_first_pcm")
                    if done.is_file():
                        await finish_audio()
                        pcm_input.put(np.zeros((DITTO_TURN_TAIL_FRAMES * 640,), dtype=np.int16))
                        pcm_input.put(None)
                        break
                    await asyncio.sleep(0.012)
                await asyncio.shield(render_task)
                with contextlib.suppress(FileNotFoundError):
                    external.unlink()
                with contextlib.suppress(FileNotFoundError):
                    done.unlink()
            elif body.audio_path:
                external = safe_data_path(self.config.data_root, body.audio_path)
                if not external.is_file():
                    raise RuntimeError("Realtime Ditto external audio is missing")
                metrics.mark("external_audio_ready")
                with wave.open(str(external), "rb") as wav:
                    if wav.getnchannels() != 1 or wav.getsampwidth() != 2 or wav.getframerate() != 16_000:
                        raise RuntimeError("Realtime Ditto external audio must be 16 kHz mono PCM WAV")
                    pcm = np.frombuffer(wav.readframes(wav.getnframes()), dtype=np.int16).copy()
                metrics.mark("external_audio_loaded")
            else:
                segments = self._speech_segments(body.text)
                if not segments:
                    raise RuntimeError("Realtime Ditto received no TTS text")

                # Ditto's motion planner needs the exact media duration.  The
            # former per-sentence feed used a character-count estimate, so a
            # long voice could outlast the generated motion.  Run the tiny
            # local TTS fragments concurrently, concatenate in text order,
            # then make PCM duration the sole source of truth for both tracks.
                metrics.mark("tts_started")
                synthesis_tasks = [
                asyncio.create_task(self._synthesize_pcm(segment, audio_dir / f"{body.turn_id}-{index}.wav"))
                for index, segment in enumerate(segments)
            ]
                await asyncio.wait(synthesis_tasks, return_when=asyncio.FIRST_COMPLETED)
                metrics.mark("tts_first_pcm_ready")
                pcm_parts = await asyncio.gather(*synthesis_tasks)
                metrics.mark("tts_all_pcm_ready")
                pcm = np.concatenate(pcm_parts) if len(pcm_parts) > 1 else pcm_parts[0]
            if not body.audio_streaming:
                timeline.append(pcm)
                await finish_audio()
                render_task = asyncio.create_task(
                    asyncio.to_thread(self._run_realtime_sdk, asyncio.get_running_loop(), body, turn, timeline, metrics, pcm_input),
                    name=f"ditto-realtime-sdk-{body.turn_id}",
                )
                pcm_input.put(np.zeros((DITTO_TURN_LEAD_FRAMES * 640,), dtype=np.int16))
                pcm_input.put(pcm)
                pcm_input.put(np.zeros((DITTO_TURN_TAIL_FRAMES * 640,), dtype=np.int16))
                pcm_input.put(None)
                await asyncio.shield(render_task)
            # Allow thread-safe frame callbacks to enter the asyncio queue
            # before publishing end-of-turn to the browser.
            await asyncio.sleep(0)
        except BaseException:
            pcm_input.put(None)
            if render_task is not None:
                # Drain before releasing SDK ownership; a new turn must not
                # call setup/close on contexts still used by the old thread.
                with contextlib.suppress(Exception):
                    await asyncio.shield(render_task)
            raise
        finally:
            timeline.finish()
        if turn.websocket_connected.is_set():
            await turn.packets.put(("end", 0, b""))

    async def cancel(self, session_id: str) -> None:
        turn_id = self._session_turns.pop(session_id, None)
        if turn_id is None:
            return
        timeline = self._timelines.get(turn_id)
        if timeline:
            timeline.cancel()
        turn = self.turns.get(turn_id)
        if turn and not turn.task.done():
            if turn.controls:
                turn.controls.close()
            turn.task.cancel()

    def _run_realtime_sdk(
        self,
        loop: asyncio.AbstractEventLoop,
        body: RenderIn,
        turn: LiveTurn,
        timeline: RealtimePcmTimeline,
        metrics: RealtimeTurnMetrics,
        pcm_input: queue.Queue[np.ndarray | None],
    ) -> None:
        assert turn.packets is not None and turn.playback_started is not None
        metrics.mark("renderer_thread_started")
        sdk = self._load_sdk()
        base_profile = "fast" if body.render_profile.startswith("fast") else "quality"
        sampling_timesteps = self._sampling_timesteps_for(base_profile)
        preroll_frames = self._preroll_frames_for(body.render_profile)
        profile_enabled = self._take_profile_slot()
        profile_started_at = time.monotonic()
        profile_events: list[tuple[str, float, float]] = []
        profile_events_lock = threading.Lock()

        def observe_stage(stage: str, began: float, ended: float) -> None:
            if profile_enabled:
                with profile_events_lock:
                    profile_events.append((stage, began, ended))

        def publish(kind: str, pts_ms: int, payload: bytes) -> None:
            if kind != "video" or not timeline.accepts_video(pts_ms):
                return
            with contextlib.suppress(asyncio.QueueFull):
                turn.packets.put_nowait(("video", pts_ms, payload))
            for audio_pts, audio_payload in timeline.audio_packets_through(pts_ms):
                with contextlib.suppress(asyncio.QueueFull):
                    turn.packets.put_nowait(("audio", audio_pts, audio_payload))

        # PCM duration is the clock contract.  This gives MotionStitch the
        # same endpoint as audio and clips its causal tail to that endpoint.
        # An audio stream has no final duration during setup.  Controls are
        # therefore provisioned for a bounded response; the PCM-owned timeline
        # still clips packets exactly when the producer marks completion.
        target_frames = 750 if body.audio_streaming else timeline.frame_count()
        motion_plan = body.motion_plan or MotionPlan()
        legacy_envelope = (motion_plan.temporal_policy == "sobia" and not motion_plan.expression_test
                           and motion_plan.expression_render_mode == "speech_safe")
        performance_info = {
            "policy": COMPANION_EXPRESSION_POLICY, "sobia_reference_commit": SOBIA_REFERENCE_COMMIT,
            "mode": "automatic", "style_seed_source": "turn_id",
        } if legacy_envelope else None
        ctrl_info = build_ditto_ctrl_info(motion_plan, target_frames, frame_offset=preroll_frames, hold_expression_end=True, profile=turn.calibration)
        emotion_condition = build_ditto_emotion_condition(motion_plan, target_frames + preroll_frames)
        delta_norms = [
            float(np.linalg.norm(control["delta_exp"]))
            for control in ctrl_info.values()
            if "delta_exp" in control
        ]
        peak_control = max(
            (c["delta_exp"] for c in ctrl_info.values() if "delta_exp" in c),
            key=lambda value: float(np.linalg.norm(value)),
            default=np.zeros((1, 63), dtype=np.float32),
        ).reshape(21, 3)
        ease_pose = body.avatar_id in self.head_masks or motion_plan.temporal_policy == "sera"
        dynamic_face = motion_plan.temporal_policy == "sera" and motion_plan.stance is not None and motion_plan.expression_render_mode == "speech_safe"
        affect_diagnostic = {
            "event": "ditto.affect_applied",
            "calibration": turn.calibration.summary() if turn.calibration else None,
            "turn_id": body.turn_id,
            "avatar_id": body.avatar_id,
            "expression": motion_plan.expression,
            "intensity": motion_plan.intensity,
            "expression_test": motion_plan.expression_test,
            "expression_render_mode": motion_plan.expression_render_mode,
            "temporal_policy": motion_plan.temporal_policy,
            "stance": motion_plan.stance,
            **({"companion_expression": performance_info} if performance_info else {}),
            "audio_streaming": body.audio_streaming,
            "target_frames": target_frames,
            "boundary_policy": "direct_live_handoff_v12",
            "native_driving_keys": "ditto_default",
            "pose_filter": "two_stage_042_gain_056" if ease_pose else "off",
            "rest_mouth": {"profile": REST_MOUTH_PROFILE, "gain": 0. if body.avatar_id in self.head_masks else REST_MOUTH_GAIN,
                           "stage": "post_speech_protection_and_boundary", "idle_asset_version": IDLE_ASSET_VERSION},
            "boundary_lead_frames": DITTO_TURN_LEAD_FRAMES,
            "boundary_tail_frames": DITTO_TURN_TAIL_FRAMES,
            "emotion_condition": {
                "shape": list(emotion_condition.shape),
                "weights": [round(float(value), 6) for value in emotion_condition[0]],
                "dominant_index": int(np.argmax(emotion_condition[0])),
            },
            "delta_exp": {
                "shape": [1, 63],
                "policy": "sera-11-v1" if dynamic_face else PRESET_VERSION,
                "protected_eye_points": list(PROTECTED_EYE_POINTS),
                "blink_aware_lid_points": list(LID_CONTROL_POINTS),
                "component_semantics": ("Provisional gaze only. See sera_samples for PCM-driven expression."
                                        if dynamic_face else "Raw preset and applied peak before live overrides"),
                "applied_peak_components": [
                    {"point": int(p), "axis": int(a), "offset": float(peak_control[p, a])}
                    for p, a in np.argwhere(peak_control != 0)
                ],
                "nonzero_components": [
                    {"point": int(p), "axis": int(a), "offset_at_full_manual_intensity": float(DITTO_AFFECT_DELTA_EXP[motion_plan.expression].reshape(21, 3)[p, a])}
                    for p, a in np.argwhere(DITTO_AFFECT_DELTA_EXP[motion_plan.expression].reshape(21, 3) != 0) if not dynamic_face
                ],
                "residual_gain": None if dynamic_face else affect_residual_gain(motion_plan),
                "controlled_frames": len(delta_norms),
                "first_norm": round(delta_norms[0], 8) if delta_norms else 0.0,
                "peak_norm": round(max(delta_norms), 8) if delta_norms else 0.0,
                "last_norm": round(delta_norms[-1], 8) if delta_norms else 0.0,
            },
            "head_deg": motion_plan.head.model_dump(mode="json"),
            "gaze": motion_plan.gaze.model_dump(mode="json"),
            "gaze_control": {"version": "sera-direct-v1" if motion_plan.temporal_policy == "sera" else GAZE_CONTROL_VERSION, "mode": motion_plan.gaze.mode,
                             "pupil_points": list(PUPIL_CONTROL_POINTS) if motion_plan.gaze.mode == "pupil" else [],
                             "native_pose_compensation": motion_plan.temporal_policy != "sera"},
            "applied_head_offset_ranges": {
                axis: [min(c[axis] for c in ctrl_info.values()), max(c[axis] for c in ctrl_info.values())]
                for axis in ("delta_yaw", "delta_pitch", "delta_roll")
            },
            "nod": motion_plan.nod.model_dump(mode="json") if motion_plan.nod else None,
        }
        record_ditto_affect_diagnostic(self.config.data_root, affect_diagnostic)
        print("Ditto affect applied: " + json.dumps(affect_diagnostic, ensure_ascii=False, sort_keys=True), flush=True)
        sink = MjpegFrameSink(
            loop,
            turn.frames,
            expected_frames=target_frames,
            packet_sink=publish,
            playback_started=turn.playback_started,
            skip_initial_frames=preroll_frames,
            pace_output=False,
        )
        setup_started_at = time.monotonic()
        sdk.setup(
            "", "", frame_sink=sink, source_info=self._source_for_render(body.avatar_id), online_mode=True,
            sampling_timesteps=sampling_timesteps,
            emo=emotion_condition, ctrl_info=ctrl_info,
        )
        if profile_enabled:
            profile_events.append(("turn_setup", setup_started_at, time.monotonic()))
        setup_nd_started_at = time.monotonic()
        sdk.setup_Nd(target_frames, ctrl_info=ctrl_info)
        sdk.motion_stitch.calibration = turn.calibration
        if ease_pose:
            sdk.motion_stitch.set_pose_timeline(timeline, preroll_frames)
        if turn.controls:
            sdk.motion_stitch.set_live_controls(turn.controls, preroll_frames, timeline)
        if motion_plan.temporal_policy in {"sobia", "sera"}:
            delivery = ("demo" if motion_plan.expression_test else motion_plan.stance) if dynamic_face else None
            sdk.motion_stitch.set_speech_timeline(timeline, preroll_frames, motion_plan.expression,
                                                  delivery, motion_plan.intensity,
                                                  turn_key=body.turn_id if legacy_envelope else None,
                                                  shape_expression=motion_plan.temporal_policy == "sera" or legacy_envelope)
        # Do not pull speech endpoints toward the source portrait. The browser
        # hands native moving lead/tail frames directly to the live idle stream.
        if profile_enabled:
            profile_events.append(("setup_Nd", setup_nd_started_at, time.monotonic()))
            # The upstream SDK owns its six worker-loop functions, so wrap its
            # public components after setup rather than maintaining a fork of
            # the ignored, read-only vendor checkout. Attribute forwarding
            # preserves config and helper access used by those worker loops.
            sdk.wav2feat = ObservedCallable(sdk.wav2feat, "hubert_wav2feat", observe_stage)
            sdk.audio2motion = ObservedCallable(sdk.audio2motion, "audio2motion_diffusion", observe_stage)
            sdk.motion_stitch = ObservedCallable(sdk.motion_stitch, "motion_stitch", observe_stage)
            sdk.warp_f3d = ObservedCallable(sdk.warp_f3d, "warp_f3d", observe_stage)
            sdk.decode_f3d = ObservedCallable(sdk.decode_f3d, "decode_f3d", observe_stage)
            sdk.putback = ObservedCallable(sdk.putback, "putback", observe_stage)
            sdk.writer = ObservedCallable(sdk.writer, "jpeg_and_packet", observe_stage)
        metrics.mark("ditto_setup_done")
        # Ditto consumes a 6,480-sample causal window and advances 3,200
        # samples. Keep exactly that rolling overlap across TTS fragments.
        window_samples = int(sum(DITTO_CHUNKSIZE) * .04 * 16_000) + 80
        stride_samples = DITTO_CHUNKSIZE[1] * 640
        rolling = np.zeros((DITTO_CHUNKSIZE[0] * 640,), dtype=np.float32)
        try:
            done = False
            while not done:
                item = pcm_input.get()
                if item is None:
                    done = True
                else:
                    rolling = np.concatenate([rolling, item.astype(np.float32) / 32768.0])
                while len(rolling) >= window_samples:
                    sdk.run_chunk(rolling[:window_samples], DITTO_CHUNKSIZE)
                    rolling = rolling[stride_samples:]
            if len(rolling):
                sdk.run_chunk(np.pad(rolling, (0, max(0, window_samples - len(rolling))))[:window_samples], DITTO_CHUNKSIZE)
            # The online pipeline has a short causal tail. One additional
            # silent window supplies those final closing-mouth frames; the
            # exact sink limit prevents it from lengthening the utterance.
            # Without it, the pipeline consistently ended about four frames
            # short of the PCM clock on long answers.
            if sink.frame_count < target_frames:
                sdk.run_chunk(np.zeros((window_samples,), dtype=np.float32), DITTO_CHUNKSIZE)
        finally:
            sdk.close()
            sink.close()
            if sink.first_frame_at is not None:
                metrics.mark("first_frame_ready", sink.first_frame_at)
            performance = getattr(sdk.motion_stitch, "speech_performance", None)
            record_ditto_affect_diagnostic(self.config.data_root, {
                "event": "ditto.speech_protection", "turn_id": body.turn_id,
                "policy": "sera-11-v1" if dynamic_face else PRESET_VERSION, "mode": motion_plan.expression_render_mode,
                "protected_points": list(SPEECH_CENTER_POINTS if motion_plan.expression == "happy" and motion_plan.intensity > 0 else SPEECH_LIP_POINTS) if motion_plan.expression_render_mode == "speech_safe" else [],
                "smile_corner_max_delta": SMILE_CORNER_MAX_DELTA if motion_plan.expression == "happy" and motion_plan.expression_render_mode == "speech_safe" else 0,
                **({"companion_expression": {**performance_info, "enabled": True, **performance.diagnostics()}}
                   if performance is not None and performance_info else {}),
                "live_control": turn.controls.diagnostics() if isinstance(turn.controls, LiveControlState) else {"enabled": False},
                **getattr(sdk.motion_stitch, "protection_stats", {}),
            })
            if profile_enabled:
                self._write_pipeline_profile(body.turn_id, profile_started_at, profile_events, sink.first_frame_at)
            print(
                "Ditto realtime metrics: " + json.dumps({
                    "turn_id": body.turn_id,
                    "render_profile": body.render_profile,
                    "sampling_timesteps": sampling_timesteps,
                    "preroll_skip_frames": preroll_frames,
                    **metrics.as_milliseconds(
                        target_frames=target_frames,
                        emitted_frames=sink.frame_count,
                        dropped_tail=sink.dropped_tail_frames,
                    ),
                }, ensure_ascii=False, sort_keys=True),
                flush=True,
            )

class MuseTalkLiveRuntime:
    """Persistent one-photo MuseTalk 1.5 media path.

    It shares the public media contract with Ditto so the API and browser do
    not need a renderer-specific branch.  MuseTalk receives the whole local
    TTS WAV in this POC, but model/avatar preparation is cached and output is
    delivered as soon as individual 25fps frames are decoded.
    """

    def __init__(self, config: WorkerConfig):
        self.config = config
        self.engine = None
        self.motion_engine = None
        self.turns: dict[str, LiveTurn] = {}
        self.lock = asyncio.Lock()

    def _load(self):
        if self.engine is None:
            from .musetalk_runtime import MuseTalkRuntime
            self.engine = MuseTalkRuntime(
                self.config.musetalk_root, self.config.musetalk_model_root, self.config.musetalk_batch_size
            )
        return self.engine

    def _load_motion(self):
        if self.motion_engine is None:
            from .liveportrait_runtime import LivePortraitMotionRuntime
            self.motion_engine = LivePortraitMotionRuntime(
                self.config.liveportrait_root,
                self.config.liveportrait_model_root,
                self.config.liveportrait_motion_frames,
            )
        return self.motion_engine

    async def prepare(self, avatar_id: str, source: Path) -> None:
        async with self.lock:
            base_frames = await asyncio.to_thread(self._load_motion().prepare, avatar_id, source)
            await asyncio.to_thread(self._load().prepare_frames, avatar_id, base_frames)

    async def synthesize(self, text: str, output: Path) -> Path:
        process = await asyncio.create_subprocess_exec(
            "espeak-ng", "-v", "ko", "-s", "165", "-w", str(output), text,
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
        )
        _, stderr = await process.communicate()
        if process.returncode != 0 or not output.is_file() or output.stat().st_size < 128:
            raise HTTPException(status_code=502, detail=f"Local TTS failed: {stderr.decode(errors='replace')[-300:]}")
        return output

    async def start(self, body: RenderIn, source: Path, audio_dir: Path) -> tuple[str, str]:
        await self.prepare(body.avatar_id, source)
        audio = audio_dir / f"{body.turn_id}-{uuid.uuid4().hex[:8]}.wav"
        await self.synthesize(body.text, audio)
        frames: asyncio.Queue[bytes] = asyncio.Queue(maxsize=1)
        packets: asyncio.Queue[tuple[str, int, bytes]] = asyncio.Queue(maxsize=1024)
        video_pts: asyncio.Queue[int] = asyncio.Queue(maxsize=1024)
        websocket_connected = asyncio.Event()
        playback_started = asyncio.Event()
        placeholder = asyncio.create_task(asyncio.sleep(0), name=f"musetalk-live-placeholder-{body.turn_id}")
        turn = LiveTurn(
            frames=frames, audio=audio, task=placeholder, packets=packets,
            websocket_connected=websocket_connected, playback_started=playback_started, video_pts=video_pts,
        )
        task = asyncio.create_task(self._run(body.avatar_id, body.turn_id, audio, turn), name=f"musetalk-live-{body.turn_id}")
        turn.task = task
        self.turns[body.turn_id] = turn
        task.add_done_callback(DittoLiveRuntime._report_task_error)
        # RemoteRenderer recognizes the same private socket shape as Ditto
        # and remaps it to /avatar-stream-fast/ for this worker. Audio and
        # video packets use the same 25-fps clock.
        return f"/avatar-stream/v1/live/{body.turn_id}", f"/v1/assets/audio/{audio.name}"

    async def _run(self, avatar_id: str, turn_id: str, audio: Path, turn: LiveTurn) -> None:
        assert turn.websocket_connected is not None and turn.playback_started is not None and turn.packets is not None and turn.video_pts is not None
        with contextlib.suppress(TimeoutError):
            await asyncio.wait_for(turn.websocket_connected.wait(), timeout=2.0)

        def packet_sink(kind: str, pts_ms: int, payload: bytes) -> None:
            if not turn.websocket_connected.is_set():
                return
            with contextlib.suppress(asyncio.QueueFull):
                turn.packets.put_nowait((kind, pts_ms, payload))
            if kind == "video":
                with contextlib.suppress(asyncio.QueueFull):
                    turn.video_pts.put_nowait(pts_ms)

        audio_task = asyncio.create_task(self._pump_pcm(audio, turn), name=f"musetalk-audio-{turn_id}") if turn.websocket_connected.is_set() else None
        async with self.lock:
            loop = asyncio.get_running_loop()
            with wave.open(str(audio), "rb") as wav:
                expected_frames = max(1, int(np.ceil(wav.getnframes() / wav.getframerate() * 25)))
            sink = MjpegFrameSink(
                loop, turn.frames, expected_frames=expected_frames, packet_sink=packet_sink,
                playback_started=turn.playback_started, pace_output=False,
            )
            try:
                rendered = await asyncio.to_thread(self._load().render, avatar_id, audio, sink)
                if rendered < 1:
                    raise RuntimeError("MuseTalk produced no video frames")
            finally:
                sink.close()
                first = None if sink.first_frame_at is None else round(sink.first_frame_at - sink.started_at, 3)
                print(f"MuseTalk live turn metrics: turn={turn_id} first_frame_s={first} frames={sink.frame_count}", flush=True)
        if audio_task is not None:
            await audio_task
        if turn.websocket_connected.is_set():
            await turn.packets.put(("end", 0, b""))

    async def _pump_pcm(self, audio: Path, turn: LiveTurn) -> None:
        """Release 40-ms audio blocks only once their visual PTS exists."""
        assert turn.packets is not None and turn.playback_started is not None and turn.video_pts is not None
        with wave.open(str(audio), "rb") as wav:
            raw = wav.readframes(wav.getnframes())
            channels, width, sample_rate = wav.getnchannels(), wav.getsampwidth(), wav.getframerate()
        if channels == 1 and width == 2 and sample_rate == 16000:
            samples = np.frombuffer(raw, dtype=np.int16)
        else:
            import librosa
            normalized, _ = librosa.load(str(audio), sr=16000, mono=True)
            samples = np.clip(normalized * 32767.0, -32768, 32767).astype(np.int16)
        await turn.playback_started.wait()
        for start in range(0, len(samples), 640):
            pts_ms = start * 1000 // 16000
            while True:
                video_pts = await turn.video_pts.get()
                if video_pts >= pts_ms:
                    break
            await turn.packets.put(("audio", pts_ms, samples[start:start + 640].tobytes()))

    async def cancel(self, session_id: str) -> None:
        for turn in self.turns.values():
            if not turn.task.done():
                turn.task.cancel()

    def stream(self, turn_id: str):
        turn = self.turns.get(turn_id)
        if turn is None:
            raise KeyError(turn_id)

        async def body():
            while True:
                try:
                    frame = await asyncio.wait_for(turn.frames.get(), timeout=0.25)
                except TimeoutError:
                    if turn.task.done():
                        break
                    continue
                yield b"--frame\r\nContent-Type: image/jpeg\r\nContent-Length: " + str(len(frame)).encode() + b"\r\n\r\n" + frame + b"\r\n"
        return body()


def safe_data_path(root: Path, requested: str) -> Path:
    path = Path(requested).resolve()
    try:
        path.relative_to(root)
    except ValueError as error:
        raise HTTPException(status_code=422, detail="file path must stay inside AVATAR_DATA_ROOT") from error
    return path


def create_app() -> FastAPI:
    config = WorkerConfig.from_env()
    cache = CacheStore(config.data_root / "avatar-cache")
    runtime = DittoBatchRuntime(config)
    # `ditto_live` is the stable/default reference. `ditto_realtime` keeps
    # the same image-to-motion model but receives incremental TTS PCM.
    live_runtime = DittoLiveRuntime(config) if config.mode == "ditto_live" else None
    realtime_runtime = DittoRealtimeRuntime(config) if config.mode == "ditto_realtime" else None
    idle_runtime = realtime_runtime or live_runtime
    musetalk_runtime = MuseTalkLiveRuntime(config) if config.mode == "musetalk_live" else None
    renders = config.data_root / "rendered"
    audio_assets = config.data_root / "audio"
    app = FastAPI(title="Empathic Avatar GPU Worker", version="0.1.0")

    @app.middleware("http")
    async def worker_access_gate(request: Request, call_next):
        if config.shared_token and request.url.path != "/health":
            supplied = request.headers.get("X-Worker-Token", "")
            if not secrets.compare_digest(supplied, config.shared_token):
                return Response(status_code=401, content='{"detail":"Unauthorized"}', media_type="application/json")
        return await call_next(request)

    @app.on_event("startup")
    async def startup() -> None:
        config.data_root.mkdir(parents=True, exist_ok=True)
        cache.setup()
        renders.mkdir(parents=True, exist_ok=True)
        audio_assets.mkdir(parents=True, exist_ok=True)

    @app.get("/health")
    async def health() -> dict[str, str]:
        return {"status": "ok", "mode": config.mode}

    @app.post("/v1/avatars/prepare")
    async def prepare(body: PrepareIn) -> dict[str, str]:
        source = safe_data_path(config.data_root, body.source_path)
        if not source.is_file():
            raise HTTPException(status_code=404, detail="source image does not exist in shared data volume")
        digest = hashlib.sha256(source.read_bytes()).hexdigest()
        if live_runtime:
            await live_runtime.prepare(body.avatar_id, source)
        if realtime_runtime:
            await realtime_runtime.prepare(body.avatar_id, source)
        if musetalk_runtime:
            await musetalk_runtime.prepare(body.avatar_id, source)
        renderer_name = "musetalk" if musetalk_runtime else "ditto"
        cache_ref = f"{renderer_name}:{body.avatar_id}:{body.avatar_version}:{digest[:12]}"
        cache.save(body.avatar_id, {"cache_ref": cache_ref, "source_path": str(source), "source_sha256": digest, "avatar_version": body.avatar_version, "quality": body.quality, "renderer": renderer_name})
        return {"cache_ref": cache_ref, "state": "ready"}

    @app.get("/v1/rig/poses")
    async def rig_poses():
        return POSES

    @app.post("/v1/avatars/rig")
    async def rig_preview(body: RigIn) -> Response:
        if realtime_runtime is None:
            raise HTTPException(409, 'Ditto Realtime required')
        source = safe_data_path(config.data_root, body.source_path)
        if not source.is_file():
            raise HTTPException(404, 'Missing portrait')
        jpeg = await realtime_runtime.preview(body.avatar_id, source, body.target)
        headers = {'Cache-Control':'no-store'}
        if body.target.cog:
            headers['X-Sera-Calibration'] = json.dumps(realtime_runtime.calibrations[body.avatar_id].summary())
        return Response(jpeg, media_type='image/jpeg', headers=headers)

    @app.post("/v1/avatars/idle")
    async def prepare_idle(body: IdleIn) -> dict[str, object]:
        if idle_runtime is None:
            raise HTTPException(status_code=409, detail="Idle loops require a Ditto live renderer")
        source = safe_data_path(config.data_root, body.source_path)
        if not source.is_file():
            raise HTTPException(status_code=404, detail="source image does not exist in shared data volume")
        outputs = await idle_runtime.prepare_idle(body.avatar_id, source, body.variants, body.cog)
        return {"status": "ready", "variants": len(outputs), "motion_policy": {
            "cache_revision": IDLE_ASSET_VERSION, "avatar_id": body.avatar_id,
            "variants": [json.loads((path / "motion-policy.json").read_text(encoding="utf-8")) for path in outputs],
        }}

    @app.get("/v1/assets/idle/{avatar_id}/{variant}/mjpeg")
    async def idle_asset(avatar_id: str, variant: int, cog: bool = False) -> StreamingResponse:
        if idle_runtime is None or variant < 0 or variant > 5:
            raise HTTPException(status_code=404, detail="idle loop not found")
        directory = idle_runtime.idle_path(avatar_id, variant, cog)
        count = idle_frame_count(variant)
        paths = [directory / f"{index:04d}.jpg" for index in range(count)]
        if not all(path.is_file() for path in paths):
            raise HTTPException(status_code=404, detail="idle loop not prepared")

        if variant in (0, 1):
            alternate = idle_runtime.idle_path(avatar_id, 1-variant, cog)
            paths = await asyncio.to_thread(idle_playlist, directory, variant, paths, alternate)

        async def loop_frames():
            # The live stream and idle stream now use identical OpenCV JPEG
            # encoding. This avoids the H.264 YUV/RGB tone shift at hand-off.
            # Stream one JPEG at a time. A pair of full-resolution loops can
            # otherwise retain hundreds of megabytes per connected browser.
            deadline = time.monotonic()
            while True:
                for path in paths:
                    frame = await asyncio.to_thread(path.read_bytes)
                    yield (
                        b"--frame\r\nContent-Type: image/jpeg\r\n"
                        + f"Content-Length: {len(frame)}\r\n\r\n".encode()
                        + frame
                        + b"\r\n"
                    )
                    # Do not add socket-send time to every 40 ms frame, nor
                    # burst many stale frames after a stalled connection.
                    deadline = max(deadline + 1 / IDLE_FPS, time.monotonic())
                    await asyncio.sleep(max(0, deadline - time.monotonic()))
                if variant in (3, 4, 5):
                    return  # An acoustic cue plays once, never loops after a pause.

        return StreamingResponse(
            loop_frames(),
            media_type="multipart/x-mixed-replace; boundary=frame",
            headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
        )

    @app.post("/v1/turns/render")
    async def render(body: RenderIn) -> dict:
        try:
            avatar = cache.get(body.avatar_id)
        except KeyError as error:
            raise HTTPException(status_code=404, detail="avatar must be prepared before rendering") from error
        if config.mode == "stub":
            return {"status": "media-plane-not-attached", "stream_url": None, "visemes": []}
        source = safe_data_path(config.data_root, avatar["source_path"])
        if live_runtime:
            stream_url, audio_url = await live_runtime.start(body, source, audio_assets)
            return {
                "status": "streaming-ws-ditto-controlled",
                "stream_url": stream_url,
                "audio_url": audio_url,
                "visemes": [],
                "applied_motion": (body.motion_plan or MotionPlan()).model_dump(mode="json"),
            }
        if realtime_runtime:
            stream_url, audio_url = await realtime_runtime.start(body, source, audio_assets)
            return {
                "status": "streaming-ws-ditto-realtime",
                "stream_url": stream_url,
                "audio_url": audio_url,
                "visemes": [],
                "applied_motion": (body.motion_plan or MotionPlan()).model_dump(mode="json"),
            }
        if musetalk_runtime:
            stream_url, audio_url = await musetalk_runtime.start(body, source, audio_assets)
            return {
                "status": "streaming-ws-musetalk",
                "stream_url": stream_url,
                "audio_url": audio_url,
                "visemes": [],
            }
        suffix = uuid.uuid4().hex[:8]
        filename = f"{body.turn_id}-{suffix}.mp4"
        output = renders / filename
        await runtime.render(body, source, output)
        return {
            "status": "rendered-mp4-ditto-sync-reference",
            "stream_url": f"/v1/assets/renders/{filename}",
            "visemes": [],
            "applied_motion": None,
        }

    @app.delete("/v1/avatars/{avatar_id}", status_code=204)
    async def delete_avatar(avatar_id: str):
        cache.delete(avatar_id)
        if idle_runtime is not None:
            async with idle_runtime.lock:
                idle_runtime.calibrations.pop(avatar_id, None)
                idle_runtime.source_digests.pop(avatar_id, None)
                idle_runtime.head_masks.pop(avatar_id, None)
                idle_runtime.avatar_sources.pop(avatar_id, None)
                idle_runtime.warmed_avatars.discard(avatar_id)
                idle_runtime.discard_idle(avatar_id)
        return None

    @app.post("/v1/turns/cancel")
    async def cancel(body: CancelIn) -> dict[str, str]:
        await runtime.cancel(body.session_id)
        if live_runtime:
            await live_runtime.cancel(body.session_id)
        if realtime_runtime:
            await realtime_runtime.cancel(body.session_id)
        if musetalk_runtime:
            await musetalk_runtime.cancel(body.session_id)
        return {"state": "ready"}

    @app.websocket("/v1/live/{turn_id}")
    async def live_socket(websocket: WebSocket, turn_id: str) -> None:
        if config.shared_token:
            supplied = websocket.headers.get("X-Worker-Token", "")
            if not secrets.compare_digest(supplied, config.shared_token):
                await websocket.close(code=1008)
                return
        active_runtime = realtime_runtime or live_runtime or musetalk_runtime
        if active_runtime is None:
            await websocket.close(code=1008)
            return
        turn = active_runtime.turns.get(turn_id)
        if turn is None or turn.packets is None or turn.websocket_connected is None:
            await websocket.close(code=1008)
            return
        await websocket.accept()
        turn.websocket_connected.set()
        packet_type = {"audio": 1, "video": 2, "end": 3}
        events = turn.control_events if turn.control_events is not None else asyncio.Queue(maxsize=128)

        async def receive_controls():
            while True:
                raw = await websocket.receive_text()
                payload = None
                try:
                    if len(raw)>4096:
                        raise ValueError('control message too large')
                    payload = json.loads(raw)
                    if not isinstance(payload,dict):
                        raise ValueError('expected control object')
                    if turn.controls is None:
                        raise ValueError('live controls are not enabled for this renderer')
                    if payload.get('type') == 'playback':
                        turn.controls.playback(payload)
                        continue
                    if turn.task.done():
                        raise ValueError('rendering finished; controls cannot change buffered frames')
                    await events.put(turn.controls.receive(payload))
                except (ValueError,TypeError) as error:
                    await events.put({'type':'control.error','seq':payload.get('seq') if isinstance(payload,dict) else None,'detail':str(error)[:600]})

        async def send_packets():
            packet = asyncio.create_task(turn.packets.get())
            status = asyncio.create_task(events.get())
            try:
                while True:
                    ready,_ = await asyncio.wait((packet,status),return_when=asyncio.FIRST_COMPLETED)
                    if status in ready:
                        await websocket.send_json(status.result())
                        status = asyncio.create_task(events.get())
                    if packet in ready:
                        kind,pts_ms,payload = packet.result()
                        await websocket.send_bytes(struct.pack('>BI',packet_type[kind],pts_ms)+payload)
                        if kind == 'end':
                            await websocket.close()
                            return
                        packet = asyncio.create_task(turn.packets.get())
            finally:
                packet.cancel();status.cancel()
                await asyncio.gather(packet,status,return_exceptions=True)

        sender = asyncio.create_task(send_packets())
        receiver = asyncio.create_task(receive_controls())
        try:
            finished,_ = await asyncio.wait((sender,receiver),return_when=asyncio.FIRST_COMPLETED)
            for task in finished:
                task.result()
        except WebSocketDisconnect:
            return
        finally:
            sender.cancel();receiver.cancel()
            await asyncio.gather(sender,receiver,return_exceptions=True)
            if turn.controls:
                turn.controls.close()

    @app.get("/v1/assets/live/{turn_id}")
    async def live_asset(turn_id: str) -> StreamingResponse:
        active_runtime = realtime_runtime or musetalk_runtime or live_runtime
        if not active_runtime:
            raise HTTPException(status_code=404, detail="live renderer not enabled")
        try:
            stream = active_runtime.stream(turn_id)
        except KeyError as error:
            raise HTTPException(status_code=404, detail="live stream not found") from error
        return StreamingResponse(stream, media_type="multipart/x-mixed-replace; boundary=frame", headers={"Cache-Control": "no-store"})

    @app.get("/v1/assets/audio/{filename}")
    async def audio_asset(filename: str) -> FileResponse:
        if Path(filename).name != filename:
            raise HTTPException(status_code=404, detail="audio not found")
        path = audio_assets / filename
        if not path.is_file():
            raise HTTPException(status_code=404, detail="audio not found")
        return FileResponse(path, media_type="audio/wav", headers={"Cache-Control": "private, max-age=60"})

    @app.get("/v1/assets/renders/{filename}")
    async def render_asset(filename: str) -> FileResponse:
        if Path(filename).name != filename:
            raise HTTPException(status_code=404, detail="render not found")
        path = renders / filename
        if not path.is_file():
            raise HTTPException(status_code=404, detail="render not found")
        return FileResponse(path, media_type="video/mp4", headers={"Cache-Control": "private, max-age=60"})

    return app


app = create_app()
