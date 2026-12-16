# 공감 대화 아바타 기술 검토 · 2026-12-16

후속 [사진 기반 제어 실험](ditto-sera-rig-20261216.md)에서 Py-Feat의 공개 변환 행렬과 Ditto 보정값을 직접 비교했다. 여기서 AVTR-1을 우선한 평가 기준은 경청과 발화의 연속성이다.

**이번 결정은 Ditto TRT10과 LAM-20K를 유지하고, AVTR-1과 UIKA를 각각 첫 비교 대상으로 정하는 것이다.** 상대방이 말할 때의 표정, 시선·눈꺼풀·고개의 독립 제어, 한국어 발음과 중단 후 복귀를 우선했다. 전신은 기존 대기 동작으로 충분하다. 아래 신규 후보 수치는 저자 보고다. 새 가중치를 내려받거나 로컬에서 성능을 재현하지 않았다.

## 비교 기준

- **사진 기반 영상**은 [Ditto](https://github.com/antgroup/ditto-talkinghead)와 [모델 카드](https://huggingface.co/digital-avatar/ditto-talkinghead)의 Apache-2.0 표기를 확인했다. 별도 모델과 부속 자산의 조건은 개별 확인이 필요하다. 이 프로젝트는 이미 [LivePortrait 유래 잔차](native8-expression-v3.md), [발음 보호와 제한된 입꼬리](expression-v5-smile-and-concurrency.md), 눈 깜빡임 보호, 동공·고개·표정의 실시간 변경을 구현했다. 21개 잠재 키포인트는 해부학적 근육 좌표가 아니다. [11월 RTX 5090 브라우저 기록](sobia-live-controls-20261106.md)에서 발화 중 조작부터 첫 화면 반영까지 720.9~816.9ms였다. 800ms 선행 생성 제한과 재생 버퍼도 포함된다. 경청은 유한 캐시 영상으로 반응하며 임의의 경청 자세를 연속 생성하지 않는다.
- **사진 한 장의 3DGS**는 [LAM-20K](https://huggingface.co/3DAIGC/LAM-20K)로 생성한 리그를 브라우저 WebGL에서 구동한다. 카드의 CC BY / Apache 표시와 [가중치 라이선스 CC BY-NC 4.0](https://github.com/aigc3d/LAM/blob/master/LICENSE_WEIGHT)이 충돌한다. 보수적으로 비상업 연구에 한정하고 FLAME 등 의존 자산도 별도 확인한다. [기존 무보정 실험](gaussian-baseline-cap4d-execution-20260929.md)에서는 깜빡임 시 안구 노출과 평면적인 구강 내부가 문제였다. 웹 보정 적용 여부를 분리해 비교해야 한다.
- **스튜디오의 기본 306**은 [GaussianAvatars](https://github.com/ShenhanQian/GaussianAvatars#licenses)의 인물별 학습 체크포인트다. CC BY-NC-SA 4.0과 종속 자산 조건이 있다. FLAME 목 관절과 몸통 분리 검증은 [306 실험](gaussian-sobia-306.md)에 있다. 같은 얼굴에 행동 제어만 교체하는 실험에 적합하다. 사진 한 장 복원의 기준으로는 LAM을 사용한다.

## Ditto와 비교할 기술

| 후보와 근거 | 제어 및 지연 근거 | 적용 판단과 공개 조건 |
| --- | --- | --- |
| [AVTR-1 · 2026-09-19](https://arxiv.org/html/2609.22913v1) | 단일 사진과 사용자·상대 음성을 각각 받아 경청, 발화, 중단을 이어간다. LivePortrait의 눈썹·눈·입 39좌표와 회전 3축을 생성한다. A100에서 5프레임 처리 91ms. 저자 Realtime 10회에서 스트리머가 더한 응답·중단 지연 평균은 각각 390.4·362.7ms다. | **경청 연속성 1순위.** 저자 184쌍의 비교에서 기본 Ditto 대비 FVD 113.6→76.8, 신원 유사도 CSIM 0.95→0.94였다. 우리 버전의 전환·시선 보정은 그 비교에 포함되지 않았다. 독립 동공·눈꺼풀 명령과 한국어 품질 미확인. [렌더러와 스트리머](https://github.com/avaturn-live/avtr-1)는 PolyForm Noncommercial 1.0.0, [가중치](https://huggingface.co/avaturn-live/avtr-1)는 승인형 Community License다. InsightFace도 별도 제한이 있다. |
| [PC-Talk · CVPR 2026, 6월 4일 개정](https://arxiv.org/html/2503.14295v3) | LivePortrait 기반으로 입 벌림·너비·오므림과 영역별 표정 강도를 분리한다. 머리는 참조 모션을 쓴다. 512² 제어 포함 30.13fps. RTX 4090은 학습 장비로 명시됐고 스트리밍 첫 프레임 지연은 미확인이다. | **입술·표정 분리 실험.** 강한 모음에서 미소가 지워지는 문제를 비교한다. 독립 경청·시선 명령, 중단 복귀 구현은 확인되지 않았다. [코드](https://github.com/BQ-Wang0511/PC-Talk)는 MIT, [모델 자산](https://huggingface.co/doubi-killer/PC-Talk)은 개별 조건이며 InsightFace는 비상업 연구용이다. |
| [LightningHead · 2026-12-06](https://arxiv.org/html/2612.19132v1) | L4 27.4fps, RTX 4090 124.7fps. L4 첫 묶음 157ms 수치는 32프레임분 음성 1.28초가 도착한 뒤부터 측정했다. 무음 중에도 고개·눈이 움직인다. | LightningBench에서 기본 Ditto 대비 Sync-D 9.552→7.650, CSIM 0.912→0.896으로 발음 동기와 신원 보존 결과가 엇갈렸다. SERA 독립 제어, 공식 코드·가중치·라이선스 미확인. 구현 공개 후 재검토한다. |

## 사진 한 장의 3DGS와 행동 생성

| 후보와 근거 | 제어 및 지연 근거 | 적용 판단과 공개 조건 |
| --- | --- | --- |
| [UIKA · CVPR 2026 Highlight, 5월 21일 개정](https://arxiv.org/html/2601.07603v3) | 단일·다중 사진에서 턱이 있는 FLAME 2023과 선형 스키닝으로 구동한다. 표 2 단안 자기 재연에서 LAM→UIKA 평균 표정 거리 AED 0.104→0.055, 자세 거리 APD 0.112→0.056으로 감소했다. 둘 다 영상에서 추정한 거리다. 저자는 렌더링 220fps를 보고했다. 해당 렌더 GPU는 확인되지 않았다. | **사진 생성 1순위.** 같은 입력의 직접 비교와 [코드](https://github.com/ant-research/UIKA)·[체크포인트](https://huggingface.co/Yuukki/UIKA) MIT 공개가 강점이다. [FLAME 자산](https://github.com/ant-research/UIKA/blob/master/install/prepare_assets.md)은 별도 조건이다. 현행 LAM ZIP 호환, 완전 폐안, 미세 표정·혀와 한국어 발화는 추가 검증 대상이다. 먼저 FLAME 구동으로 평가한다. |
| [SInGA · 2026-09-29](https://arxiv.org/html/2609.38343v1) | FLAME UV 눈 영역을 4겹 Gaussian으로 구성하고 신경 렌더러를 사용한다. A6000 53.73fps, 같은 표의 LAM 259.58fps. 전처리와 구동 파라미터 추정은 제외했다. | **안구 노출 원인 비교.** 저자는 홍채 번짐·눈꺼풀 경계 개선을 보였다. 완전 폐안이나 정밀 시선을 입증한 결과는 없다. 턱 윤곽 흔들림과 웹 이식 비용이 남는다. 코드·가중치·라이선스 미확인. |
| [GauBlend · 2026-11-28](https://arxiv.org/html/2611.38753v1) | 단일 사진과 3DMM 표정으로 색·불투명도를 바꿔 주름과 명암을 만든다. RTX 3090 애니메이션 114.47fps. 생성·모션 추출 시간은 별도다. | 표정에 따라 피부 질감이 거의 변하지 않는 문제에 적합하다. 혀와 극단 표정에 한계가 있다. [저장소](https://github.com/ShaelynZ/gaublend)에서 실행 코드·가중치·라이선스를 확인하지 못했다. |
| [STEER · 2026-07-26](https://arxiv.org/html/2607.23840v1) | 양측 음성과 상대 얼굴 모션에서 61차원 FLAME 모션을 만든다. 감정 7종, 고개 4종, 응시·회피 2종, 눈 회전·양쪽 눈꺼풀을 다룬다. 저자 시스템은 RTX 5090 25fps, 신호부터 렌더까지 약 290ms다. | **두 경로의 행동 비교 후보.** [10월 검토](empathic-nonverbal-control-review-20261028.md) 이후 [공식 저장소](https://github.com/Kartik-Teotia/STEER#required-downloads)에 639MB prior 다운로드와 해시가 게시됐다. 코드·가중치·예제 CC BY-NC 4.0, FLAME 별도. 공개 기본값은 100프레임·10단계이고 [4프레임 모드](https://github.com/Kartik-Teotia/STEER/blob/main/run_inference.py)는 명시적 제어와 병행할 수 없다. 우선 오프라인 모션을 같은 306에 적용해 비교한다. |

## 다음 실험에서 교체를 판단하는 방법

1. 동의된 동일 인물 사진과 동일한 한국어 음성을 후보 간에 대응시킨다. 경청 무음, 짧은 쉼과 발화 재개, 위로, 축하, 인용·부정, 정정, 응답 도중 끼어들기를 따로 기록한다. 합성 입력과 실제 대화 평가는 분리한다.
2. 영상 비교는 현 Ditto와 AVTR-1을 기본으로 하고 PC-Talk는 발화 구간만 넣는다. 3DGS는 LAM 원본·현재 보정·UIKA를 동일한 목표 자세로 비교한다. 행동 효과는 같은 렌더러와 같은 음성으로 SERA와 STEER만 바꾼다. 명령을 받지 못하는 후보는 해당 항목을 미지원으로 기록한다.
3. 고개 고정 시 홍채 이동, 닫힌 눈의 안구 노출, 무음 입 벌림, ㅁ·ㅂ·ㅍ 폐쇄, 웃음과 원순모음의 간섭, 끄덕임 시 어깨 변위, 신원 일관성을 비교한다. 명령부터 **표시**까지와 중단 후 마지막 이전 프레임까지 p50/p95, 누락률·오디오 끊김·GPU 메모리를 함께 남긴다. 단순 처리량으로 응답 지연을 순위화하지 않는다.
4. 동일 얼굴·발화에서 기술 지표와 블라인드 공감 적절성 평가가 함께 개선되고, 발음·신원·중단·운영 권리 조건을 지킬 때 교체를 검토한다. 현재 실측 범위는 [적용 및 실행 기록](sera-live-20261216.md)에 한정된다.
