# 세라의 중립 얼굴, 한국어 발화와 실사 전신

검증일 2026-12-18 · Windows, RTX 5090 32 GB, Ditto TensorRT 10 · 로컬 웹 4173

## 직접 보기

- [일반 대화](http://localhost:4173/?mode=realtime)와 [표정 제어실](http://localhost:4173/?mode=rig&rig=cog)에서 세라를 연다. ‘전체 초기화’와 ‘대기 미소’를 비교할 수 있다. 등록 ID는 과거 세션과 호환되도록 `demo-seoyeon`을 유지한다.
- [고정 WAV 실사 전신](http://localhost:4173/?mode=wav_test&body=beat)에서 표정을 고른 뒤 생성·재생을 누른다. 상단에서 대기만, 무작위 설명, 음성 강세를 바꿀 수 있다. [실사 전신 대화](http://localhost:4173/?mode=realtime&body=beat)도 같은 경로를 쓴다.
- [동작 예측 실험](http://localhost:4173/?mode=realtime&body=learned)은 로컬 별도 서버가 필요하다. 실패하면 화면에 안내하고 강세 제어를 쓴다. 기본 화면은 얼굴이며 다른 캐릭터에는 세라의 전신을 적용하지 않는다.

## 기본 표정

SERA-Unity의 Companion `EmpathicEmotion.cs`에서 모든 채널을 0으로 두는 경우와 이름이 Neutral인 시범 표정은 다르다. 후자는 미소 0.50, 볼 0.28, 눈가 0.10, 안쪽 눈썹 0.02를 포함한다. Ditto의 제어값 0은 원본 사진에 상대적인 값이다. 웃고 있는 사진을 등록하면 웃음이 남는다.

가상의 성인 상담사로 초상을 교체했다. 소스는 `apps/api/app/assets/default-sera-counselor.png`이며 SHA-256은 `c4423332c6c8d4473681d05f1f67880f504d3783866fb246da1c48f5cc1a91b0`이다. 이전 아랫입술 보정은 이 등록 사진에서만 끈다. 대기 두 종류와 듣기 동작 네 종류는 같은 강도 0.752로 만나며 대기 중에는 호흡에 따라 미세하게 변한다. 대기 미소를 발화 표정에 고정으로 더하지 않는다. 입술은 전 구간 Ditto의 음성을 사용한다. A2F는 평가 정답과 입력 모두에서 제외했다.

MediaPipe의 입 안쪽 상하 중점이 양쪽 입꼬리 연결선보다 아래에 있는 거리를 입 폭으로 나눈 값이다. 단위는 %다. 양수 방향은 입꼬리가 상대적으로 높다. 인물의 타고난 입술 모양도 포함하므로 절대 0을 강제하지 않는다.

| 원본 및 렌더 | 제어 0 | 대기 근사 75% | 기쁨 | 슬픔 | 걱정 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 이전 웃는 세라 | 13.70 | 14.72 | 15.59 | 8.60 | 9.58 |
| 최종 상담사 · 기본 | 5.65 | 8.20 | 9.89 | 0.14 | 0.59 |
| 최종 상담사 · Cog 보정 | 5.65 | 8.09 | 10.01 | 0.06 | 0.49 |

기본 대기 근사에서 변화는 +2.55%p이고 입 간격은 폭의 0.06%였다. 이 수치는 제어실의 정적 시범 포즈에서 얻었다. 실제 idle 영상에는 호흡과 깜빡임이 추가된다. ‘한 번’과 ‘두 번’ 끄덕임 모두 브라우저에서 60프레임을 표시하고 대기로 복귀했다.

## 한국어 타이밍

기존 스트리밍 경로는 오디오 전처리 문맥과 생성 겹침을 합산해 앞의 13프레임을 버렸다. 실제 특징 추출기 내부에서도 문맥을 잘라낸다. 로컬 실험에서 10, 11, 12, 13을 비교해 11을 골랐다. 초기 단발 후보의 10개 평균 동시점 상관계수는 순서대로 0.459, 0.512, 0.380, 0.212였다. 최종 상담사 초상에서 13과 11을 같은 음성으로 재검증했다. 무음 대기, 오프라인 내보내기와 별도 5·9프레임 실험은 유지했다.

| 최종 사진에서 측정한 항목 | 기존 13 | 적용 11 |
| --- | ---: | ---: |
| 음성 10개 × 25fps 기준 발화 영상 | 2,434프레임 | 2,434프레임 |
| 입 열림과 음성 에너지의 동시점 상관 평균 | 0.205 | 0.504 |
| 상관 최대 시차 | 8개 −80ms, 2개 −120ms | 8개 0ms, 2개 −40ms |
| 양순음 닫기와 다시 열기 | 6/13 | 9/13 |
| 닫힐 때 입 간격 중앙값 / 입 폭 | 9.80% | 0.70% |
| Marin 한국어 10모음 원순·평순 폭 차이 | 4.91% | 7.30% |
| Heami 한국어 12모음 폭 차이 | 7.58% | 11.63% |
| Marin 영어 6단어 폭 차이 | 10.74% | 12.53% |

SERA의 VowelLab 3개와 MarinMini 문장 7개를 16 kHz 모노 s16 PCM으로 통일했다. 입력과 재생 패킷의 PCM 바이트, 영상 PTS 연속성, 1초 진입·종료 구간을 확인했다. 영상은 40ms 단위, 음성은 Hann 창 700~2,000Hz 로그 에너지로 ±8프레임을 비교했다. 입을 먼저 열면 음수다. 양순음은 기존 독립 음성 앵커의 신뢰도 0.5 이상에서 발성 전 120ms에 4% 이하로 닫히고 이후 160ms에 8% 이상 열리는지 봤다. ‘빠’, ‘발’, ‘표’, 첫 ‘부’가 남았다. 모음은 100 × (1 − 원순 평균 폭 / 평순 평균 폭)이다.

이 방법은 음성-영상 시차와 몇 가지 입술 동작을 확인한다. 음소 전체의 정확도나 사람의 선호도는 측정하지 않았다. 언어마다 음소 구성과 표본 수가 다르고 시차 선택과 재검증에 같은 음성을 사용했다. 이 결과만으로 Ditto의 한국어 고유 약점을 확정할 수 없다. 다음 비교에서는 새 화자와 문장을 확보하고 모음의 입술 돌출과 치아 노출을 따로 확인한다.

### 재현

1. 새 작업 폴더에 위 PNG와 `english-vowels.wav`, `korean-vowels.wav`, `korean-vowels-12.wav`, `matched-articulation.wav`, `matched-happy-two-sentences.wav`, `matched-neutral.wav`, `matched-warm.wav`, `natural-celebrate.wav`, `natural-comfort.wav`, `natural-welcome.wav`를 준비한다. 소스는 인접한 SERA-Unity의 Tools/NalaLipSyncLab에 있다.
2. TRT10 워커에 스크립트와 입력을 복사한다. 워커의 /worker 디렉터리에서 `PYTHONPATH=/worker python /scratch/render_preroll.py /scratch/input 13 11`을 실행한다. 빈 결과 폴더에서 시작한다.
3. 결과와 WAV를 호스트의 artifacts 아래로 복사한다. 저장소 루트에서 `$env:PYTHONPATH="workers/avatar"`를 설정한 뒤 `.venv-perception/Scripts/python.exe scripts/sera_capture/measure_preroll.py artifacts/sera-neutral/final-ko 13 11`로 분석한다. 체크아웃에 원본 음성·프레임·로그를 커밋하지 않는다.

## 실사 전신

[Wan2.2 TI2V 5B 모델 카드](https://huggingface.co/Wan-AI/Wan2.2-TI2V-5B-Diffusers)와 [공식 코드](https://github.com/Wan-Video/Wan2.2)를 사용했다. Apache-2.0 가중치 b8fff7315c768468a5333511427288870b2e9635, BF16, UniPC shift 5, 첫·끝 프레임 잠재값을 같은 전신 사진에 고정했다. 단일 RTX 5090에서 576×1024, 81프레임 24fps 한 편에 준비 후 65~81초, 최대 torch 할당 약 11.7 GiB였다. 대기 5645, 양손 강조 1489는 18스텝, 가슴에 손 7384와 손바닥 펼치기 6914는 20스텝이다. 조명 변동이 큰 끝부분을 제외하고 대기로 이어지게 정리했다. 서비스용 무음 MP4는 20fps, 65 또는 73프레임이다. 손가락 모양이 불안정한 검지 강조 동작은 채택하지 않았다.

두 눈 바깥점의 위치로 각 영상 프레임에 초상을 정렬하고, Ditto의 현재 렌더를 머리 안쪽에 부드럽게 합성한다. 확대율은 고정하고 위치와 각도에만 약한 시간 필터를 둔다. 전신 생성기의 입 모양이나 깜빡임을 제어 신호로 사용하지 않는다. 목과 머리카락 경계가 특정 자세에서 보일 수 있고 빠른 손동작에서는 손가락이 흐려질 수 있다. 전신 자산을 바꾸면 `$env:PYTHONPATH="workers/avatar"` 설정 후 `.venv-perception/Scripts/python.exe scripts/track_sera_body.py`로 정렬 정보를 갱신한다. 실제 제품용 소스와 무음 동작만 LFS에서 관리한다.

- 무작위 설명은 같은 동작의 연속 선택을 피한다. 음성 강세 모드는 SERA의 태도와 표정을 보고 동작을 고르고 재생 중인 에너지에 따라 속도를 조절한다. 음성 시작 직전부터 최대 200ms를 미리 보고, 종료가 1.45초 이내이면 새 동작을 시작하지 않는다. 재생 중인 제스처는 자연스러운 마지막 자세까지 이어진다.
- [MegaAvatar의 GestureLSM 경로](https://github.com/Jeoyal/MegaAvatar/tree/238e2a1fe29d14b50e52fd150ec5b86ba786691b)와 [가중치](https://huggingface.co/Gaojunyao/MegaAvatar/tree/c69fc84669f9d44e2f4a4524e4a189caa783d128/checkpoints/audio2smplx)를 로컬에서 시험했다. 별도 가중치의 상업적 이용과 재배포 조건은 확인되지 않았다. [WavLM Base+](https://huggingface.co/microsoft/wavlm-base-plus) 및 실제 VQ·GestureLSM 추론을 사용한다. 학습, SMPL-X 메시 평가 및 분산 초기화는 생략했다. 렌더링 제외, 4.65초·6.45초 샘플의 예열 후 추론 중앙값은 168ms·184ms였다.
- 동작 예측 실험은 이미 도착한 아바타 출력 음성만 9초 이하의 창으로 로컬에서 계산한다. WAV는 전체 파일을 미리 쓴다. 25Hz 관절 출력에서 어깨·팔꿈치·손목의 변화량을 구해 동작 선택과 재생 속도에 사용한다. 전체 구간을 다시 계산하는 방식이며 매 프레임 관절에 맞춰 새 실사 신체 영상을 생성하는 기능은 없다. 실제 대화 녹화에서 26회의 로컬 요청이 성공했다. 단일 WAV 3회 녹화는 재생 PCM SHA-256이 일치했다.
- 브라우저가 표시하지 않을 SDK 후행 패딩 프레임에서 재생 확인을 기다리며 약 5초 정지하던 문제를 수정했다. 4.65초 WAV에서 버퍼 준비 후 종료까지 약 6.9초로 복귀했다. 여기에는 200ms 예약과 앞뒤 각 1초 전환이 포함된다.

### 동작 예측 서버

선택 기능이다. `scripts/gesture_lab/start.ps1`가 읽는 기본 경로는 저장소 옆 `../tmp/sera-gesture-probe`다. 이 PC에는 설치해 두었다. 다른 환경에서는 위 MegaAvatar 리비전의 megaavatar와 scripts를 repo 아래에 두고, 해당 가중치를 checkpoints/audio2smplx 아래에 둔다. 기존 TRT10 워커 환경에 맞는 Linux용 lmdb 1.7.5, loguru 0.7.3, positional-encodings 6.0.3, smplx 0.1.28, termcolor 3.2.0, timm 1.0.20을 deps 아래에 둔다. 경로는 `-Probe`로 바꿀 수 있다. 시작은 `./scripts/gesture_lab/start.ps1`, 점검은 [로컬 상태](http://127.0.0.1:8766/health), 종료는 `docker stop sera-gesture-probe`로 한다. 모델 컨테이너는 루프백 포트만 열고 호스트 파일을 읽기 전용으로 마운트한다. 마이크 원본은 보내지 않는다.

## 한국어와 스트리밍 대안 검토

아래 속도는 각 자료의 서로 다른 측정 조건을 따른다. 대안의 한국어 영상은 이 로컬 10개와 직접 비교하지 않았다.

| 후보 | 확인된 근거와 제어 범위 | 적용 판단 |
| --- | --- | --- |
| [Ditto 논문](https://arxiv.org/html/2411.19509v1) · [공식 코드](https://github.com/antgroup/ditto-talkinghead) | 방송 영상 약 50시간과 330명. 한국어별 결과 없음. 코드 Apache-2.0, 구성 모델 조건 별도. 이 PC의 음성 재생은 25fps. | 현재 채택. 음성 입술, LivePortrait 계열 표정 잔차, SERA 머리·눈 제어를 유지할 수 있다. |
| [MuEx](https://arxiv.org/html/2510.06612v2) · [저자 페이지](https://tking-su.github.io/MuEx/) | 언어별 20명, 8개 방식 순위 평가. 한국어는 학습 세트 밖에 포함된다. 음소와 입 모양 정렬 및 전문가 선택. 표 4의 최적 설정 22.1fps / 2.8GB, 경량 31.2fps / 1.7GB. | 한국어 직접 평가 근거가 유용하다. 해당 한국어 표에서 현 시스템 대비 우위를 확인할 수 없다. 즉시 적용할 공개 가중치·허가 조건 미확인. |
| [TBDub 논문](https://arxiv.org/html/2609.06144v1) · [모델 카드](https://huggingface.co/TaoLiveAIGC/TBDub) | Apache-2.0. 한국어 예시가 있다. 입력 영상과 교체 음성이 필요하다. H20 512²에서 전처리를 제외한 Student 7.13fps. | 동일 Ditto 영상에서 입 부분을 다시 생성하는 오프라인 비교에 적합하다. |
| [SoulX-FlashHead](https://github.com/Soul-AILab/SoulX-FlashHead) · [모델 카드](https://huggingface.co/Soul-AILab/SoulX-FlashHead-1_3B) | 초상과 음성. Pro Apache-2.0, Lite의 LTX VAE는 Open RAIL-M. 5090에서 Pro 20.2fps, 손실 가속 시 30.6fps. | 한국어 우위와 SERA 프레임별 눈·표정 제어를 별도 검증해야 한다. |
| [LAM](https://github.com/aigc3d/LAM) | Apache-2.0 코드. 3DGS 재구성 및 표정 구동. A100에서 애니메이션과 렌더링 562.9fps. | 별도 3D 기준선이다. 한국어 음성에서 입 모양을 추정하는 성능과 직접 비교할 수 없다. |
| [StreamTalk](https://arxiv.org/html/2608.01643v1) · [가중치](https://huggingface.co/X-Zhang/StreamTalk) | V100에서 76fps 보고. WavLM과 동작 검색을 통한 관절 제어. 코드·가중치 MIT, BEAT2와 SMPL-X 조건 별도. | 윈도 지연과 영상 합성 시간이 남는다. 한국어 실사 전신의 실시간 생성 근거로 보기 어렵다. |

[이미지 생성 기록](sera-counselor-prompts.md)에 사용 프롬프트와 자산 경로를 남겼다.
