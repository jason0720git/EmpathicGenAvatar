# NVIDIA A2F and behavior adapter

Since 2026-12-16, the Gaussian API starts the Windows SERA FaceBridge in mode 7
with James v2.3.1. Install `apps/api/requirements-gaussian.txt` into the Gaussian
API environment and prepare the [native package](sera-live-20261216.md).
Ditto has its own speech driver.

## Verified local service and protocol

- The bridge advertises a dynamic loopback port. Leave `GAUSSIAN_A2F_ENDPOINT`
  unset for this mode. Setting it explicitly selects an external ACE service.
- The bridge lacks the gRPC health RPC. The API probes it with 0.8 seconds of
  silence at startup and checks that the process remains alive.
- RPC: `/nvidia_ace.services.a2f_controller.v1.A2FControllerService/ProcessAudioStream`.
- One bidirectional gRPC stream per assistant response. Header first; PCM16 mono
  chunks; `EndOfAudio` last; final success status required.
- Realtime 24 kHz PCM is converted to 16 kHz with a stateful, anti-aliasing 33-tap
  sinc filter. Arbitrary byte/chunk boundaries do not change the result.
- The adapter maps the 52 ARKit channels by name and excludes A2F head channels.
  The local SDK produces 60 coefficient frames per second.
- The adapter requests `emotion_strength=0`. SERA controls expression and A2F controls pronunciation.

The minimal private protobuf descriptors match the official ACE wire schema;
unknown fields are skipped by protobuf. This avoids a runtime dependency on
another repository's generated Unity code. Protocol validation includes a wire
fixture independent of the descriptor and a native speech inference test.

Primary reference: [NVIDIA gRPC documentation](https://docs.nvidia.com/ace/audio2face-3d-microservice/latest/text/interacting/a2f-rpc.html).
The docs include the public proto definitions and their Apache-2.0 notices.

## Interfaces

```python
# The API lifespan has already started this NativeA2F instance.
status = bridge.health()
if not status["ready"]:
    raise RuntimeError(status["error"])
client = A2FClient(bridge.endpoint)
controller = BehaviorController()
plan = controller.from_affect("sad", .6, intent="supportive")
async for frame in client.stream(pcm_chunks, input_sample_rate=24000):
    animation = controller.mix_frame(frame.coefficients, frame.time_seconds, plan)
    # animation: weights, raw_weights, head, head_units, gaze, behavior, composition
```

`head` uses degrees and the keys `pitch`, `yaw`, `roll`; the renderer converts to
its own coordinate convention. `gaze` uses normalized x/y, positive x toward the
avatar's right and positive y up. Eye-direction weights are emitted explicitly.
The LAM asset's supported channels must be checked independently: an unsupported
eye or head rig does not become controllable merely because coefficients exist.

For silent/listening frames, call `mix_frame({}, elapsed, plan, speaking=False)`.
This neutralizes oral articulation while retaining gaze, blinking, upper-face
expression and head motion. Each timed nod is a single smooth envelope, not a
perpetual nod animation. Gaze and head overrides are clamped to bounded ranges.

## Behavior ownership and provenance

Jaw, tongue and oral aperture remain speech-provider-owned. Only bounded
smile/frown/dimple corners contribute to expression during speech.
Eye direction, blink and head pose have separate
owners. Negative or supportive behavior caps bright-smile channels.

The live Realtime tool plans the opening move and stance. SERA checks
confidence and evidence for celebration, then the browser schedules expression
and head motion against audible playback. Behavior fields describe the avatar's
intended display. Calibrate head, gaze and expression against each avatar.

Log the plan, raw A2F coefficients, mixed coefficients, source timestamps and
playout timestamps. `A2FClient` emits connection/header/first-frame/completion/
error lifecycle events. No synthetic lipsync is returned on service failure.
On interruption cancel the consuming task and discard that turn's queued audio
and animation together; gRPC is cancelled in the generator's cleanup path.

Conversation history commits assistant text only after matching browser
`playback.complete`. Interruption intentionally drops the entire unfinished
assistant reply, including any already heard portion, rather than reconstructing
an uncertain partial transcript. Accepted user text or a recognized current-turn
audio transcript is preserved even when generation is interrupted. Audio that
has not been transcribed is not replaced with invented text. Input transcription
events are matched to `input_audio_buffer.committed.item_id`; stale transcripts
from another turn are ignored and logged, never attached to the new turn.

## Verification

```powershell
.venv/Scripts/python.exe -m pytest apps/api/tests/test_gaussian_a2f.py apps/api/tests/test_gaussian_behavior.py -q
$env:GAUSSIAN_A2F_LIVE_TEST = '1'
.venv/Scripts/python.exe -m pytest apps/api/tests/test_gaussian_a2f.py apps/api/tests/test_gaussian_behavior.py -q
```

In the historical 2026-09-23 NIM test, 4 seconds of audio yielded 121 frames, all 52
ARKit channels, maximum `jawOpen=0.389`, first frame after 157 ms, final completion
after 1.86 seconds with input chunks sent faster than playback. A cold first
inference took about 5 seconds. For the current SDK, see the
[2026-12-16 results](sera-live-20261216.md).

The integration test uses an existing local speech fixture, converts it to the
Realtime 24 kHz format and exercises live 24-to-16 kHz streaming. Unit tests cover
chunk-boundary invariance, anti-aliasing, timestamped gRPC output, naming/order,
unreachable-service errors, articulation preservation, smile guard, idle mouth
release, blinking/gaze, single-nod duration, bounds and provenance.
