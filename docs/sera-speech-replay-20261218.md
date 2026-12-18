# 실제 SERA 대화의 음성·얼굴 제어값을 Ditto에 재생한 결과

2026-12-18 · `codex/cogportrait-sera` · [발화 비교 열기](http://localhost:4173/?mode=rig&rig=cog&review=speech)

## 먼저 볼 구간

SERA가 면접 합격, 첫 출근 전 걱정, 응원 요청, 예상 밖의 만남에 답한 42.48초를 사용했다. 웹에서 인물을 바꾸면 같은 시점에 정지한다. 재생 버튼으로 소리를 듣거나, 0.25배·0.5배·1배 재생과 프레임 이동(40ms)을 사용할 수 있다. 수치는 SERA의 최종 메시 가중치이고 영상과 슬라이더는 독립적이다.

| 이동 버튼 | 시작점 | 확인할 변화 |
|---|---:|---|
| 보정 1 | 2.00초 | 축하할 때 입꼬리와 눈썹이 올라가면서 눈을 감고 고개를 숙임 |
| 보정 2 | 12.88초 | 위로할 때 눈썹 안쪽을 올리고 미간을 좁힘 |
| 검증 1 | 27.56초 | 별도 답변에서 눈꺼풀과 고개 움직임이 입꼬리에 끼치는 영향 |
| 검증 2 | 34.56초 | 34.92초 부근 놀람에서 눈썹 바깥을 올린 뒤 축하로 전환 |

- **제어값 보정 전후**는 왼쪽 Unity 원본, 가운데 이전 CogPortrait 방식(cog4), 오른쪽 두 차례 발화 보정 결과다. 마지막 두 답변의 실제 Unity 영상 좌표는 이 보정에 쓰지 않았다. 두 번째 단계는 해당 인물의 첫 Ditto 출력에 대한 피드백을 포함한다.
- **Unity 영상 참조 전후**는 왼쪽 Unity 원본, 가운데 두 차례 발화 보정 결과, 오른쪽에 Unity의 같은 시점 얼굴 좌표를 추가로 사용한 결과다. 네 답변 모두 원본을 참조한 오프라인 재현 실험이다.
- 네 사진 중 Nala만 Unity와 동일 인물이다. 서연·도윤·하나는 Nala가 움직인 만큼 각자의 대기 얼굴에서 변화했는지를 측정했다. 사진별 프로필과 동작 재생은 실험 코드에 한정했다. 웹 Realtime의 일반 대화나 발음 보호 기본값은 바꾸지 않았다.

## 검증 결과

처음 두 답변의 음성 활성 구간 388프레임으로 맞췄다. 마지막 두 답변 211프레임 중 34프레임이 깜빡임과 겹쳤다. 눈썹·눈꺼풀은 깜빡임을 뺀 177프레임, 입과 머리는 211프레임에서 비교했다. 아래 값은 네 인물의 평균 절대 오차이며 작을수록 가깝다. **마지막 열은 같은 영상을 보면서 보정했으므로 독립 검증값으로 사용할 수 없다.**

| 마지막 두 답변 | 기존 cog4 | 1차 | 2차 | 원본 영상 추가 참조 |
|---|---:|---:|---:|---:|
| 눈썹 높이 | 3.516 | 2.250 | 2.046 | 1.664 |
| 눈꺼풀 개방도 | 1.290 | 1.115 | .757 | .769 |
| 깜빡임 폐안율 | 16.317 | 6.649 | 6.225 | 5.760 |
| 입꼬리 높이 | 6.756 | 3.940 | 4.410 | 2.383 |
| 입술 중심 대비 입꼬리 곡률 | 4.109 | 3.772 | 3.108 | 3.121 |
| 입 너비 | 6.371 | 4.914 | 4.594 | 3.993 |
| 입 벌림 변화 | 13.077 | 12.112 | 11.807 | 10.031 |
| 머리 좌우 | 1.181 | .440 | .442 | .216 |
| 머리 상하 | 4.906 | 2.173 | 2.454 | .946 |
| 머리 기울기 | .981 | .723 | .728 | .193 |

| 인물 | 눈썹 기존 → 2차 | 눈꺼풀 기존 → 2차 | 입꼬리 기존 → 2차 | 깜빡임 기존 → 2차 |
|---|---:|---:|---:|---:|
| Nala | 3.668 → 2.104 | 1.303 → .814 | 6.333 → 4.594 | 14.628 → 4.839 |
| 서연 | 3.399 → 1.987 | 1.225 → .750 | 6.798 → 4.377 | 22.251 → 9.469 |
| 도윤 | 3.835 → 2.163 | 1.380 → .841 | 7.394 → 4.475 | 10.434 → 4.919 |
| 하나 | 3.162 → 1.930 | 1.252 → .624 | 6.499 → 4.195 | 17.955 → 5.672 |

움직임의 시간적 일치도는 각 지점의 시간 평균을 빼고 합쳐서 계산한 상관계수로 확인했다. 눈썹 .561 → .740, 눈꺼풀 .714 → .894, 깜빡임 .952 → .977이었다. 입꼬리는 −.329 → .339였고 1차의 .446이 2차보다 높았다. 원본 영상까지 참조하면 입꼬리 .869, 눈썹 .887, 눈꺼풀 .880이었다. 이는 감정 인식률이나 지각 유사도 점수가 아니다.

**입 벌림과 음소 재현은 여전히 취약하다.** Unity 대기 프레임 자체가 입 너비 대비 약 24.6% 벌어져 있었고 Nala 사진의 Ditto 대기는 약 2.9%였다. 입 벌림 변화의 상관은 .040 → .071, 영상 참조 후 .320이었다. 대기 편차를 빼지 않은 입 벌림 절대 오차는 네 인물 평균 16.38 → 17.41로 커졌다. 음성과 제어값이 정확히 같아도 Ditto의 오디오 구동과 Unity의 발음은 다르게 보인다. 깜빡임 중 한두 프레임에서 동공이 가려지는 모양도 다르다. 이번 샘플의 안구 로컬 회전 변화는 0.000001° 미만이고 안구 방향 셰이프 출력은 0이어서 독립 시선 이동은 검증할 수 없었다.

## 실험 조건

1. 원본 SERA-Unity와 분리된 `tmp/u`에서 Unity 6000.3.13f1의 실제 `Default_HDRP.unity`를 Play 모드로 실행했다. 원본 저장소 `9266cd3c`의 장면과 SHA-256 `e52dd5ca4b5b1441ae9f8ea98314e7f03ef447c2fba04afe40f08a2f9d273749`이 일치했다. [캡처 도구](../scripts/sera_capture/SeraSpeechCapture.cs)가 수신 전용으로 네 개의 한국어 테스트 문장을 입력했다. 답변 내용은 고정하지 않았다. 실제 gpt-realtime-2.1-mini, WebRTC, Windows James SDK 회귀 모드 7, Companion 표정 정책을 거쳤다. 마이크와 웹캠은 껐다. 첫 시도에서 근접 영상이 흐려져 두 번째 촬영 때 비교용 카메라의 피사계 심도와 모션 블러를 껐다. Unity 검색 인덱스의 예외 로그가 있었으나, 네 답변 완료, SDK 포즈 1,845회 업데이트와 캡처 완료를 확인했다.
2. 오디오 콜백에서 나온 재생용 48kHz 모노 PCM과 512×512 화면, 머리·양 눈 회전, 148개 얼굴 메시 가중치를 기록했다. [시간 정렬](../scripts/sera_capture/prepare_speech.py)은 제출한 샘플 수에서 Unity DSP 대기열 1,024샘플을 뺀 뒤 가장 가까운 원본 프레임을 골랐다. 첫 1초 카메라 준비 시간을 제외했다. 2,502장 중 서로 다른 1,062장을 선택했다. 시간차 절댓값 중앙값 2.67ms, 95백분위 8ms, 최대 18.67ms다. 이 수치는 실제 하드웨어 출력·화면 지연이나 음소 정확도를 의미하지 않는다.
3. [Ditto 재생](../workers/avatar/app/speech_replay.py)은 TensorRT 10의 실제 온라인 PCM → Audio2Motion → MotionStitch → 영상 합성 → JPEG 경로다. 동일 난수와 전체 42.48초 문맥을 유지했다. 음성을 다시 생성하지 않았다. 워커 입력 규격인 16kHz로 변환한 PCM 1,359,360바이트가 각 실행의 출력 패킷과 완전히 동일했다. 1,062개 목표의 적용 여부와 비디오 PTS를 확인했다. MP4에는 48kHz 원본을 AAC로 넣었다. 8편 모두 디코딩했으며 원본 구간과 디코딩 음성의 상관은 .999979였다.
4. 두 엔진의 얼굴 구조가 다르다. 실제로 움직인 52개 메시 채널을 포함한 전체 기록 중 양쪽 평균, 좌우 눈썹 끝, 눈꺼풀, 볼, 입꼬리, 깜빡임, 머리·안구 회전을 기존 리그에 연결했다. 보정에는 턱 열기, 입 닫기·당기기·누르기·오므리기 등을 추가했다. 하나씩 대응되지 않는 나머지 셰이프는 원자료에 남겼다. 발음 중심점 6·12·17·19를 유지하고 입꼬리 점 14·20의 최종 변위 상한 .010을 지켰다. Nala 입력 사진은 [이전 실험](cogportrait-ditto-sera-20261218.md)의 Unity 중립 캡처를 재사용했다.
5. [인물별 발화 보정](../workers/avatar/app/speech_fit.py)은 각 인물의 240프레임 동일 음성 구간에서 9개 방향으로 변화량을 측정한다. 끝 25프레임과 깜빡임을 뺀 표본에서 각 방향의 영향을 추정하고, 앞 두 답변으로 정규화 최소제곱을 풀었다. 축하 구간에서 고개가 반대로 보이는 현상을 카메라별 각도 이득으로 교정했다. 이 음수 상하 배율을 수동 슬라이더나 다른 카메라에 일반화하지 않았다. 2차에서는 각 인물의 1차 출력과 제어값으로 예측한 변화를 비교하고 한 프레임 앞뒤를 함께 썼다. 1차와 2차 모두 마지막 두 답변의 Unity 기준점을 바꿔도 보정 결과가 같도록 테스트했다. [영상 참조 보정](../workers/avatar/app/speech_visual.py)은 별도 단계다.
6. [측정](../workers/avatar/app/speech_metrics.py)은 대기 중 눈을 뜬 21프레임을 기준으로 움직임을 비교한다. 40ms 구간의 PCM RMS가 .005 이상이면 활성, Eye_Blink_L이 1을 넘으면 깜빡임으로 정했다. 눈썹 20점의 세로 변화와 양안 개방도 단위는 각 눈 너비의 %, 깜빡임은 대기 개방도 대비 %p, 머리는 도다. 입꼬리는 코 아래점 대비 양쪽 높이를 얼굴 크기로 정규화한 뒤 대기 입 너비의 %로 나타냈다. 입 벌림과 곡률은 매 프레임 입 너비로 나눴다. 각도의 영상 추정과 투영에 의한 오차가 포함된다. 표본은 단일 대화의 네 답변이며 네 인물 모두 보정에 참여했다.

## 로컬 파일과 재현

원본·영상·로그·보정 계수는 모두 Git에서 제외한 `artifacts/speech/` 아래에 있다.

- `live2/trace.jsonl`과 `live2/names.txt`는 기록한 제어값과 채널 순서다. `in/clip.json`은 25fps에 맞춘 프레임별 입력, `in/original.wav`와 `in/speech.wav`는 같은 구간의 48kHz와 16kHz 오디오다.
- `cal-r1/`과 `cal-r2/`의 `*-profile.npz`는 인물별 변환 계수이고, `<인물>.npz`는 해당 대화에만 적용할 수 있는 보정값이다. `app.speech_fit.reuse_profile`로 계수를 재사용할 수 있다. 2차 결과를 재현하려면 같은 음성의 1차 Ditto 좌표도 입력한다.
- `Nala`, `Seoyeon`, `Doyun`, `Hana`별 `-Speech.mp4`와 `-Reference.mp4`를 만들었다. 웹을 다시 빌드했다면 `./scripts/sera_capture/stage_review.ps1`을 실행해 이전 실험 영상 5편과 발화 영상 8편을 로컬 배포 폴더에 복사한다. 이 폴더는 외부에 배포하지 않는다.

아래 명령은 저장소 루트에서 **기존 녹음으로 다시 렌더링**한다. 새 대화가 필요할 때만 [이전 실험](cogportrait-ditto-sera-20261218.md)처럼 연결 지점이 없는 별도 SERA 복사본 `tmp/u`, Windows James SDK와 Realtime 설정을 준비한다. `./scripts/sera_capture/capture_speech.ps1 -Name live3`를 실행하고 아래 `$u`를 `artifacts/speech/live3`로 바꾼다. 이 명령은 유료 대화 요청 4회를 보내며 답변은 매번 달라진다. 새로운 답변에도 발화 중 깜빡임이 포함됐는지 확인한다.

Docker 명령은 Ditto TensorRT 10 워커에만 사용한다. 해당 워커에 실험 모듈과 세 데모 인물이 있어야 한다. 로컬 `.venv`에는 NumPy, SciPy, Pillow, imageio-ffmpeg가 필요하다. `.venv-perception`에는 MediaPipe와 OpenCV, 로컬 `models/ditto/ditto_pytorch/aux_models/`에는 `face_landmarker.task`가 필요하다. `$p`와 `$remote`는 매번 빈 새 경로를 사용한다.

```powershell
$env:PYTHONPATH = 'workers/avatar'
$p = 'artifacts/speech/repeat'
$u = 'artifacts/speech/live2'
.venv/Scripts/python.exe scripts/sera_capture/prepare_speech.py $u "$p/in"
Copy-Item artifacts/cog/paired/0000.png "$p/in/nala.png"
.venv-perception/Scripts/python.exe -m app.speech_metrics "$p/in/clip.json" $u --measure
$worker = 'empathic-avatar-avatar-worker-trt10-1'
$remote = '/tmp/series3'
docker exec $worker mkdir $remote
docker cp "$p/in" "${worker}:$remote/in"

function Invoke-SpeechReplay([string]$tag) {
    $flags = @()
    $meter = @('--measure')
    if ($tag -eq 'probe') {
        $flags = @('--probe')
        $meter += '--probe'
    } elseif ($tag -ne 'baseline') {
        docker cp "$p/cal-$tag" "${worker}:$remote/cal-$tag"
        $flags = @('--residual',"$remote/cal-$tag")
    }
    docker exec $worker python -m app.speech_replay "$remote/in" "$remote/$tag" @flags
    if ($LASTEXITCODE) { throw "Failed replay $tag" }
    New-Item -ItemType Directory -Path "$p/$tag" | Out-Null
    docker cp "${worker}:$remote/$tag/." "$p/$tag"
    .venv-perception/Scripts/python.exe -m app.speech_metrics "$p/in/clip.json" $u "$p/$tag" @meter
    if ($LASTEXITCODE) { throw "Failed measurement $tag" }
}

Invoke-SpeechReplay baseline
Invoke-SpeechReplay probe
.venv/Scripts/python.exe -m app.speech_fit "$p/in/clip.json" $u "$p/probe" "$p/cal-r1" "$p/baseline"
Invoke-SpeechReplay r1
.venv/Scripts/python.exe -m app.speech_fit "$p/in/clip.json" $u "$p/probe" "$p/cal-r2" "$p/baseline" "$p/r1"
Invoke-SpeechReplay r2
.venv/Scripts/python.exe -m app.speech_metrics "$p/in/clip.json" $u "$p/baseline" "$p/r1" "$p/r2" --split test
.venv/Scripts/python.exe -m app.speech_visual "$p/in/clip.json" $u "$p/baseline" "$p/probe" "$p/cal-r2" "$p/r2" "$p/cal-visual"
Invoke-SpeechReplay visual
.venv/Scripts/python.exe -m app.speech_metrics "$p/in/clip.json" $u "$p/visual" --split test
.venv/Scripts/python.exe scripts/sera_capture/compare_speech.py "$p/in/clip.json" $u "$p/baseline" "$p/r2" $p
.venv/Scripts/python.exe scripts/sera_capture/compare_speech.py "$p/in/clip.json" $u "$p/r2" "$p/visual" $p --visual
./scripts/sera_capture/stage_review.ps1 -Speech $p
```

브라우저 검사는 Chrome과 Playwright가 있는 환경에서 `RIG_METHOD=cog`, `RIG_REVIEW=1`, `RIG_SPEECH=1`, `RIG_OUTPUT=artifacts/speech/browser`를 설정하고 `node scripts/sera_rig_e2e.cjs`로 실행했다. 인물·방식 전환 시 재생 위치 유지, 음소거 상태, 0.5배속 재생과 프레임 이동을 확인했다.
