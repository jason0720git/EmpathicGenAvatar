"""H05 dialogue planning. Text rules nominate beats, audio and the measured clip decide feasibility."""

from pathlib import Path
import json, sys, wave, re
import cv2, numpy as np
from scipy.ndimage import gaussian_filter1d as smooth
from scipy.interpolate import PchipInterpolator
from dialog import lines, p, write
from check import bank, frames, observe

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "face06g"))
from gesture_policy import schedule

# phrase, focus, family, utility, prior 06E mapping
rules = [
    ("첫문장", "문장", "invite", 0.58, "explain"),
    ("지도를먼저", "먼저", "present", 0.98, "explain"),
    ("두방법", "방법", "compare", 0.62, "explain"),
    ("혼자다", "많은곳", "surprise", 1.0, "surprise"),
    ("고생많", "고생", "care", 0.57, "commit"),
    ("펼치면", "펼치면", "present", 0.65, "explain"),
    ("두세장", "장만", "small", 0.98, "explain"),
    ("천천히보", "천천히", "calm", 0.64, "explain"),
    ("달라진점", "달라진", "compare", 0.6, "explain"),
    ("축하해요", "정말", "joy", 0.99, "surprise"),
    ("편하게말씀", "편하게", "care", 0.61, "commit"),
]


def intent(text):
    text = re.sub("[^가-힣]", "", text)
    return next((r for r in rules if r[0] in text), None)


def choose(events, slots=4, spacing=550):
    # Offline search over a dialogue. No consecutive visible gesture family or recycled shot.
    best = (-1, [])

    def search(j, taken, score):
        nonlocal best
        if score > best[0]:
            best = (score, taken)
        if len(taken) == slots:
            return
        for i in range(j, len(events)):
            item = events[i]
            if taken and item["at"] - taken[-1]["at"] < spacing:
                continue
            if any(
                a["clip"] == item["clip"] or a["family"] == item["family"]
                for a in taken
            ):
                continue
            search(i + 1, taken + [item], score + item["utility"])

    search(0, [], 0)
    return best[1]


def apex(hand):
    # First arrival in the high part of a gesture, not the end of a hold.
    height = smooth(400 - hand[:, 2], 2.4)
    return int(np.argmax(height > 0.91 * height.max()))


def event(i, key, rule, anchor, rms):
    ch = "".join(a[0] for a in anchor)
    j = ch.index(rule[1])
    ts = [round(t * 25) for _, t, _ in anchor[j : j + len(rule[1])]]
    lo = max(0, min(ts) - 1)
    hi = min(116, max(ts) + 2)
    beat = int(lo + np.argmax(smooth(rms, 1)[lo : hi + 1]))
    hand = np.loadtxt(p / (key + ".hand"))
    peak = apex(hand)
    visible = np.flatnonzero(hand[:, 0] > 0)
    if len(visible) < 10 or visible[-1] > 105 or np.min(hand[visible, 3]) < 168:
        return None
    if abs(beat - peak) > 23 or beat < 23 or beat > 82:
        return None
    if not 0.56 < peak / beat < 1.55 or not 0.56 < (116 - peak) / (116 - beat) < 1.55:
        return None
    return dict(
        slot=i,
        clip=key,
        family=rule[2],
        focus=rule[1],
        at=i * 117 + beat,
        beat=beat,
        peak=peak,
        utility=rule[3] - 0.003 * abs(peak - beat),
    )


def timeline(version, bankmap):
    text = json.loads((p / "text.json").read_bytes())
    anchors = json.loads((p / "anchors.json").read_bytes())
    with wave.open(str(p / "sera.wav")) as w:
        rms = np.std(
            np.frombuffer(w.readframes(w.getnframes()), np.int16).reshape(30, 117, 640),
            axis=2,
        )
    candidates = []
    prior = []
    for i, (s, d) in enumerate(text):
        rule = intent(s) if i % 2 else None
        prior.append((i * 117, int(sum(rms[i] > 220)), rule[4] if rule else None))
        if rule:
            for key in bankmap.get(rule[2], []):
                item = event(i, key, rule, anchors[i], rms[i])
                if item:
                    candidates.append(item)
    if version == "E":
        return {i: dict(slot=i, clip=k) for i, k in enumerate(schedule(prior)) if k}
    return {e["slot"]: e for e in choose(candidates)}


