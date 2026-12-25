"""Original two-speaker rehearsal, using the existing gv07 synthesis setup."""

from pathlib import Path
import numpy as np, json, io, wave, subprocess, requests, sys
from dotenv import dotenv_values
from scipy.signal import resample_poly
from imageio_ffmpeg import get_ffmpeg_exe

p = Path("artifacts/face06h")
lines = [
    (
        "내일 처음으로 팀 앞에서 발표를 하는데, 벌써 긴장돼요.",
        "처음이면 떨릴 만하죠. 어떤 순간이 제일 걱정돼요?",
        "comfort",
        "sad",
    ),
    (
        "시작하자마자 머리가 하얘져서 아무 말도 못 할까 봐요.",
        "그럼 일단, 첫 문장만 여기서 같이 연습해 볼까요?",
        "encourage",
        "happy",
    ),
    (
        "네. 안녕하세요, 오늘은 저희 팀의 작업을 소개하겠습니다.",
        "목소리가 또렷해서 좋아요. 그런데 어떤 작업이에요?",
        "plain",
        "neutral",
    ),
    (
        "휠체어로 갈 수 있는 동네 가게를 지도에 표시하는 일이요.",
        "아, 그러면 지도를 먼저 보여 주는 건 어때요?",
        "plain",
        "neutral",
    ),
    (
        "처음부터요? 원래는 만든 과정부터 설명하려고 했는데요.",
        "두 방법 다 괜찮아요. 듣는 분들은 누구세요?",
        "plain",
        "neutral",
    ),
    (
        "근처 가게 사장님들이요. 열다섯 분 정도 오신대요.",
        "그분들이라면 자기 가게가 지도에 있는지 궁금하시겠네요.",
        "plain",
        "neutral",
    ),
    (
        "맞아요. 사실 제가 한 집 한 집 직접 돌아다녔거든요.",
        "잠깐만요, 그 많은 곳을 혼자 다 다녀오셨어요?",
        "surprise",
        "surprise",
    ),
    (
        "네, 두 달 동안 주말마다요. 비 오는 날도 나갔어요.",
        "정말 고생 많았겠어요. 그 얘기는 꼭 들려주세요.",
        "comfort",
        "sad",
    ),
    (
        "한 번은 문턱이 높아서 친구가 같이 못 들어간 적도 있어요.",
        "아, 바로 앞까지 갔는데 못 들어갔다니 속상했겠어요.",
        "comfort",
        "sad",
    ),
    (
        "그래서 이 지도를 만든 거예요. 이 얘기로 시작할까요?",
        "네, 그 이야기 뒤에 지도를 펼치면 자연스럽게 이어져요.",
        "encourage",
        "happy",
    ),
    (
        "좋아요. 그런데 사진이 너무 많아요. 스무 장은 되거든요.",
        "사진은 두세 장만 고르고, 나머지는 뒤에 두세요.",
        "plain",
        "neutral",
    ),
    (
        "사진을 줄이면 준비를 덜 한 것처럼 보이지 않을까요?",
        "오히려 한 장을 천천히 보면 작은 차이도 잘 보여요.",
        "plain",
        "neutral",
    ),
    (
        "아, 그러네요. 입구를 고치기 전이랑 후를 보여 주면 되겠어요.",
        "맞아요. 그 두 장이면 달라진 점이 바로 보이겠네요.",
        "celebrate",
        "happy",
    ),
    (
        "방금 연락이 왔는데요, 가게 세 곳이 경사로를 놓겠대요!",
        "와, 벌써 세 곳이나요? 정말 잘됐어요. 축하해요!",
        "celebrate",
        "happy",
    ),
    (
        "이제 마음이 좀 놓여요. 오늘 들어 줘서 정말 고마워요.",
        "저도 기뻐요. 내일은 오늘처럼 편하게 말씀해 보세요.",
        "encourage",
        "happy",
    ),
]


def write(file, a):
    with wave.open(str(file), "wb") as f:
        f.setparams((1, 2, 16000, 0, "NONE", ""))
        f.writeframes(a.round().clip(-32768, 32767).astype("<i2").tobytes())


