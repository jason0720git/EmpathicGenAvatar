# 공감형 Video chat에 어떤 3DGS 아바타가 맞는가

2026-12-28 KST · EmpathicGenAvatar · 3DGS 기술 검토 · 기준 코드 `d905479`

## 추천

**세라 한 장으로 다시 시작한다면 UIKA를 먼저 실행하고, 표정 제어 품질은 Kirschstein 팀의 FlexAvatar FLEX-1을 우선 검증한다.** 실제 촬영할 수 있는 상담사라면 **FlashAvatar에 HyperGaussians를 적용하는 개인화 경로**를 먼저 택한다. 두 경우 모두 음성 발음은 현재 James, 공감 행동은 SERA가 맡고, 아바타별로 안구·눈꺼풀·턱·목을 변환한다. 현재 Ditto는 같은 얼굴을 쓰는 실시간 비교 기준으로 유지한다.

| 당장 결정할 일 | 선택 | 선택이 바뀌는 조건 |
|---|---|---|
| 현재 경청·발화 제어를 확인한다 | [306 실시간](http://127.0.0.1:5174/gaussian)에서 제어부터 확인하고 [저장된 LAM](http://127.0.0.1:5174/gaussian?avatar=lam)과 [리그 검사](http://127.0.0.1:5174/gaussian/rig-check)로 눈·입 문제를 구분 | 306은 다른 사람이다. 세라의 외모를 평가할 때는 같은 사진으로 새 자산을 만든다. |
| 세라·H05 사진에서 생성 비용과 이식 가능성을 확인한다 | 보정 없는 LAM을 재생성하고 **UIKA**를 동일 입력으로 비교 | 안구·입·어깨 결함이 남으면 생성 속도만으로 선택하지 않는다. |
| 한 장에서 공감 표정과 시선의 제어 폭을 넓힌다 | **FlexAvatar FLEX-1**의 별도 눈 회전·눈꺼풀·목 입력을 직접 구동 | 실제 폐안과 시선 분리가 실패하거나 프레임 시간이 부족하면 UIKA의 국소 보정과 비교한다. |
| 본인 동의와 권리가 확인된 다양한 표정의 단안 영상이 있다 | **FlashAvatar → 같은 추적으로 HyperGaussians** | 눈·치아 세부가 좋아져도 발음·시선이 악화되면 기본형을 유지한다. 다시점 촬영이 있다면 GaussianAvatars도 개인별로 학습한다. |
| 배포 가능한 장기 리그가 필요하다 | **GNM Head v4 + 별도 Gaussian 외형**의 구현 비용과 권리를 검토 | 재구성·재질·바인딩·역변환기가 추가로 필요하다. 상용 권리가 검증된 완제품으로 간주하지 않는다. |

[9월 검토](gaussian-next-generation-review-20260929.md)의 CAP4D는 맞춤 추적 자산이 여전히 부족하고, [12월 16일 검토](sera-avatar-review-20261216.md)의 UIKA는 빠른 복원에 유리하다. 이번에 확인한 **UIKA 저자의 안구·어깨 제약 설명**과 **FLEX-1 및 FlashAvatar의 실제 눈꺼풀 입력 코드** 때문에 빠르게 생성하는 후보와 공감 제어가 유망한 후보의 순위를 나눴다.

### 범위와 근거

어깨 위 상담 화면에서 말하지 않을 때의 경청, 말할 때의 정서와 한국어 발음, 상대의 끼어들기를 우선했다. 몸은 기존 대기·제스처 루프를 유지하는 전제다. 사진 한 장, 복수 관측, 인물별 영상, 다시점 촬영, 표정 조건부 렌더링, 음성·양방향 모션, 눈·구강 리그를 나눠 확인했다. 정적 장면 복원, 전신 전용 기술과 제어 인터페이스를 확인할 수 없는 동영상 서비스는 교체 후보에서 제외했다.

자료는 아래 링크의 논문·보충자료, 저자 구현·이슈, 모델 카드와 이 저장소의 코드·기존 기록이다. 표의 논문 수치는 각 저자 환경의 결과다. 미확인은 공개 근거를 찾지 못한 항목을 뜻한다. **새 모델 다운로드·학습·렌더·대화 실험은 하지 않았다.** 향후 연구 순서를 제안하며 배포 대상으로 선정한 모델은 없다.

## 1. 현재 동작과 이 PC에서 확인한 범위

| 경로 | 실제 구현 | 확인한 한계 |
|---|---|---|
| [Video Realtime](http://localhost:4173/?mode=realtime) | [App.tsx](../apps/web/src/App.tsx)에서 `ditto_realtime_trt10`을 선택한다. Realtime 음성 → Ditto의 음성 기반 모션·입 모양 → 원본 특징을 변형해 프레임 합성 → 음성과 JPEG를 같은 25Hz 시간축으로 재생한다. [세라](sera-portrait-motion.md)의 내부 ID는 `demo-seoyeon`이다. | [LivePortrait 계열 21×3 잔차](native8-expression-v3.md), [발음 보호](expression-v5-smile-and-concurrency.md), [11개 얼굴 동작과 눈·고개 제어](ditto-sera-rig-20261216.md)가 이미 있다. 잠재 좌표가 여러 부위에 영향을 주고 경청은 미리 만든 클립의 영향을 받는다. 이 경로의 입 모양은 Ditto가 만든다. |
| [사진 기반 LAM-20K](../workers/gaussian/generate.py) | 사진에서 한 번 생성 → [메시·표정 변형을 담은 ZIP](../workers/gaussian/export_asset.py) → [브라우저 WebGL](../apps/web/src/gaussian/renderer.ts). 이름이 있는 ARKit 계수와 머리뼈를 조작한다. | [기존 무보정 실험](gaussian-baseline-cap4d-execution-20260929.md)에서 Emma·서연 각 20,018개 Gaussian. 웹에서 깜빡임 1이 GPU에 전달돼도 안구가 보였다. 공식 Python 렌더에서도 크게 벌린 입 안이 평면적인 살색이었다. 두 현상의 관찰 경로가 다르다. |
| [GaussianAvatars 306](../workers/gaussian/official_live.py) | [공개 학습 인물](https://github.com/ShenhanQian/GaussianAvatars) 89,021개 Gaussian을 FLAME 삼각형에 연결한다. 8041 GPU 워커가 매번 렌더하고 [웹](../apps/web/src/gaussian/officialRenderer.ts)은 JPEG 한 장씩 요청·표시한다. 요청 간격 목표는 약 33ms다. | 턱·표정 변환은 근사치이며 눈꺼풀에 1.65배 보정이 있다. 안구는 좌우에 동일한 회전을 주고 목 아래는 고정한다. 개별 안구의 수렴과 독립 혀 제어는 구현되지 않았다. |

**로컬 상태 확인.** RTX 5090 한 대(32GB급)에서 4173 Realtime과 5174의 3DGS 세 경로가 HTTP 200을 반환했다. 8000 API는 remote·OpenAI Realtime, 8030은 LAM-20K 생성 준비·대기, James v2.3.1 모드 7 준비·시작 검사 48프레임, 8041은 306과 목 고정 드라이버 준비를 보고했다. 진행 중인 사용자 통화나 실제 화면 품질까지 증명하는 검사는 아니다. 재확인에는 [Video 상태](http://127.0.0.1:8000/api/health), [3DGS 상태](http://127.0.0.1:8030/gaussian-api/health), [306 상태](http://127.0.0.1:8041/health)를 쓴다. 3DGS 세션에는 음성과 전사가 로컬 저장된다.

**인물 혼동 주의.** [최근 H05 연구](face06j.md)는 사전 편집 영상과 미래 프레임까지 활용한 두 번의 렌더로 15문답을 비교했다. 짧은 ‘부’와 깜빡임은 미해결이다. H05는 오프라인 비교 인물이다. 현재 3DGS 목록 16건과 로컬 `data/gaussian/avatars/*/source.png` 15개를 점검했다. 이미지 크기와 디코딩한 RGB 바이트가 `default-sera-avatar.png` 또는 `call-H05.png`와 일치한 경우는 각각 0건이다. 크롭·재인코딩된 동일인의 존재 여부는 이 검사로 알 수 없다. 특히 LAM의 서연을 현재 세라와 같은 입력으로 집계할 수 없다.

### 지금 병목을 어디서 찾아야 하는가

- **입과 눈의 형상.** [구강 분석](gaussian-live-306-and-mouth-analysis-2026-09-29.md)에서 LAM 활성 설정은 치아·구강 메시가 꺼져 있었고 과거 인공 구강 890개는 숨긴다. 보이지 않던 치열·혀의 운동을 색 마스크로 복구할 수는 없다. [306 목 보정](gaussian-sobia-306.md)은 15° 숙임에서 어깨 검증점 9,012개를 고정한 사례다. 다른 아바타에는 그 경계와 가중치를 다시 정해야 한다.
- **입력 변환.** 306은 ARKit 52개 변형을 5,023개 정점에서 FLAME 표정 100개와 턱 회전 3축으로 선형 근사한다. 이번 8041 상태 응답의 채널별 평균 정점 잔차는 `jawOpen` 0.837mm, `mouthClose` 0.600mm, `eyeBlinkLeft/Right` 0.235/0.198mm였다. 전체 정점 평균으로는 입술 접촉이나 안구 노출을 판정할 수 없다. 눈 방향은 이 피팅을 끄고 안구 관절에 직접 넣는다.
- **시간.** [12월 16일 306 실시간 두 사례](sera-live-20261216.md)에서 첫 음성→첫 모션은 4,500→4,578ms와 4,360→4,438ms였다. [서버 타이머](../apps/api/app/gaussian_main.py)의 차이는 두 번 모두 78ms다. 대부분의 대기가 첫 음성 이전에 있었고 표시까지는 추가 시간이 든다. 같은 기록의 LAM WAV 첫 모션 469·531ms는 대화 생성을 생략했다. [11월 Ditto 발화 중 조작→화면 721~817ms](sobia-live-controls-20261106.md)와도 시작점이 다르다. SDK 60Hz, GPU 렌더 FPS, 화면 FPS, 턴 지연은 따로 측정해야 한다.

## 2. 생성 방식 비교

### 사진 한 장 또는 소수의 일관된 사진

대화 중 매 프레임 신경망을 얼마나 쓰는지도 선택 기준이다. LAM과 UIKA는 생성한 3D 자산을 스키닝으로 움직일 수 있다. FLEX-1은 매번 표정에 맞는 Gaussian 속성을 계산하므로 신경망 추론 비용이 계속 든다. CAP4D와 FlexAvatar++는 아바타를 만들 때 다각도 이미지를 합성한다. 원본에 없던 얼굴 부분을 생성하는 과정까지 피하려면 동의받은 실제 다각도·다표정 촬영으로 관측 범위를 늘리는 편이 적합하다.

| 후보·공개 시점 | 입력과 제어 | 저자 근거와 한계 | 구현·권리 및 추천 용도 |
|---|---|---|---|
| [LAM-20K · SIGGRAPH 2025](https://github.com/aigc3d/LAM) | 한 장, FLAME 기반 변형, [웹 SDK](https://github.com/aigc3d/LAM_WebRender)의 이름 기반 입력 | 공개 표의 생성 1.4초, 변형·렌더 A100 562.9fps. [논문](https://arxiv.org/html/2502.17796v2)은 혀·동적 주름·중립화 한계를 기술 | 코드 Apache-2.0. [가중치 파일](https://github.com/aigc3d/LAM/blob/master/LICENSE_WEIGHT)은 CC BY-NC 4.0, [카드](https://huggingface.co/3DAIGC/LAM-20K)의 CC BY와 Apache 표기와 충돌한다. 기존 웹·사진 기준으로 유지하고 비상업 연구 범위에서 취급 |
| [UIKA · CVPR 2026](https://arxiv.org/html/2601.07603v3) | 1~여러 장, 참조 영상에서 뽑은 프레임. 참조 카메라·포즈 추정 없이 표준 FLAME 2023과 선형 스키닝으로 구동 | 부록 S2의 시점 의존 처리 1장 1.96초, 4장 3.57초. 이후 스키닝 3ms와 렌더 2ms. 본문 220fps, 해당 GPU 미확인. 미세 표정·혀 한계 | [코드](https://github.com/robbyant-research/UIKA)와 [가중치](https://huggingface.co/Yuukki/UIKA) MIT, 제3자 자산 별도. **사진 생성 첫 비교** |
| [FlexAvatar · Kirschstein 외, CVPR 2026](https://arxiv.org/html/2512.15599v2) | 한 장부터 인물 코드를 피팅하고 매 표정에서 Gaussian 속성을 디코딩한다. FLEX-1에 눈·눈꺼풀·턱·목·전역 자세 입력이 있다. | 한 장 200회 피팅, 전처리 포함 생성 2분. RTX 3090 추론 메모리 1.7GB, 애니메이션·렌더 20fps. 조명이 고정되고 혀에 한계 | [코드·체크포인트 안내](https://github.com/tobias-kirschstein/flexavatar), [코드 CC BY-NC 4.0](https://github.com/tobias-kirschstein/flexavatar/blob/main/LICENSE). Pixel3DMM 필요. **사진에서 제어 품질 첫 후보** |
| [FastAvatar · ICLR 2026](https://arxiv.org/html/2508.19754v2) | 1장~영상의 실제 관측을 합치고 FLAME으로 구동 | [FFAvatar 표 S2의 재측정](https://arxiv.org/html/2606.30347v2)에서 RTX 4090D 1장 2.6초·339fps, 16장 25.1초·51fps. 원 논문은 평균 방향으로 쏠리는 시선과 혀·주름 한계를 보고 | [코드](https://github.com/TyrionWuYue/FastAvatar)·[카드](https://huggingface.co/TyrionWuY/FastAvatar) Apache-2.0, 의존 자산 별도. 실제 복수 관측의 효용 비교 |
| [CAP4D · CVPR 2025](https://github.com/felixtaubner/cap4d) | 소수 참조 → 표정·시점 조건부 이미지 생성 → 인물별 Gaussian 학습 | 생성에 수시간, 저자 권장 시스템 RAM 64GB 초과. 로컬에 `vendor/CAP4D/data/assets/flame/flame2023_no_jaw.pkl`이 없다. [선행 기록](gaussian-baseline-cap4d-execution-20260929.md)도 맞춤 추적과 최종 생성은 미완료 | [CC BY-NC 4.0](https://github.com/felixtaubner/cap4d/blob/main/LICENSE). 추적 자산과 일관성 확인 후 품질 상한 비교 |
| [FlexAvatar++ · Peng 외, 2026-12](https://arxiv.org/html/2612.23969v2) | 한 장 → 동일 표정 다각도 영상 합성 → 정적 인물과 FLAME UV 위치 기반 동적 잔차 분리 | 13프레임 구성에서 80GB GPU 한 대로 다각도 생성 약 7분, 정적 복원 1초 미만. PICO 4 Ultra의 10.9ms와 5.2ms는 모션망과 디코더 각각의 시간. 5090에서 생성 가능 여부 미확인 | [프로젝트](https://pengc02.github.io/flexavatarpp/)에서 실행 가중치와 사용 조건 미확인. 동명 [Peng 팀 CVPR 연구](https://pengc02.github.io/flexavatar/index.html)의 확장으로 위 FLEX-1과 별개. 출시 시 재검토 |

#### 같은 논문 안에서만 비교한 세 가지 결과

1. [UIKA 표 2](https://arxiv.org/html/2601.07603v3) 단안 자기 재연에서 LAM→UIKA의 표정 거리 AED는 0.104→0.055, 자세 거리 APD는 0.112→0.056이다. 교차 재연 AED는 0.126→0.114로 변화가 작아진다. 영상에서 추정한 거리이며 방향을 지정한 시선 성공률은 알 수 없다.
2. [Kirschstein 팀 표 3](https://arxiv.org/html/2512.15599v2) Ava256 단일 입력에서 LAM→FlexAvatar의 지각 거리 LPIPS는 0.399→0.265, 얼굴 유사도 CSIM은 0.411→0.695다. 5명 × 10표정 × 4시점으로 **독립 인물은 5명**이다. [저자 저장소](https://github.com/tobias-kirschstein/flexavatar)에서 이 평가의 재현 코드는 미공개로 안내한다. 공개 FLEX-1의 실측치로 인용하지 않는다.
3. [Peng 팀 FlexAvatar++ 표 II](https://arxiv.org/html/2612.23969v2) FaceCap 자기 재연에서 UIKA→FlexAvatar++의 CSIM은 0.6459→0.8605, 교차 재연 AED는 0.0893→0.0845다. 신원 개선에 비해 교차 표정 거리의 변화는 작다. 세 논문의 데이터·평가기가 달라 이 숫자를 연결한 전체 순위는 만들지 않았다.

#### 왜 UIKA와 FLEX-1을 나눠 시험하는가

- [UIKA 모션 로더](https://github.com/robbyant-research/UIKA/blob/master/uika/runners/infer/motion.py)는 `expr, rotation, neck_pose, jaw_pose, eyes_pose, translation`을 받는다. 독립 눈꺼풀 입력은 이 필수 목록에 없다. [저자 답변](https://github.com/robbyant-research/UIKA/issues/2)에서도 안구·혀 동작, 머리와 어깨 분리, LAM WebRender 연결의 미비를 설명한다. 우선 고정 카메라와 루트 고정 조건의 공식 렌더 결과를 확인한다.
- [FLEX-1 설정](https://github.com/tobias-kirschstein/flexavatar/blob/main/models/FLEX-1/dataset_config.json#L19-L26)과 [GUI 코드](https://github.com/tobias-kirschstein/flexavatar/blob/main/scripts/run_gui.py#L425-L486)의 135차원 구성은 표정 100, 양안 회전 12, 눈꺼풀 2, 목·턱·전역 회전 각 6, 이동 3이다. 기본 GUI는 두 눈과 두 눈꺼풀에 각각 같은 값을 쓰며 목 회전과 전역 회전도 함께 기록한다. **구분된 입력이 실제로 구분된 움직임을 만드는지** 확인하려면 GUI 아래에서 한 축씩 자극해야 한다. 중립 회전은 항등행렬에서 변환한다.
- [UIKA 자산 목록](https://github.com/robbyant-research/UIKA/blob/master/install/prepare_assets.md)은 약 4.6GB 체크포인트와 부속 자산, 일반 `flame2023.pkl`과 마스크를 요구한다. 현 LAM과 306 디렉터리의 같은 이름 파일은 SHA-256이 같았다. 출처와 사용 범위, UIKA 호환성은 별도 확인한다. [FLEX-1 학습 표현](https://github.com/tobias-kirschstein/flexavatar/issues/1)은 FLAME 2020이다. [맞춤 전처리](https://github.com/tobias-kirschstein/easy-pixel3dmm)는 추가 모델을 요구할 수 있다. 현재 `vendor/`와 `models/`에서 FLAME 2020 `generic_model.pkl`을 찾지 못했다. 공식 예제 피팅과 세라 맞춤 피팅의 준비 상태를 구분한다.
- 두 저장소의 예시 설치에는 CUDA 11.8 계열 패키지가 있다. 현재 5090용 PyTorch·래스터라이저 호환성은 독립 워커에서 확인해야 한다. UIKA는 복원 결과, FLEX-1은 인물 코드를 캐시하고 매번 필요한 변형·디코딩만 수행하는 방식을 제안한다. 기존 306의 전송·표시 부분을 먼저 재사용한다. LAM ZIP으로 변환하는 작업은 공식 출력과의 차이가 확인된 뒤에 검토한다.

### 인물별로 촬영하거나 학습할 수 있는 경우

| 후보 | 무엇을 제어할 수 있는가 | 비용·공개 조건과 우선순위 |
|---|---|---|
| [FlashAvatar · CVPR 2024](https://github.com/USTC3DV/FlashAvatar-code) | [변형 코드](https://github.com/USTC3DV/FlashAvatar-code/blob/main/src/deform_model.py#L91-L117)가 표정·턱·안구·눈꺼풀을 받고 [FLAME 확장](https://github.com/USTC3DV/FlashAvatar-code/blob/main/flame/flame_mica.py#L209-L220)이 좌우 눈꺼풀 정점을 따로 바꾼다. 머리 자세와 어깨 연결은 별도 검증 | [단안 영상 1~3분 사례](https://openaccess.thecvf.com/content/CVPR2024/papers/Xiang_FlashAvatar_High-fidelity_Head_Avatar_with_Efficient_Gaussian_Embedding_CVPR_2024_paper.pdf). RTX 3090, 512²에서 변형·렌더 300fps 초과. MIT 본체, FLAME 2020·트래커 등 별도. **촬영 가능 시 기준형** |
| [HyperGaussians · CVPR 2026](https://arxiv.org/html/2507.02803v1) | [FlashAvatar 확장](https://github.com/gserifi/HyperGaussians/blob/flash_avatar/src/hypergaussians_deform_model.py#L97-L135)이 같은 입력으로 표정에 따른 외형 변화를 학습한다. 눈꺼풀 폐쇄·반사·치아 간극에 대한 개선 사례가 있다. | [코어 MIT](https://github.com/gserifi/HyperGaussians), [자산·전처리 별도](https://github.com/gserifi/HyperGaussians/tree/flash_avatar). 4090 24GB에서 영상당 학습 15~20분. 부록 512² 2080 Ti에서 기본형 347→확장형 300fps. **같은 추적 데이터의 품질 도전자** |
| [STAvatar · CVPR 2026](https://github.com/JiankuoZhao/STAvatar) | [시간대별 Gaussian 밀도 조정](https://arxiv.org/abs/2511.19854)으로 드물게 보이는 눈꺼풀과 입 안을 보강한다. | 3090, 512², 인물당 6 epoch. 코드 MIT, 추적·렌더 의존 별도. 영상에 해당 상태가 있는데도 누락될 때 비교 |
| [RGBAvatar · CVPR 2025](https://github.com/gapszju/RGBAvatar) / [Gaussian Blendshapes · 2024](https://github.com/zjumsj/GaussianBlendshapes) | 적은 수의 개인화 변형 기저로 표정을 합성한다. 기저가 곧 ARKit 52개를 의미하지 않는다. | 각각 MIT·GPL-3.0 본체. [RGBAvatar 표 2](https://openaccess.thecvf.com/content/CVPR2025/papers/Li_RGBAvatar_Reduced_Gaussian_Blendshapes_for_Online_Modeling_of_Head_Avatars_CVPR_2025_paper.pdf#page=7)의 동일 3090 조건에서 RGBAvatar 81초·398fps, FlashAvatar 17분·304fps, Gaussian Blendshapes 20분·267fps. 추적 제외. 빠른 개인화가 우선이면 비교 |
| [GaussianAvatars · CVPR 2024](https://github.com/ShenhanQian/GaussianAvatars#licenses) / [SplattingAvatar · CVPR 2024](https://github.com/initialneil/SplattingAvatar) | 각각 FLAME 삼각형 바인딩과 메시 표면에 결합한 Gaussian. 후자는 상체 루프와의 연결에도 유리하다. | 둘 다 CC BY-NC-SA 4.0 및 종속 조건. 306은 [저자 측정](https://openaccess.thecvf.com/content/CVPR2024/supplemental/Qian_GaussianAvatars_Photorealistic_Head_CVPR_2024_supplemental.pdf) 1604×1100에서 156fps, [기존 로컬 단독 워커](gaussian-live-306-and-mouth-analysis-2026-09-29.md) 약 8~14ms/프레임. 해상도·전송 범위가 다르다. 다시점 데이터가 있으면 개인화 기준 |
| [ELITE · CVPR 2026](https://github.com/kaist-ami/ELITE) / [MeGA · CVPR 2025](https://github.com/conallwang/MeGA) / [GeoAvatar · ICCV 2025](https://github.com/seungjun-moon/GeoAvatar) | [소수 프레임 생성 보강과 2DGS](https://kim-youwang.github.io/elite), 얼굴 메시와 모발 Gaussian, 구강 부위별 강체·비강체 분리를 각각 다룬다. | ELITE 본체 Apache-2.0. 나머지 전체 사용권·동일 환경 지연 미확인. 짧은 관측과 구조적인 입 안 문제의 설계 대안 |

**촬영 제안.** 고정 조명에서 정면 중립, 좌우·상하 회전, 고개 고정 시선 이동, 천천히 감기와 자연스러운 깜빡임, 미소·근심, 치열이 보이는 개구와 한국어 발화를 담는다. 1~3분은 시작 분량이다. 개인별 학습에 쓴 구간과 검증 구간을 나눈다. H05의 생성 영상은 합성 입력군에만 두며, 그 영상의 잘못된 입·눈을 학습할 위험을 별도 표기한다.

### 그 밖에 검토한 생성·렌더 기술

| 기술 | 검토 결과 |
|---|---|
| [PanoLAM · 2025-09](https://panolam.github.io/), [MeshLAM · CVPR 2026](https://meshlam.github.io/) | 전자는 한 장으로 1초 이내에 전체 머리를 복원한다고 보고하지만 코드 공개 예고 단계다. 후자는 애니메이션 가능한 텍스처 메시를 만든다. 현재 LAM의 눈·구강 문제를 해결하는 호환 3DGS 배포물은 확인하지 못했다. |
| [MVP4D · 2025](https://github.com/felixtaubner/mvp4d), [GHARP · 2026-10](https://machinelearning.apple.com/research/gharp-head-animation) | MVP4D는 다시점 영상으로 보강하는 CAP4D 후속 연구로 정리 전 개발 브랜치를 안내한다. GHARP는 소수 입력에서 인물 복원과 실시간 표정 잔차를 분리하고 몸통을 정렬한다. A100 최대 13배는 논문 내 상대 속도다. [공개 저장소](https://github.com/apple-aiml-research/ml-gaussian-head-animation)에서 즉시 사용할 학습 가중치와 권리 미확인 |
| [SInGA · 2026-09](https://arxiv.org/html/2609.38343v1), [GauBlend · 2026-11](https://arxiv.org/html/2611.38753v1) | 눈 주변 다층 Gaussian과 표정에 따라 색·불투명도를 바꾸는 기저. 각각 A6000 53.73fps, 3090 114.47fps. 눈 경계·주름을 비교할 만하다. [GauBlend 공개처](https://github.com/ShaelynZ/gaublend) 등에서 즉시 쓸 수 있는 두 모델의 가중치·라이선스 조합은 미확인 |
| [Instant4D · ECCV 2026](https://research.nvidia.com/labs/amri/projects/instant4d/), [FFAvatar · Yao 외, 2026-07](https://arxiv.org/html/2606.30347v2) | 전자는 암묵적 모션으로 107.31fps, 후자는 4090D 4장 기준 1.7초·31fps, 보정망 제거 시 468fps. 속도에 유리하나 눈꺼풀·응시 목표 제어와 [배포물](https://github.com/jj-yao/FFAvatar-Code) 사용권 확인 필요 |
| [OMEGA-Avatar](https://omega-avatar.github.io/OMEGA-Avatar/), [FHAvatar](https://github.com/ShaelynZ/fhavatar), [MVCHead](https://github.com/humansensinglab/MVCHead), [FA-LAM](https://arxiv.org/abs/2607.20922), [FastGHA](https://arxiv.org/abs/2601.13837) · 2026 | 뒷머리·다시점 일관성·빠른 생성에 초점. 정면 중심의 상담에서 우선순위를 낮췄다. 좌우 눈꺼풀과 발음의 독립성, 이 PC의 지연, 전체 배포 권리는 미확인 |
| [GAGAvatar · 2024](https://github.com/xg-chu/GAGAvatar), [Gaussian Déjà-vu · 2025](https://github.com/PeizhiYan/gaussian-dejavu), [MATCH · 2026](https://github.com/malteprinzler/match) | FLAME 재연, MediaPipe 계수 연결, 다시점 Gaussian 정합의 구현 참고. MATCH 본체 MIT, 각 프로젝트의 부속 모델 권리와 대화 지연은 별도 확인 |
| [OMG-Avatar · CVPR 2026](https://github.com/JianqiangRen/OMG-Avatar) | 머리·어깨 분리가 목적에 맞지만 저자가 가상 동반자 서비스 이용을 명시적으로 금지한다. 이 용도의 채택 후보에서 제외 |

## 3. 제어는 어떻게 연결하는가

**권장 구조는 같은 인물 리그를 경청과 발화 내내 유지하고, 오디오 재생 시각마다 부위별 명령을 합성하는 방식이다.** [현재 SERA 정책](../apps/api/app/sera.py), [발음과 표정의 분담](../apps/api/app/gaussian_behavior.py), [브라우저 합성](../apps/web/src/gaussian/naturalMotion.ts), [경청 규칙](../apps/web/src/listeningPolicy.ts)을 출발점으로 삼는다.

| 담당 | 유지하거나 추가할 동작 | 대표 실패와 방지책 |
|---|---|---|
| James A2F와 한국어 발음 | 현재 3DGS의 [네이티브 브리지](../apps/api/app/native_a2f.py)로 턱·입술 접촉·벌림·폭·오므림 제어. 경청 때 자기 발화 신호는 0으로 유지 | 미소와 ㅗ·ㅜ, 짧은 ‘부’가 충돌하면 접촉·원순을 우선한다. 다른 모션 모델의 입과 턱을 중복 적용하지 않는다. 혀 채널은 리그와 구동 근거가 모두 있을 때만 활성화 |
| SERA 행동 계획 | 위로·축하·정정에 따라 눈썹·볼·상안검·제한된 입꼬리의 시작·정점·이완과 끄덕임 시각을 정한다. 무음에도 동작을 갱신 | 음성 감정이 위로 중 미소를 만들거나 무음에서 입을 벌리는지 확인. 경청과 응답 시작의 끄덕임은 한 번만 승인 |
| 시선과 눈꺼풀 | 현재 306의 두 눈 공통 방향에서 발전시켜 카메라 좌표의 목표 한 점과 머리 회전으로 좌우 안구 방향을 각각 계산한다. 좌우 눈꺼풀은 별도 입력으로 두고 수직 시선 추종과 깜빡임을 합성 | 고개가 움직여도 목표 유지, 완전 폐안 시 홍채 노출 방지. `eyeLook` 계수와 안구 관절의 중복 적용 금지. 눈꺼풀을 감을 때 볼·눈썹이 따라 움직이는지 관찰 |
| 목과 몸 | 어깨와 루트를 기준으로 목에서 끄덕임·기울임·회피를 만들고 속도와 복귀를 제한한다. 몸은 작은 대기 루프를 쓴다. | 306의 목 고정 개념을 인물별로 다시 맞춘다. FLEX-1은 목·전역 동시 입력부터 분해하고 턱선·머리카락·옷깃의 미끄러짐을 확인 |
| 재생과 중단 | 현재 [시간축](../apps/web/src/gaussian/timeline.ts)의 턴 ID·표시 시각·오디오 시계를 유지한다. 중단 즉시 이전 턴의 입 모션과 늦게 온 화면을 폐기하고 경청 표정으로 연결 | 음성 정지와 옛 입 모양의 마지막 표시를 별도로 기록한다. 서버형은 GPU·JPEG 전송·디코딩, 웹형은 GPU 업로드·화면 표시를 나눠 측정 |

**변환기 제안.** ARKit 52는 현재 입력 호환용으로 유지한다. 내부에는 발음·시선 목표·좌우 눈꺼풀·목 자세·표정 강도와 시각을 별도로 기록한다. LAM에는 이름으로, 306과 UIKA에는 버전별 FLAME 표정·턱·안구·목으로, FLEX-1에는 학습 시 사용한 회전 표현으로 변환한다. 현행 306의 전역 선형 피팅과 입술·눈꺼풀에 높은 가중치를 둔 제약 피팅을 같은 306에 먼저 적용해 비교한다. 입술 접촉, 관절 범위와 프레임 간 연속성을 제약으로 둔다. 같은 FLAME 이름이어도 2020과 2023, 턱 포함 여부, 좌표축과 회전 단위가 다를 수 있다. 306의 1.65배 계수를 다른 얼굴로 복사하지 않는다.

### 제어 기술을 선정한 근거

- **양방향 경청.** [STEER · SIGGRAPH Asia 2026](https://arxiv.org/html/2607.23840v1)는 양측 음성·상대 동작·시선 단서로 표정 50, 턱 3, 목 3, 눈 3, 눈꺼풀 2를 생성한다. 논문은 5090에서 25fps, 반응 단서부터 렌더까지 약 290ms를 보고한다. [공개판](https://github.com/Kartik-Teotia/STEER)은 CC BY-NC 4.0이며 [4프레임 옵션과 명시적 제어를 병용할 수 없다](https://github.com/Kartik-Teotia/STEER/blob/main/run_inference.py#L43-L51). [로컬 36개 한국어 비교](face02.md)에서 목의 끄덕임 범위는 중앙값 8.86° 늘었지만 시선 방향은 고정 보정에 민감했다. [Ditto 이식의 고정 24개](face03.md)에서도 최대 프레임 간 회전량 중앙값이 0.97°→1.08°로 커졌다. 따라서 우선 목 리듬만 오프라인 비교한다. [DiaHeads · 2026-11](https://arxiv.org/abs/2611.06970)는 쌍방 동작 생성 대안이며 직접 제어·지연·사용권 미확인이다.
- **음성에서 입 모양 생성.** [NVIDIA Audio2Face-3D v3.0](https://huggingface.co/nvidia/Audio2Face-3D-v3.0)은 NVIDIA Open Model License, [SDK](https://github.com/NVIDIA/Audio2Face-3D-SDK)는 MIT로 표시된다. 현재 James v2.3.1의 계약·지연을 이 버전에서 추론하지 않는다. [LAM-Audio2Expression · 2025](https://github.com/lamavatar/LAM_Audio2Expression)과 [카드](https://huggingface.co/3DAIGC/LAM_audio2exp)는 Apache-2.0, [스트리밍 예제](https://github.com/lamavatar/LAM_Audio2Expression/blob/main/inference_streaming_audio.py)는 1초씩 처리한다. [ARTalk](https://github.com/xg-chu/ARTalk/blob/main/docs/realtime.md)은 4초 입력 덩어리와 평활 시 160ms 추가 대기가 있다. 후자는 오프라인 FLAME 발화 대조에 적합하다.
- **상안면 동작 단위(AU).** [EmoTaG · CVPR 2026](https://openaccess.thecvf.com/content/CVPR2026/papers/Xu_EmoTaG_Emotion-Aware_Talking_Head_Synthesis_on_Gaussian_Splatting_with_Few-Shot_CVPR_2026_paper.pdf)은 5초 영상, A6000 개인화 11분, 76.4fps를 보고했다. 전체 음성을 미리 처리하고 상안면 AU와 머리 자세를 받는다. [코드](https://github.com/jamesdemon923/EmoTaG)는 연구용이다. [EmoZone-Talker · 2026](https://github.com/HMQH/Emozone-Talker)는 AU1·2·4·6·9와 눈 깜빡임 AU45를 편집한다. [논문](https://arxiv.org/html/2606.15848v1)은 110.5fps를 보고했다. 비상업 연구용으로만 검토한다. 두 방식 모두 무음 경청과 독립 시선을 따로 검증해야 한다.
- **시선·계수 변환.** [GazeGaussian · ICCV 2025](https://github.com/ucwxb/GazeGaussian)과 [Roll Your Eyes · 2025](https://github.com/rollyoureyes/Rollyoureyes)의 안구 회전·주변 변형 분리를 참고한다. 첫 모델은 라이선스 미확인, 후자는 연구용이다. [mocap2flame · 3DV 2026](https://github.com/I-hsin-Chen/gs-face-mocap2flame)은 306 체크포인트가 있어 선형 피팅과 비교할 가치가 있다. 다만 다른 얼굴로 옮기는 학습 절차·사용권 확인이 필요하다. [LAM용 다른 웹 렌더러](https://github.com/myned-ai/gsplat-flame-avatar-renderer)의 홍채 불투명도 제어는 외관 진단에 한정한다.
- **장기 리그.** [Google GNM Head v4](https://huggingface.co/google/gnm-v4)는 Apache-2.0 표기의 매개변수 메시다. 눈·각막·위아래 치열·혀·목을 포함하며 [2026-12-17 Prediction 공개](https://github.com/google/GNM)로 영상 추적 경로가 추가됐다. [공식 변환기](https://huggingface.co/google/gnm-expression-mapper-v4)는 GNM 383→OpenXR 68 방향이고 시선 8채널은 0으로 둔다. James의 ARKit 입력을 곧바로 역변환할 수 없다. 독립 리그에 외형을 학습하고 깊이와 가림을 일치시키는 개발이 필요하다.

[FLAME 공식 약관](https://flame.is.tue.mpg.de/modellicense.html)에서 일반 2020·2023은 비상업 조건이며 [2023 Open만 별도 라이선스와 변환 코드](https://flame.is.tue.mpg.de/)가 있다. 파일명 변경으로 대체하지 않는다. 코드, 가중치, 기반 모델·마스크, 학습·추적 데이터, 인물 사용 동의, 래스터라이저와 SDK의 배포 조건을 개별 확인한다. [Ditto 코드](https://github.com/antgroup/ditto-talkinghead)와 [모델 카드](https://huggingface.co/digital-avatar/ditto-talkinghead)의 Apache-2.0도 부속 자산 전체에 자동 적용되지 않는다.

## 4. 다음 비교 설계안

**가설**은 눈꺼풀과 안구를 독립 입력으로 둔 리그가 같은 음성·행동 계획에서 발음과 신원을 유지하면서 경청 중 응시·폐안 실패를 줄인다는 것이다. 입력 개수가 늘어도 사진에 없던 구조나 학습하지 않은 표정이 보장되지는 않는다.

| 순서 | 바꾸는 것과 고정하는 것 | 중단·분기 기준 |
|---|---|---|
| 0. 준비 | 먼저 공식 예제의 모델·추적 자산 및 라이선스, 5090에서의 로딩·메모리와 재생을 확인한다. 그다음 세라와 H05의 맞춤 입력을 확인한다. | 공식 예제만 성공하면 맞춤 생성 미검증으로 기록한다. 필요한 모델이 없으면 그 후보를 보류한다. |
| 1. 생성 | 같은 사진·카메라·얼굴 크기·해상도에서 LAM 무보정, 같은 자산의 웹 보정, UIKA, FLEX-1 순으로 중립·폐안·개구·좌우 회전을 비교한다. 현재 Ditto는 같은 사진의 대화 기준이다. | 안구 노출, 입 안 평면화, 치열 부유, 신원 변화, 목·어깨 끌림이 보이면 기록한다. 306은 제어 비교에만 사용한다. 단일 입력과 다중 입력 결과를 섞지 않는다. |
| 2. 제어 | 306에서 현재 변환과 국소 제약 변환을 비교한 다음 각 리그의 기본 입력과 변환기를 대조한다. 고개 고정+시선 이동, 응시 고정+끄덕임, 한쪽 눈꺼풀, 깜빡임+미소, 위로+발화 등 단일·복합 조건을 나눈다. | 명령 무반응·반대 방향, 비대상 부위의 움직임, 수렴 불량, 폐안 실패와 미소 혼입을 따로 센다. 미지원 입력은 미지원으로 남긴다. |
| 3. 한국어·경청 | 동일 PCM과 행동 시각을 고정해 ㅁ·ㅂ·ㅍ, 짧은 ‘부’, ㅗ·ㅜ와 ㅣ, 말끝·무음·끼어들기·발화 재개를 재생한다. 사전 정렬 버전과 미래 오디오 없이 들어오는 버전을 나눈다. | 입술 접촉 후 재개구, 모음별 폭·벌림, 무음 입 벌림, 끼어든 뒤 이전 턴의 잔여 화면을 확인한다. 실제 자유 대화는 고정 재생과 분리한다. |
| 4. 운용 가능성 | 동일 5090에서 단독·동시 실행, 최초·예열 후를 구분한다. 입력 종료→첫 음성, 첫 음성→첫 모션, 행동 명령→화면, 중단→마지막 이전 프레임의 p50·p95, A/V 시차·누락률·VRAM을 남긴다. | 30fps를 목표로 정할 경우 프레임 간격 예산은 33.3ms다. 기존 25fps 기준도 함께 보고한다. 표시 지연과 대화 첫 응답을 각각 판정한다. |

평가는 출처와 동의가 확인된 **사람의 독립 주석**으로 발음 경계·시선 목표·폐안·관찰 가능한 얼굴 동작을 확인한다. 합성 출력과 자동 추정값은 후보와 진단값으로 한정한다. Unity·SERA CC5 캡처는 참조·평가·보정에 사용하지 않는다. 실험과 판정 전에 `scripts/face02/policy.py guard`를 실행하고, 새 사람 자료는 출처 검증과 테스트 후에만 허용한다. 현재 검사 통과가 새 자료의 승인을 뜻하지 않는다.

같은 인물·대화별로 순서를 숨겨 자연스러움·공감 적절성·신원을 평가한다. 프레임 수 대신 인물·문답을 단위로 기존 오류를 고친 수와 새 오류 수, 쌍별 차이와 불확실성, 최악 사례를 기록한다. 두 인물은 탐색용이다. 실제 운영 기준과 허용 오차는 연구 전에 확정한다. 눈·입·정체성·지연·권리 중 필수 항목이 미확인이면 운영 교체를 보류한다.

이번 문서는 3DGS 검토 기록이다. [GenAva-Video 연구 대기열](research-queue.md)과 [ResearchHub 인계](https://github.com/jason0720git/ResearchHub/blob/main/프로젝트/GenAva-Video.md)의 ⑥-H는 기존 Video 비교 근거로만 참조했다. 3DGS 실험과 SERA-A2F 연구 및 Video 연구의 결과를 섞지 않는다.