def flow_pair(a, b):
    gray = lambda f: cv2.cvtColor(f, cv2.COLOR_RGB2GRAY)
    u, v = gray(a), gray(b)
    engine = cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_FAST)
    return engine.calc(u, v, None), engine.calc(v, u, None)


Y, X = np.indices((400, 320), dtype="f")


def between(a, b, flow, t):
    f, g = flow

    def pull(x, d, h):
        return cv2.remap(
            x,
            X - d[:, :, 0] * h,
            Y - d[:, :, 1] * h,
            cv2.INTER_LINEAR,
            borderMode=cv2.BORDER_REFLECT,
        )

    return cv2.addWeighted(pull(a, f, t), 1 - t, pull(b, g, 1 - t), t, 0)


def retime(arr, times):
    result = []
    for t in times:
        i = int(t)
        if abs(t - round(t)) < 0.05:
            result.append(arr[round(t)])
        else:
            result.append(
                between(arr[i], arr[i + 1], flow_pair(arr[i], arr[i + 1]), float(t - i))
            )
    return result


def connect(prev, nxt, version):
    if version == "E":
        l, r = 17, 0
    else:
        # Prefer visibly open eyes at the two ends. Allow some of the next
        # source's lead-in, before adding dialogue-driven lips.
        def cost(ij):
            a, b = ij
            u, v = prev[1][-a], nxt[1][b]
            peak = 37.5 * abs(u[4] - v[4]) / (a + b)
            return distance(u, v) + 0.045 * abs(a + b - 20) + 0.9 * max(0, peak - 12)

        l, r = min(
            ((a, b) for a in (9, 12, 15, 18, 21, 24) for b in (0, 3, 6, 9, 12, 15, 18)),
            key=cost,
        )
    a = prev[0][-l]
    b = nxt[0][r]
    flows = flow_pair(a, b)
    for j in range(1, l + r):
        t = j / (l + r)
        f = between(a, b, flows, t * t * (3 - 2 * t))
        if j < l:
            prev[0][j - l] = f
        else:
            nxt[0][j - l] = f


def distance(a, b):
    return (
        np.linalg.norm(a[2:4] - b[2:4]) * 0.35
        + abs(a[4] - b[4]) * 0.6
        + abs(a[8] - b[8]) * 0.35
        + 15 * (a[7] + b[7])
        + max(0, a[10] - 900) / 500
        + max(0, b[10] - 900) / 500
    )


def sources(version, gestures, idles):
    metrics = {
        key: np.loadtxt(p / (key + ".csv"))
        for key in set(idles + [v["clip"] for v in gestures.values()])
    }
    order = []
    for i in range(30):
        item = gestures.get(i)
        if item:
            key = item["clip"]
            times = np.arange(117)
            if version != "E":
                times = PchipInterpolator(
                    [0, item["beat"], 116], [0, item["peak"], 116]
                )(times).clip(0, 116)
        elif version == "E":
            key = [
                "F03",
                "F00",
                "F05",
                "F04",
                "F07",
                "F03",
                "F02",
                "F06",
                "F07",
                "F05",
            ][i % 10]
            times = np.arange(117)
        else:

            def score(pair):
                k, l = pair
                x = metrics[k]
                trans = distance(last, x[l]) if order else 0
                moving = np.ptp(x[l:, 4])
                return (
                    trans
                    + abs(moving - (5 if i % 2 else 3)) * 0.32
                    + np.mean(x[l:, 8]) * 0.35
                    + order.count(k) * 4
                    + 0.25 * x[l:, 0].max()
                    + max(abs(np.diff(smooth(x[l:, 4], 2)))) * 4
                )

            key, start = min(
                ((k, l) for k in idles if k not in order[-6:] for l in (0, 13, 26, 36)),
                key=score,
            )
            times = np.linspace(start, 116, 117)
        order.append(key)
        raw = list(frames(bank / (key + ".mp4")))
        data = retime(raw, times)
        last = metrics[key][-16]
        yield key, data, metrics[key][np.rint(times).astype(int)]