def make():
    y = []
    timing = []
    for i in range(30):
        row = lines[i // 2]
        text = row[i % 2]
        file = p / f"take{i}.wav"
        if not file.exists():
            role = (
                "따뜻한 한국인 여성 친구. " + row[2]
                if i % 2
                else "발표를 앞둔 한국인 남성 직장인."
            )
            response = requests.post(
                "https://api.openai.com/v1/audio/speech",
                headers={
                    "Authorization": "Bearer " + dotenv_values(".env")["OPENAI_API_KEY"]
                },
                json={
                    "model": "gpt-4o-mini-tts",
                    "voice": "marin" if i % 2 else "ash",
                    "input": text,
                    "instructions": role
                    + " 자연스럽게 서로 이야기하는 말투로 또렷하게, 약 4초 안에.",
                    "response_format": "wav",
                },
                timeout=70,
            )
            response.raise_for_status()
            file.write_bytes(response.content)
        with wave.open(str(file)) as w:
            a = resample_poly(
                np.frombuffer(w.readframes(w.getnframes()), "<i2").astype(float),
                16000,
                w.getframerate(),
            )
        active = np.flatnonzero(abs(a) > 250)
        a = a[max(0, active[0] - 800) : active[-1] + 1400]
        if len(a) > 69120:
            a = (
                np.frombuffer(
                    subprocess.check_output(
                        [
                            get_ffmpeg_exe(),
                            "-v",
                            "error",
                            "-f",
                            "f32le",
                            "-ar",
                            "16000",
                            "-ac",
                            "1",
                            "-i",
                            "-",
                            "-af",
                            f"atempo={len(a)/68300}",
                            "-f",
                            "f32le",
                            "-",
                        ],
                        input=(a / 32768).astype("f").tobytes(),
                    ),
                    "f",
                )
                * 32768
            )
        print(i, round(len(a) / 16000, 2), flush=True)
        assert len(a) < 73000
        a = a * min(1.6, 26000 / np.max(abs(a)))
        timing.append([text, len(a) / 16000])
        y.append(np.pad(a, (1280, 74880 - len(a) - 1280)))
    write(p / "both.wav", np.concatenate(y))
    write(
        p / "sera.wav", np.concatenate([x if i % 2 else x * 0 for i, x in enumerate(y)])
    )
    (p / "text.json").write_text(
        json.dumps(timing, ensure_ascii=False), encoding="utf8"
    )


def align(logits, ids, model):
    blank = model.config.pad_token_id
    labels = np.full(len(ids) * 2 + 1, blank)
    labels[1::2] = ids
    cost = np.full(len(labels), -np.inf)
    cost[0] = 0
    back = []
    for frame in logits:
        skip = np.r_[-np.inf, -np.inf, cost[:-2]]
        skip[(labels == blank) | (labels == np.roll(labels, 2))] = -np.inf
        choices = np.array([cost, np.r_[-np.inf, cost[:-1]], skip])
        back.append(choices.argmax(0))
        cost = choices.max(0) + frame[labels]
    end = len(labels) - 2 + np.argmax(cost[-2:])
    assert np.isfinite(cost[end])
    path = []
    for b in reversed(back):
        path.append(end)
        end -= b[end]
    t = np.array(path[::-1])
    anchors = []
    for i, l in enumerate(ids):
        positions = np.where(t == 2 * i + 1)[0]
        j = positions[np.argmax(logits[positions, l])]
        anchors.append(
            (round(j * 0.02 + 0.0125, 4), round(float(np.exp(logits[j, l])), 5))
        )
    return anchors


def align_all():
    import torch, re
    from transformers import Wav2Vec2ForCTC, Wav2Vec2Processor

    torch.set_num_threads(5)
    name = "kresnik/wav2vec2-large-xlsr-korean"
    proc = Wav2Vec2Processor.from_pretrained(name, local_files_only=True)
    model = Wav2Vec2ForCTC.from_pretrained(name, local_files_only=True).eval()
    words = []
    with wave.open(str(p / "both.wav")) as f:
        for text, duration in json.loads((p / "text.json").read_bytes()):
            a = np.frombuffer(f.readframes(74880), np.int16).astype(float) / 32768
            transcript = re.sub("[^가-힣]", "", text)
            with torch.inference_mode():
                z = (
                    model(
                        proc(a, sampling_rate=16000, return_tensors="pt").input_values
                    )
                    .logits[0]
                    .log_softmax(-1)
                    .numpy()
                )
            ids = proc.tokenizer(transcript).input_ids
            assert len(ids) == len(transcript)
            data = align(z[: int((duration + 0.08) * 50)], ids, model)
            words.append([[ch, t, prob] for ch, (t, prob) in zip(transcript, data)])
            print(len(words), proc.decode(z.argmax(1)), flush=True)
    (p / "anchors.json").write_text(
        json.dumps(words, ensure_ascii=False), encoding="utf8"
    )


if __name__ == "__main__":
    make()
    align_all()
