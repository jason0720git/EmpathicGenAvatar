# 사진 한 장에서 SERA 동작을 어디까지 제어할 수 있나 · 2026-12-16

**현재 선택은 Ditto의 발화 구동과 영상 합성을 유지하고, 그 사이에 SERA의 얼굴·머리·눈 목표를 직접 적용하는 방식이다.** 세 얼굴에서 웃을 때 입이 벌어지는 문제를 줄였고 고개를 돌린 상태로 시선을 반대로 보낼 수 있었다. 한쪽 눈썹과 볼을 독립적으로 움직이는 능력, 두려움과 놀람을 구별하는 능력, 연속적인 경청에는 한계가 남는다. 이 기록의 범위는 사진 기반 Ditto TRT10이다. 3DGS·A2F는 [기존 구성](sera-live-20261216.md)을 그대로 쓴다.

## 바로 시험하기

1. [SERA 제어실](http://localhost:4173/?mode=rig)에서 인물을 선택한다. 왼쪽은 모든 제어값이 0인 기준 영상, 오른쪽은 지정한 목표를 반영한 영상이다. 둘 다 동일한 사진으로 Ditto가 생성한 512×512 프레임이다.
2. 기쁨 → 시범 표정 강도 → 입꼬리 올리기를 조절한다. 전체 초기화 후 좌우 회전을 10°로 고정하고 좌우 시선을 양 끝으로 옮겨 본다. 눈 확대로 위치를 확인한다. 깜빡임과 끄덕임은 프레임을 미리 생성한 뒤 25fps로 재생한다. 캡처는 목표 프레임을 PNG로 저장한다.
3. **이 설정으로 WAV 테스트 →** 에서 **SERA 설정으로 생성·재생**을 누른다. 음성에 따른 자동 머리 움직임은 잠그고 입은 음성을 따라간다. 눈 감기가 0이면 자동 깜빡임을 유지한다. 정지 화면 및 고정 WAV에는 대화 API가 필요 없다.
4. WAV나 [실시간 대화](http://localhost:4173/?mode=realtime)에서 **발화 중 얼굴·머리·시선 제어**를 열어 설정을 바꾼다. 한 번 깜빡이기, 한 번 끄덕이기, 자동 동작으로 복귀를 시험할 수 있다. 명령은 해당 발화에 적용된다. 실시간 대화는 기존 Realtime API를 사용한다.

## 구현 범위

비교 기준은 SERA-Unity main `12de9ef1e6f611f66badd3afe5c88103261a82e5` (2026-12-15)이며 경로는 `SharedPackages/com.etri.sera/Runtime` 아래다. [기존 v3](native8-expression-v3.md)부터 LivePortrait 계열의 21×3 잔차를 사용했고 [v5](expression-v5-smile-and-concurrency.md)에는 발음 보호와 제한된 입꼬리 움직임이 있었다. 새 코드는 이 위에 다음 제어를 추가한다.

| SERA 기준 | Ditto에 적용한 것 | 남은 차이 |
| --- | --- | --- |
| EmpathicBehavior/Expression/EmpathicEmotion.Trajectories.cs, EmpathicEmotion.cs | 안쪽 눈썹, 양쪽 바깥 눈썹, 눈썹 내림, 미간, 눈 크게·가늘게, 볼, 입꼬리 올림·당김의 10개와 시범 표정의 입꼬리 내림 1개. [계수와 포즈](../workers/avatar/app/sera_rig.py) | 각 입력은 잠재 좌표 몇 개에 동시에 작용한다. 눈꺼풀과 시선은 양안 공통이다. 턱 벌림, 코 찡그리기, 입 오므림·말아 넣기 등은 제외했다. |
| 시범 표정 10종 | 생각 중, 안심, 온화함, 걱정, 기쁨, 놀람, 슬픔, 화남, 두려움, 혐오의 지원 계수를 옮겼다. SERA의 Neutral은 약한 미소가 있어 ‘온화함’으로 표기했다. | 전체 초기화가 기준 얼굴이다. 동일한 계수에서도 원본 사진의 표정이 남는다. 특히 놀람·두려움, 화남·혐오, 슬픔·걱정이 가까워질 수 있다. |
| EmpathicEmotion.Companion.cs | 수동 입력 시 눈썹 0.16초, 다른 얼굴 동작 0.28초 시정수. 자동 표정은 PCM 시작과 에너지에 맞춰 부위별로 다른 진입·완화 곡선을 사용한다. 축하 시 눈썹, 볼, 입꼬리 순으로 진입한다. 자발적 놀람은 1.35초에 풀고 직접 요청한 시범은 유지한다. | 시점과 계수 일부는 이 렌더러에 맞춰 조정했다. Unity 프레임별 값 전체를 복제하지 않았다. 기존 감정 선택과 신뢰도 0.62 기준은 유지한다. |
| Base/BaseBlink.cs | 대기 1.4~2.4초, 발화 0.9~1.6초 간격, 25% 확률로 0.08~0.16초 뒤 추가 깜빡임. 25fps에서 0.16초 또는 0.24초 삼각 곡선. 폐안 시 동공과 개안 잔차를 감쇠한다. | 수동 눈 감기 값을 보내면 자동 복귀 전까지 그 값을 유지한다. 한 번 깜빡이기는 별도 이벤트다. 눈 한쪽만 감기는 지원하지 않는다. |
| 시선 및 고개 | 수동 시선에서 SDK의 자동 고개 추종을 건너뛰고 세로 시선의 눈꺼풀 변화와 비대칭 눈썹의 동공 이동을 보정한다. 발화 중 머리 잠금은 음성 구동 회전·이동을 0.32초 동안 줄인다. | 시선은 화면 기준 상대 위치다. 물리적 응시각, 카메라와 눈맞춤, 사용자 시선 추적의 정확도는 측정하지 않았다. |
| 수용 및 계속 말하기 신호 | 수용이 허용된 발화에 7°·0.62초 끄덕임. 짧은 쉼은 2.5°·0.25초 한 번, 이어 말하는 신호는 5°·0.4초 두 번, 간격 0.06초, 두 번째 진폭 82%. | 경청은 여전히 6개의 대기·반응 영상에서 선택한다. 자유롭게 연속 구동하는 경청 리그는 후속 과제다. |

[워커 합성](../workers/avatar/app/main.py)은 발음용 최종 좌표 6·12·17·19를 유지하고 14·20 변위의 크기를 0.010 이내로 제한한다. 기존 미소의 20번 세로 변위에 입 벌림이 커서 5번·14번을 함께 쓴다. 동공과 눈꺼풀은 실제 Ditto의 감은 눈 벡터와 합성한다. 같은 GPU를 공유하는 정지 프리뷰와 발화가 겹치면 프리뷰가 409를 받고 재시도한다. 기존 수동 감정 WAV 경로는 비교용으로 남겼다.

## 실제 캡처에서 측정한 범위

RTX 5090, TRT10, 고정 원본, 발화가 없는 동일 자세에서 한 번에 한 조건을 변경했다. 초기 2인 실험에서는 15개 점의 3축을 ±0.010씩 바꾼 180프레임과 기존 표정 30프레임을 검사했다. 이후 입·시선·눈썹·폐안을 반복 조정했다. 제공된 4개 인물 중 민준과 하나는 원본 파일 해시가 같아 최종 집계는 **서연·도윤·하나 각 119장, 총 357장**이다. 기준은 v5-neutral-0이다. 정지 프레임은 JPEG 저장 직전 RGB를 MediaPipe Face Landmarker로 측정했다. 브라우저는 실제 표시된 캔버스의 JPEG를 다시 측정했다.

### 얼굴

입꼬리 높이는 입술 중앙에서 양 끝의 평균 높이를 뺀 값, 입 벌림은 윗입술과 아랫입술 안쪽의 거리를 사용했다. 둘 다 해당 프레임의 입 너비로 나눴다. 눈 개방도는 각 눈의 세로 길이를 눈 너비로 나눈 뒤 양쪽을 평균했다. 표는 기준 대비 변화량이다. 세로 위치는 이미지 좌표를 썼고 미소 방향을 양수로 표시했다.

| 최대 명령 | 서연 | 도윤 | 하나 | 해석 |
| --- | ---: | ---: | ---: | --- |
| 기존 v5 기쁨, 입꼬리 / 입 벌림 | +.033 / +.079 | +.046 / +.071 | +.039 / +.065 | 복합 감정 프리셋 |
| Py-Feat mouthSmile, 입꼬리 / 입 벌림 | +.027 / +.041 | +.037 / +.029 | +.033 / +.019 | 공개 행렬의 양쪽 성분을 합산 |
| 신규 미소, 입꼬리 / 입 벌림 | +.038 / +.002 | +.056 / −.002 | +.038 / +.002 | 새 입꼬리 단독 명령. 입 벌림 변화의 절댓값은 모두 .0025 미만 |
| 입꼬리 내림 | −.060 | −.041 | −.051 | 입꼬리 높이 |
| Py-Feat eyeWide / eyeSquint | −.0004 / −.392 | −.0061 / −.282 | −.0008 / −.356 | 같은 좌표에 직접 적용했을 때 크게 뜨기는 거의 변화가 없고 가늘게 뜨기는 폐안에 가까움 |
| 신규 눈 크게 / 가늘게 뜨기 | +.077 / −.065 | +.112 / −.085 | +.082 / −.075 | 개방도가 서로 반대 방향으로 변함 |
| 안쪽 눈썹 올림 / 내림 | +.352 / −.235 | +.451 / −.322 | +.378 / −.263 | 양쪽 안쪽 눈썹과 눈 안쪽 끝의 거리 각각을 눈 너비로 나눠 합산 |
| 왼쪽 눈썹 끝 / 반대쪽 동반 이동 | +.050 / +.023 | +.027 / +.001 | +.045 / +.021 | 같은 쪽 눈 바깥 끝에서 잰 상대 거리 |
| 오른쪽 눈썹 끝 / 반대쪽 동반 이동 | +.026 / +.008 | +.044 / +.007 | +.038 / +.005 | 작은 쪽 입력에서는 변화가 잘 안 보일 수 있음 |

11개 동작 × 3명 모두 0 → 0.5 → 1에서 지정 지표가 의도한 방향으로 순차 변화했다. 미간 간격 변화는 양쪽 눈 바깥 끝 사이 거리의 0.9~1.4%로 작다. 볼 올리기는 눈 개방도 감소(.032~.040), 입꼬리 당기기는 입꼬리 높이 증가(.025~.036)를 대리 지표로 썼다. 이 두 지표로는 볼의 부피나 보조개, 웃음과의 독립성을 증명할 수 없다. 한쪽 눈썹 동작에서 남은 수평 동공 이동은 최대 눈 너비의 1.9%였다.

### 고개, 시선, 깜빡임

| 입력 | 관측값 |
| --- | --- |
| 좌우 ±12°, 상하 ±10°, 기울기 ±6° | MediaPipe 변환행렬에서 구한 기준 대비 각도 변화의 절댓값은 순서대로 7.66~9.11°, 5.40~7.27°, 5.03~5.50°. 끄덕임 7°의 정점은 3.80~4.63°. |
| 정면에서 좌우와 상하 끝값 | 눈꼬리 축에 투영한 홍채 중심이 왼쪽 6.3~8.4%, 오른쪽 7.7~9.1%, 위 4.1~4.7%, 아래 2.4~4.4%만큼 이동했다. 분모는 각 눈의 너비다. |
| 고개를 −10°와 +10°로 각각 고정하고 왼쪽 → 가운데 → 오른쪽 | 3명 × 2방향 전부 순서가 유지됐다. 양 끝 홍채 위치의 차이는 눈 너비의 16.3~22.5%였다. |
| 놀람과 측면 시선 위에서 눈 감기 | 120ms에 눈 개방도가 서연 95.0%, 도윤 85.7%, 하나 94.4% 감소하고 240ms에 복귀했다. 폐안 부근의 랜드마크 오차 때문에 눈꺼풀의 실제 접촉률은 알 수 없다. |

### 발화 중 제어

Chrome에서 서연의 기쁨·왼쪽 시선·머리 잠금을 고정 WAV에 전달했다. 최종 실행에서 240~6640ms의 표시 프레임 161장을 40ms 간격으로 수집했다. 5개 명령 모두 적용됐고 대체 프레임과 페이지 오류는 없었다. 재생 시작 이후 선행 생성 한도를 800ms에서 480ms로 줄였고 시작 전 한도는 1200ms로 유지했다.

| 동작 | 첫 적용 PTS | 조작에서 해당 화면까지 | 관측 |
| --- | ---: | ---: | --- |
| 제어실 설정 | 0ms | 시작 전 전송 | 고개 잠금과 음성 입 모양 병행 |
| 깜빡임 | 1640ms | 421ms | 양안 평균 개방도 .388 → .068 → .381 |
| 끄덕임 | 2600ms | 390ms | 전후 구간 대비 정점 부근 pitch 중앙값 +4.20° |
| 오른쪽 시선 | 3720ms | 518ms | 눈 너비 기준 홍채 위치 .434 → .600 |
| 자동 복귀 | 4840ms | 420ms | 홍채 위치 .511 |

시간은 명령 전송부터 `control.applied`의 미디어 시각 이상인 첫 화면까지다. 변화가 끝나는 시간은 더 길다. 이전 반복의 네 시간은 각각 421, 397, 516, 432ms였다. 마지막 발화의 입 벌림 범위는 검사 구간에서 .004~.334였다. 음소별 동기 오차나 사람의 자연스러움 평가는 수행하지 않았다.

별도 Realtime 텍스트 대화에서 본인 합격에 축하 0.8과 수용 끄덕임, 친구 합격과 본인 불합격이 섞인 문장에 위로 0.9와 끄덕임 생략을 확인했다. 강한 놀람 시범 요청에는 놀람 0.8을 선택했다. 각각 비디오 패킷 180·537·147개와 종료 신호를 받았다. 워커의 합성 전 표정 기록에서 720ms 입꼬리 좌표 14의 세로 값은 축하 −.0099, 위로 +.0050이었다. 놀람 시범의 눈꺼풀 좌표 13은 320·720·1240·2000ms에 +.0048을 유지했다. 이 수치는 내부 제어값이다. 사용자 마이크·카메라, Unity와 동시 촬영한 동작 일치율, 독립적인 평가자 감정 분류는 이번 측정에서 제외했다.


## 기술 재검토

평가 질문은 사진 한 장에서 발음 도중에도 SERA가 지정한 부위·방향·시점으로 움직이고 자동 동작으로 돌아올 수 있는가이다. 아래 논문과 배포본의 속도는 저자 측정이며 실행 장비, 입출력, 지연 정의가 다르다. 이 PC에서는 Ditto와 Py-Feat의 공개 변환 행렬만 직접 시험했다.

| 근거 및 시점 | 제어와 시간 근거 | 이용 조건과 판단 |
| --- | --- | --- |
| [Ditto v3](https://arxiv.org/html/2411.19509v3) 2025-04-30, [LivePortrait](https://arxiv.org/abs/2407.03168) 2024-07 | Ditto는 음성 모션과 렌더링 사이에서 키포인트를 바꿀 수 있다. 논문 표 6의 온라인 얼굴 합성은 A100에서 첫 프레임 385ms, RTF 0.895다. LivePortrait는 RTX 4090에서 12.8ms/프레임을 보고했다. | [Ditto 코드](https://github.com/antgroup/ditto-talkinghead) Apache-2.0, [LivePortrait 제어 예제](https://github.com/KlingAIResearch/LivePortrait/blob/main/src/gradio_pipeline.py) MIT. 가중치·InsightFace 등은 별도 조건. 음성 입 모양과 상안면 제어를 합성할 수 있어 현재 채택했다. |
| [Py-Feat Generator 0.1.2](https://pypi.org/project/pyfeat-generator/0.1.2/) 2026-12-07 | [AU·ARKit 변환](https://github.com/cosanlab/pyfeat-generator/blob/main/src/pyfeat_generator/liveportrait/au_map.py)은 계수에 선형 맵을 곱해 21×3 좌표를 얻는다. M5 Max 편집 환경 약 30fps. | [공개 맵](https://huggingface.co/py-feat/pyfeat-generator-liveportrait-maps) MIT. 8개 동작을 같은 Ditto 합성기에 직접 넣었다. 위 표처럼 눈과 입의 편차가 커서 계수를 제품에 포함하지 않았다. 이 시험의 범위는 행렬 이식이며 Py-Feat 전체 렌더러의 성능은 평가하지 않았다. |
| [CogPortrait](https://arxiv.org/html/2605.28056v1) 2026-05-27 | 눈썹·눈꺼풀·깜빡임 AU 10개, 시선 4개, 머리 3축을 62개 키포인트로 변환한다. 논문의 25fps 전처리 조건에서 실시간 성능을 알 수 없다. | 지연·GPU·배포 라이선스 미확인. **상안면 제어의 다음 비교 대상**이다. SERA가 이미 의도를 정하므로 시간별 목표와 랜드마크 변환을 우선 비교한다. 입 모양은 별도 구동이 필요하다. |
| [AVTR-1](https://arxiv.org/html/2609.22913v1) 2026-09-19 | 두 음성 흐름으로 발화·경청을 이어간다. LivePortrait 표현 39개 좌표와 회전 3축. A100에서 5프레임 요청 91ms. | [코드](https://github.com/avaturn-live/avtr-1) PolyForm Noncommercial 1.0.0, [가중치](https://huggingface.co/avaturn-live/avtr-1) 승인형 Community License. **경청 전환의 다음 비교 대상**이다. 외부에서 눈·입·시선 각각을 지정하는 능력은 미확인이다. |
| [AUAnimation v2](https://github.com/weimengting/AUAnimation#au-sequences) 2026-12 검토 | DISFA AU 12개를 CSV로 지정하고 FLAME을 거쳐 합성한다. 64프레임·20fps 클립 시험, 실제 처리 시간과 GPU는 미확인. 저자도 AU6·15·17과 입안 결함을 기록했다. | [모델](https://huggingface.co/mengtingwei/AUAnimation) 이용 조건은 별도 확인이 필요하며 DECA와 DiffusionRig에 비상업 제약이 있다. 오프라인 표정 비교용이다. |
| [IUFace](https://arxiv.org/html/2611.39332v1) 2026-11-29 | AU 35차원과 음성을 입력한다. 논문 표 3에서 A100 80GB로 81프레임에 816.59초가 걸렸다. | 코드·가중치 라이선스 미확인. 복합 AU의 표현력을 비교하기에는 유용하나 현재 속도로 대화 중 명령을 반영하기 어렵다. |

다음 실험의 우선순위는 인물별로 눈썹·눈·입의 반응을 측정해 반대쪽 동반 움직임을 줄이는 것이다. 그 다음에는 같은 SERA 명령과 같은 음성을 Unity와 사진 기반 아바타에 주고 시점 오차, 비목표 부위 이동, 음소별 입 닫힘, 모델 정보를 가린 상태에서 평가자가 구별한 표정을 함께 비교한다. 발화·경청 전환이 주요 병목이면 AVTR-1과 기존 캐시를 교차 비교한다. 후보별 추가 근거는 [최초 기술 검토](sera-avatar-review-20261216.md)에 있다.

## 코드에서 지정하기

준비된 로컬 서버에서 다음 예를 실행하면 기준 자세에 기쁨, 한쪽 눈썹, 머리 회전과 반대 방향 시선을 조합한 JPEG를 얻는다. `muscles`의 모든 키는 [Muscles](../workers/avatar/app/sera_rig.py)에 정의되어 있다.

```python
from pathlib import Path
import httpx

with httpx.Client(base_url="http://localhost:4173", timeout=45) as client:
    poses = client.get("/api/ditto/poses").raise_for_status().json()
    target = {
        "muscles": {**poses["SharedJoy"], "brow_outer_up_left": 0.7},
        "head": {"yaw_deg": 10, "pitch_deg": 0, "roll_deg": 0},
        "gaze": {"x": 1, "y": 0}, "closure": 0,
    }
    response = client.post("/api/avatars/demo-seoyeon/rig", json=target)
    response.raise_for_status()
    Path("artifacts").mkdir(exist_ok=True)
    Path("artifacts/joy.jpg").write_bytes(response.content)
```

발화 중에는 해당 턴의 기존 TRT10 WebSocket에 아래와 같은 메시지를 **각 동작 시점에 하나씩** 전송한다. 즉시 연속 전송하면 다음 프레임 전에 새 목표가 덮어쓸 수 있다. `seq`는 연결 내에서 계속 증가시킨다.

```jsonl
{"type":"control","seq":1,"muscles":{"brow_inner_up":0.4,"mouth_smile":0.6},"lock_head":true,"head":{"yaw_deg":10},"gaze":{"x":1,"y":0}}
{"type":"control","seq":2,"gesture":"blink"}
{"type":"control","seq":3,"gesture":"nod"}
{"type":"control","seq":4,"gaze":{"x":-0.8,"y":0.3}}
{"type":"control.reset","seq":5}
```

- 동작과 눈 감기는 0~1이다. 시선은 −1~1이며 양수가 화면 오른쪽과 위다. 머리 입력 범위는 좌우 ±12°, 상하 ±10°, 기울기 ±6°다. 양수는 화면 왼쪽으로 회전, 아래로 숙이기, 시계 방향 기울기다.
- 각 새 `muscles`는 얼굴 전체를 교체하며 생략한 동작은 0으로 돌아간다. 기존 `expression`·`intensity`와 동시 지정은 거절한다. `head`나 `gaze`를 보낼 때는 유지할 축도 함께 보낸다. 생략한 그룹은 직전 목표를 유지한다.
- `control.received`는 접수, `control.applied`는 첫 생성 프레임과 PTS다. 화면 재생 시각과 비교해야 한다. 재생 중에는 브라우저가 기존 `playback` 피드백을 전송한다. [메시지 처리 코드](../workers/avatar/app/live_controls.py)와 [실제 브라우저 예](../apps/web/src/LiveControls.tsx)를 참조한다.

## 검증 재실행

준비된 TRT10 개발 워커에서 실행한다. 같은 GPU의 대화 작업이 끝난 뒤 별도 출력 경로를 사용한다. 아래의 Docker 명령은 Ditto용이다. 기본 검사는 추가 변환 행렬 없이 인물당 111장을 만든다. `--sweep`은 축별 탐색, `--maps /tmp/bs_sym_region.npz`는 Py-Feat 8종 추가 비교다. 실험용 [파일](https://huggingface.co/py-feat/pyfeat-generator-liveportrait-maps/resolve/adab3064fbd9d8d3cb48a5d81ccb2f0cf542534b/bs_sym_region.npz)의 SHA-256은 `98086ccdce4e985390fd4d5951926f1f60daabd5c5dda064a9d04f3e5f1b496a`다.

```powershell
$worker = "empathic-avatar-avatar-worker-trt10-1"
New-Item -Type Directory -Force artifacts/rig-audit
docker exec $worker python -m app.audit_sera --output /tmp/rig-audit --avatars demo-seoyeon demo-doyun demo-hana
docker cp "${worker}:/tmp/rig-audit/." artifacts/rig-audit
.venv/Scripts/python.exe scripts/check_sera_captures.py artifacts/rig-audit/demo-seoyeon artifacts/rig-audit/demo-doyun artifacts/rig-audit/demo-hana
```

브라우저 검사는 Chrome, Node에서 불러올 수 있는 Playwright, MediaPipe와 cv2가 있는 분석 환경 및 Face Landmarker 모델이 필요하다. 초기 선택 인물은 서연이다.

```powershell
$env:RIG_OUTPUT = "artifacts/rig-browser"
node scripts/sera_rig_e2e.cjs
.venv-perception/Scripts/python.exe workers/avatar/app/audit_sera.py --web --output $env:RIG_OUTPUT
.venv/Scripts/python.exe scripts/check_sera_captures.py $env:RIG_OUTPUT
```

[회귀 검사](../scripts/check_sera_captures.py)는 방향성, 입 벌림 부작용, 복귀, 고개와 시선 조합, 실제 발화 중 움직임을 검사한다. 이번 결과는 정지 63개와 발화 4개 통과다. 임계값은 현재 데모용으로 정한 개발 기준이다. 카탈로그 밖의 인물과 음성에서는 원본 캡처를 함께 확인한다. 캡처·음성·로그·변환 행렬은 저장소에 포함하지 않는다.
