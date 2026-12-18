"""Turn-local mapping of SERA display decisions to calibrated Ditto controls."""

from __future__ import annotations

from dataclasses import dataclass

from .sera import MIN_CONFIDENCE, SeraAffect
from .models import AffectIntent, GazeIntent, HeadPose, MotionPlan, NodIntent


@dataclass(frozen=True)
class BehaviorDecision:
    """Traceable result of the single affect tool output for a turn."""

    affect: AffectIntent
    motion_plan: MotionPlan
    source: str

    def as_log_dict(self) -> dict[str, object]:
        return {
            "affect": self.affect.model_dump(mode="json"),
            "motion_plan": self.motion_plan.model_dump(mode="json"),
            "source": self.source,
        }


class BehaviorPlanner:
    """Map a validated display affect to simple, bounded Ditto controls."""

    def from_affect(
        self,
        affect: AffectIntent,
        *,
        source: str = "realtime_tool",
        expression_test: bool = False,
    ) -> BehaviorDecision:
        """Build one renderer plan without text rules or stateful policy.

        The Ditto worker owns the calibrated ``delta_exp`` preset. These small
        posture cues are declarative and scale linearly with the
        model-selected intensity; they are not a second classifier.
        """

        sera = affect if isinstance(affect, SeraAffect) and not expression_test else None
        if sera and sera.demonstration:
            expression_test = True
        intensity = affect.intensity
        head = HeadPose()
        gaze = GazeIntent()
        nod: NodIntent | None = None
        if expression_test:
            # A/B evaluation preset: intentionally more separated than auto,
            # but still within the public pose and gaze safety limits.
            presets = {
                "neutral": (0.0, 0.0, 0.0, 0.0),
                "angry": (0.0, 1.4, 0.0, 0.0),
                "disgust": (-2.0, 0.8, 0.0, 0.0),
                "fear": (0.0, -1.8, 0.0, 0.0),
                "contempt": (2.0, -0.6, 0.0, 0.0),
                # Head-cue gaze already adds .9 degrees of lift to this
                # manual pose. Leave room for the separate Happy stroke.
                "happy": (1.5, -1.2, 0.35, 0.45),
                "sad": (-1.2, 3.8, -0.25, -0.8),
                "surprise": (0.4, -4.5, 0.1, 0.75),
            }
            yaw, pitch, gaze_x, gaze_y = presets[affect.emotion]
            head = HeadPose(yaw_deg=yaw * intensity, pitch_deg=pitch * intensity)
            gaze = GazeIntent(mode='pupil' if sera else 'head_cue', x=gaze_x * intensity, y=gaze_y * intensity)
            if not sera and affect.emotion == "happy" and intensity >= 0.5:
                nod = NodIntent(start_ms=420, duration_ms=560, amplitude_deg=5.0 * intensity)
        elif affect.emotion == "sad":
            head = HeadPose(pitch_deg=2.2 * intensity)
            gaze = GazeIntent(y=-0.6 * intensity)
        elif affect.emotion == "happy":
            head = HeadPose(pitch_deg=-0.7 * intensity)
        elif affect.emotion == "surprise":
            head = HeadPose(pitch_deg=-0.55 * intensity)

        if sera and not expression_test:
            if sera.confidence >= MIN_CONFIDENCE and sera.move not in ("protect", "repair"):
                gain = .32 + .44 * intensity
                gaze = GazeIntent(mode="pupil", pattern="avert_return", x=.3 * gain,
                                  y=(-.15 * intensity if sera.stance == "comfort" else -.04) * gain)
                if sera.allows_receipt:
                    # Renderer adds its PCM lead. SERA receipt amplitude is a command in degrees.
                    nod = NodIntent(start_ms=0, duration_ms=620, amplitude_deg=7)
            else:
                head = HeadPose()
        elif not expression_test:
            # SOBIA channel ownership: head posture is separate from pupil gaze.
            # One restrained glance returns to center; never infer agreement.
            gaze = GazeIntent(mode="pupil", pattern="avert_return", x=.3,
                              y=-.15 * intensity if affect.emotion == "sad" else -.04)

        return BehaviorDecision(
            affect=affect,
            motion_plan=MotionPlan(
                expression=affect.emotion,
                intensity=intensity,
                expression_test=expression_test,
                temporal_policy="sera" if sera else "steady" if expression_test else "sobia",
                stance=sera.stance if sera else None,
                head=head,
                gaze=gaze,
                nod=nod,
            ),
            source=source,
        )

    def fallback(self) -> BehaviorDecision:
        """Use only when a non-Realtime backend has no affect tool contract."""

        return BehaviorDecision(affect=AffectIntent(emotion="neutral", intensity=0),
                                motion_plan=MotionPlan(expression="neutral", intensity=0),
                                source="backend_neutral_fallback")

    def resolve(self, *, affect: AffectIntent | None, requested: MotionPlan | None, motion_override: bool,
                listening_nod_age_ms: int | None = None, conversation_elapsed_ms: int = 0) -> BehaviorDecision:
        """Keep an explicit operator override without reviving text policy."""

        automatic = self.from_affect(affect) if affect is not None else self.fallback()
        if not motion_override:
            plan = automatic.motion_plan
            # SERA reserves a 2.2 s interval across listening and spoken nods.
            # Ditto's receipt starts after the 25-frame silent lead. Skip a
            # conflicting receipt instead of shifting it into a later phrase.
            if (plan.temporal_policy == "sera" and plan.nod and listening_nod_age_ms is not None
                    and listening_nod_age_ms + conversation_elapsed_ms + 1000 + plan.nod.start_ms < 2200):
                return BehaviorDecision(automatic.affect, plan.model_copy(update={"nod": None}),
                                        source="realtime_tool_nod_cooldown")
            return automatic
        assert requested is not None  # validated by TurnIn
        return BehaviorDecision(
            affect=automatic.affect,
            motion_plan=requested,
            source="manual_override",
        )
