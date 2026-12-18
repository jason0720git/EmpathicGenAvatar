# 세라 기본 사진과 대화 동작

2026-12-18 · Ditto Realtime / TensorRT 10 · [대화](http://localhost:4173/?mode=realtime) · [같은 음성으로 재생](http://localhost:4173/?mode=wav_test)

## 적용 범위

- 새 기본 사진은 [세라](../apps/api/app/assets/default-sera-avatar.png)다. 기존 세션과 등록된 머리 마스크를 유지하려고 내부 ID `demo-seoyeon`과 음성은 유지했다. 기존 DB는 시작할 때 기본 사진의 경로, 이름, 설명, 품질 정보를 갱신한다. 기존 서연 비교 영상은 이전 사진으로 표시하고, 고정 발화 재생기는 서연 원본의 해시를 확인한다.
- 대기 영상 캐시 17에서 세라는 무음 신호로 생성한 입과 머리 변위를 사용하지 않는다. 서로 다른 주기로 작게 움직이는 고개와 호흡, 다소 긴 간격의 단일 깜빡임을 적용한다. 평상시에는 16초짜리 두 구간을 한 스트림에서 교대한다. 두 구간의 사진, 렌더러, 보정 방식이 같을 때만 연결한다. 기본 대기에는 예약된 끄덕임이 없다.
- 마이크가 켜질 때 대기 영상을 처음부터 재생하지 않는다. 발화로 넘어갈 때 진행 중인 경청 동작은 끝까지 재생한다. 경청 클립 사이의 3.2초 간격을 유지한다. 자동 수용 동작은 SERA의 대화 의도와 신뢰도 조건을 통과하고 직전 끄덕임과 2.2초 이상 떨어질 때만 허용한다. 마지막 동작이 그려진 시각, 응답 생성 시간과 1초 무음 구간으로 예상 간격을 구한다. 실제 전송 지연에 따라 보수적으로 생략할 수 있다.
- 말할 때는 Ditto의 머리 회전과 위치에만 2단 필터를 적용하고 그 뒤에 SERA의 자세, 끄덕임과 수동 제어를 합친다. 음성 강세의 표정 반영 시간은 상승 140ms, 하강 220ms다. 복귀할 때 마지막 표정에 매 프레임의 절대 가중치를 곱한다. 입술 중앙 제어와 발음은 Ditto가 담당한다.
- 고정 WAV의 수동 기쁨 테스트에서는 기본 고개 들기를 2.9°에서 1.2°로 줄였다. 시선에 따른 추가 기울기가 있기 때문이다. 테스트용 끄덕임은 음성이 시작된 뒤 420ms에 시작한다. 자동 대화에는 이 수동 프리셋을 사용하지 않는다.

## 동작 확인

운영 코드의 회귀 점검이다. ResearchHub의 기존 4인 연구와 별개이며, 새 사진을 이전 서연의 측정값에 대입하지 않는다.

같은 세라 사진과 고정 WAV, 기쁨 100%, 기본 Ditto에서 브라우저의 대기 및 발화 캔버스를 512×640 크기로 약 40ms마다 기록했다. 첫 프레임을 기준으로 MediaPipe의 코, 관자놀이, 이마 주변 11개 지점 변위의 좌표별 중앙값을 구했다. 아래 이동량은 연속 화면 사이 거리의 95백분위수다. 이전 동작 1회와 최종 동작 2회를 비교했다.

| 관찰값 | 이전 | 최종 1회 | 최종 2회 |
| --- | ---: | ---: | ---: |
| 대기 약 8.6초의 상하 이동 폭 (px) | 20.05 | 3.57 | 3.57 |
| 대기 이동량 (px) | 1.27 | 0.31 | 0.33 |
| 발화 진입 1초 이동량 (px) | 1.86 | 1.68 | 1.80 |
| 발화 중 이동량 (px) | 3.28 | 2.40 | 2.40 |
| 복귀 1초 이동량 (px) | 2.58 | 1.80 | 2.46 |

브라우저 샘플링 시점과 실제 프레임 표시 시점이 어긋나면 같은 프레임 또는 80ms 간격의 프레임이 들어간다. 수동 끄덕임이 있는 한 구간의 최대 이동은 최종 1회에 6.10px로 이전 4.94px보다 컸다. 해당 샘플은 80ms 간격이었다. 별도로 표시 시각 변경마다 기록한 최종 재생에서는 167프레임이 모두 40ms 간격이었고 발화 중 최대 이동은 3.34px였다. 사람의 자연스러움을 판정하는 점수로 사용하지 않는다.

- 실제 스트림 805프레임을 받아 399→400과 799→800에서 JPEG가 동일하고, 두 구간을 한 바퀴 돌면 처음으로 돌아감을 확인했다.
- 한국어 텍스트로 실제 대화 두 건을 실행했다. 합격 소식은 기본 Ditto에서 축하와 7°·620ms 수용 동작을 선택했다. 발표 실패는 인물별 보정 모드에서 위로를 선택하고 수용 동작은 생략했다. 각도는 요청값이다. 두 재생 모두 영상 시각 누락과 디코딩 실패가 없었다.
- 경청 동작 버튼을 이용한 한 번·두 번 끄덕임은 각 60프레임을 표시하고 대기로 돌아왔다. 실제 사용자 마이크 입력은 사용하지 않았다. 전송과 취소, 끄덕임 간격은 자동 테스트에서 확인했다.
- 로컬 캡처와 음성은 `artifacts/sera-motion/`에만 둔다.

## 초상 생성 기록

내장 ImageGen으로 [이전 사진](../apps/api/app/assets/default-korean-idol-woman-avatar.png)의 구도와 자세를 참조했다. 최종 프롬프트는 다음과 같다.

> Use the supplied portrait as a precise framing and pose guide. Regenerate it as Sera (세라), an original fictional adult Korean female pop idol in her mid twenties, a kindly, approachable, quietly radiant listener. A naturally smiley face, a warm and clearly visible but gentle closed-lip smile, upturned rosy lip corners, cheeks subtly lifted, warm smiling expressive dark brown eyes wide open with clear irises and tiny catchlights, brows fully visible. Soft sophisticated Korean idol styling, subtle peach blush, natural dewy skin texture and fine detail. Glossy deep chocolate brown, neat shoulder-skimming bob with a natural soft side part, tucked behind ears, gentle curves framing her face, no bangs or stray hair across face. Simple ivory fine-knit crew-neck top. Photorealistic high-end studio portrait, soft even diffused daylight and plain warm dove greige background. Match the original 4:5 portrait composition very closely, crown at 7% height, eye line at 37%, chin at 61%, shoulder line at 72%, full head visible, same size face. Perfectly front-facing, head level and upright, centered, both shoulders square, direct eye contact into lens. Keep lips touching without teeth, no exaggerated grin, no distracting accessories or logos, no text. Original non-celebrity character. One single high-resolution photograph.
