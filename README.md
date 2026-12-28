# Empathic Avatar

One approved portrait photo can be prepared once and reused for live, AI-labelled voice conversations. This repository is a working product prototype: it includes a polished browser studio, a persistent control API, explicit consent recording, deletion, live-turn orchestration, browser speech fallback, and a swappable GPU avatar-renderer contract.

## SERA live tests on the configured Windows GPU workstation

The default Ditto avatar is [Sera](docs/sera-portrait-motion.md). The linked notes cover her portrait, idle motion, listening cues and measured transitions. Earlier comparison videos retain Seoyeon's original portrait.

- Run `./start-local.ps1 -Build` to rebuild the Ditto services and open [Ditto Realtime](http://localhost:4173/?mode=realtime) in Auto mode.
- Open the [SERA control studio](http://localhost:4173/?mode=rig) to compare a fixed portrait with ten poses, edit eleven facial actions, try eye and head movements, and carry the settings into a WAV test. See [control examples, measured ranges and model review](docs/ditto-sera-rig-20261216.md).
- Try the experimental [CogPortrait-style controls](http://localhost:4173/?mode=rig&rig=cog) to compare the same input before and after per-portrait calibration. See [paired Unity and Ditto measurements](docs/cogportrait-ditto-sera-20261218.md) for capture instructions, local video playback and limitations.
- **GenAva-Video** is the [ResearchHub project](https://github.com/jason0720git/ResearchHub/blob/main/프로젝트/GenAva-Video.md) for SERA nonverbal behavior on Ditto. [Watch the same audio with policy off and on](http://localhost:4173/?mode=rig&rig=cog&review=speech) or inspect the [protocol and results](docs/research-queue.md). Ditto owns articulation. GenAva-Video excludes Audio2Face mouth shapes and lip targets.
- Run `./start-gaussian.ps1` for the [3DGS studio](http://127.0.0.1:5174/gaussian) with the 306 renderer and photo generation worker.
- Run `./start-gaussian.ps1 -NoDocker` for [existing LAM avatars](http://127.0.0.1:5174/gaussian?avatar=lam). Both 3DGS modes use SERA's native Windows James Audio2Face SDK by default.

See the [setup, behavior and measurements](docs/sera-live-20261216.md) and [model comparison](docs/sera-avatar-review-20261216.md).

## What runs now

`preview` mode runs on a laptop without a GPU:

- Photo upload, quality hints, explicit likeness/age consent, and persistent private avatar records
- Live room with microphone input, browser speech recognition where supported, text fallback, captions, barge-in, and browser TTS
- An audio-reactive portrait preview that makes the conversation flow testable end-to-end
- SQLite persistence, asset deletion cascade, session history disabled by default, and a FastAPI WebSocket turn channel

It deliberately does **not** claim to synthesize photorealistic streaming video without a GPU model. GPU compose defaults to Ditto's realtime PTS transport: the worker sends 40 ms 16 kHz PCM and JPEG frames on one WebSocket, both carrying the same 25-fps presentation timestamp. The browser schedules PCM with `AudioContext` and draws each JPEG against that same clock. `ditto_batch` remains the offline sync-reference path. LivePortrait + MuseTalk remains a fallback; see [ARCHITECTURE.md](ARCHITECTURE.md).

## Quick start

Install Git LFS before cloning, then run `git lfs pull` to download the bundled
avatar images and reference audio. Model downloads stay in ignored `models/`
and `vendor/` directories. Replay frames, validation media/reports in `artifacts/`,
generated `apps/web/public/gaussian-review-*` pages, and local logs are not versioned;
the scripts that generate them remain in `workers/`.

### Docker (recommended)

```powershell
Copy-Item .env.example .env
docker compose up --build
```

Open `http://localhost:4173`. The API is available at `http://localhost:8000/docs`.

The bundled compose configuration is explicitly a **local development** deployment (`APP_ENV=development`). Before exposing it outside localhost/private infrastructure, put an OIDC/auth gateway in front of the API, set `APP_ENV=production` and a non-empty `API_ACCESS_TOKEN`, remove the API host port if it is not needed, and use mTLS/service authentication for the GPU worker.

### Local development

Use Python 3.11+ and Node 22+.

```powershell
Copy-Item .env.example .env
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r apps/api/requirements.txt
uvicorn app.main:app --app-dir apps/api --reload --port 8000

# another terminal
pnpm install
pnpm dev
```

Open `http://localhost:5173`.

## Tests

```powershell
pnpm build
pnpm test:api
```

## Technology reviews

- [3DGS generation and control for empathic video chat (2026-12-28, Korean)](docs/gaussian-avatar-review-20261228.md) covers the live Ditto, LAM and 306 paths, photo and video reconstruction options, eye and speech controls, and a proposed comparison on the RTX 5090.
- [Empathic nonverbal control review (2026-10-28, Korean)](docs/empathic-nonverbal-control-review-20261028.md): current priority—explicit face, gaze, and head control with simple body animation loops.
- [Full-body avatar technology review (2026-10-28, Korean)](docs/full-body-avatar-technology-review-20261028.md): Ditto/LAM alternatives, release availability, unified face/body control, and the proposed evaluation plan.

## Safety boundary

This prototype is private-avatar only. The creation flow requires the operator to confirm that the subject is an adult and that they hold the right to use the likeness. Public sharing, celebrity/public-figure impersonation, voice cloning, and exports without a persistent AI label are intentionally outside this build. Before any public launch, add identity/liveness verification, trained-image moderation, prompt/output moderation, authenticated tenants, signed uploads, rate limiting, retention enforcement, audit controls, watermark/provenance, and local legal/privacy review.

## Ditto GPU renderer bring-up

The default compose stack deliberately remains GPU-free. The GPU extension starts Ditto's realtime renderer with the checked-in Ditto source and audited PyTorch checkpoints:

```powershell
docker compose -f docker-compose.yml -f docker-compose.gpu.yml up --build
```

`workers/avatar` implements the control-plane contract and validates the mounted model layout. The default GPU extension starts `ditto_live`: it returns quickly, then streams audio PCM and Ditto JPEGs under one PTS clock through `/avatar-stream/`. On an RTX 5090 it uses PyTorch weights; the supplied TensorRT-8/Ampere engines are incompatible with the newer Blackwell runtime. `ditto_batch` remains available for offline quality baselines. [workers/avatar/README.md](workers/avatar/README.md) documents the model files and remaining token-level TTS/WebRTC work.