def assemble(version, bankmap, idles, transition=connect, adjust=None):
    cues = timeline(version, bankmap)
    print(version, cues, flush=True)
    sequence = []
    names = []
    for key, a, z in sources(version, cues, idles):
        if adjust:
            a, z = adjust(key, a, z)
        if sequence:
            transition(sequence[-1], (a, z), version)
        names.append(key)
        sequence.append((a, z))
    print(names, flush=True)
    (p / (version + ".json")).write_text(
        json.dumps(dict(names=names, cues=cues), ensure_ascii=False), encoding="utf8"
    )
    for j in range(3):
        label = version + str(j)
        folder = p / label
        folder.mkdir(exist_ok=True)
        file = p / (label + "-src.mp4")
        from imageio_ffmpeg import get_ffmpeg_exe
        import subprocess, shutil

        with subprocess.Popen(
            [
                get_ffmpeg_exe(),
                "-loglevel",
                "error",
                "-y",
                "-f",
                "rawvideo",
                "-s",
                "320x400",
                "-pix_fmt",
                "rgb24",
                "-r",
                "25",
                "-i",
                "-",
                "-crf",
                "12",
                "-pix_fmt",
                "yuv420p",
                str(file),
            ],
            stdin=subprocess.PIPE,
        ) as proc:
            for frameset, _ in sequence[j * 10 : j * 10 + 10]:
                for frame in frameset:
                    proc.stdin.write(frame.tobytes())
            proc.stdin.close()
            assert proc.wait() == 0
        observe([file])
        shutil.copy(file, folder / "source.mp4")
        shutil.copy(file.with_suffix(".csv"), folder / "source.csv")
        prepare(folder, j, cues)


def prepare(folder, j, cues):
    templates = np.array(
        json.loads(Path("artifacts/face06e/long.json").read_bytes())
    ).reshape(10, 117, 14)
    anchors = json.loads((p / "anchors.json").read_bytes())
    with wave.open(str(p / "sera.wav")) as w:
        pcm = (
            np.frombuffer(w.readframes(w.getnframes()), np.int16)
            .astype(float)
            .reshape(30, 74880)
        )
    write(folder / "long.wav", pcm[j * 10 : j * 10 + 10].ravel())
    voices = []
    tracks = []
    beats = []
    for i in range(10 * j, 10 * j + 10):
        _, _, stance, emotion = lines[i // 2]
        if i % 2 == 0:
            stance, emotion = "listen", "neutral"
            if i in (14, 16):
                emotion = "sad"
            if i in (26, 28):
                emotion = "happy"
        voices.append([f"line{i}", 117, dict(stance=stance, expression=emotion)])
        t = {
            "neutral": 0,
            "happy": 5 if stance == "celebrate" else 4,
            "sad": 1,
            "surprise": 6,
        }[emotion]
        r = templates[t].copy()
        if not i % 2:
            r[:, :3] *= 0.3
            r[:, 5:13] *= 0.4
        # Previous study's residual channels are reused as templates, not new STEER inference.
        r[:, 13] = np.clip(np.std(pcm[i].reshape(-1, 640), axis=1) / 500, 0, 1)
        r[:, :13] *= np.clip(
            np.minimum(np.arange(117), np.arange(116, -1, -1)) / 9, 0, 1
        )[:, None]
        tracks.extend(r.tolist())
        beats.append(
            dict(
                index=i,
                gesture=cues.get(i),
                anchors=anchors[i] if i % 2 else [],
                question="?" in lines[i // 2][i % 2],
            )
        )
    for key, data in [("long", tracks), ("plan", voices), ("beats", beats)]:
        (folder / (key + ".json")).write_text(json.dumps(data), encoding="utf8")


# Only visually reviewed clips are eligible for the H05 apartment scene.
catalog = dict(
    invite=["G00"],
    present=["G00"],
    surprise=["G03"],
    care=["G01", "G04"],
    joy=["G05", "H09"],
    small=["H24"],
)
idles = ["F00", "F01", "F02", "F03", "F04", "F05", "F06", "F07", "F09"]

if __name__ == "__main__":
    if sys.argv[1] == "E":
        assemble("E", {}, ["F%02d" % k for k in range(10)])
    else:
        assemble(sys.argv[1], catalog, idles)
