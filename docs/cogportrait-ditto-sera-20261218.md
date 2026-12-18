# SERA Unity와 사진 기반 Ditto의 동일 입력 비교 · 2026-12-18

[인물별 보정 제어실](http://localhost:4173/?mode=rig&rig=cog) · [보정 버전 대화](http://localhost:4173/?mode=realtime&rig=cog) · [기존 제어실](http://localhost:4173/?mode=rig)

**결론**은 같은 Nala 얼굴에 같은 명령을 줬을 때 머리와 좌우 시선이 특히 가까워졌다는 것이다. 얼굴이 달라지면 눈썹과 눈꺼풀의 이득이 작고, 일부 인물은 입꼬리 오차가 증가했다. 기존 버전을 기본으로 유지하며 `codex/cogportrait-sera` 브랜치에서 `rig=cog`를 선택해 시험한다. 두 버전은 같은 워커를 공유하며 선택은 요청마다 전달한다. 3DGS와 A2F는 그대로다.

## 직접 확인하는 방법

1. 제어실에서 ‘놀람’을 선택해 눈썹·눈꺼풀을 본다. 왼쪽은 기존 Ditto, 오른쪽은 보정 결과다. ‘중립 얼굴과 비교’를 누르면 왼쪽에 입력 0을 고정한다. 인물별 보정 계수와 요청 JSON을 펼칠 수 있다.
2. 고개와 시선을 반대쪽으로 설정하고 ‘한 번 깜빡이기’와 ‘끄덕이기’를 실행한다. ‘이 설정으로 WAV 테스트 →’로 넘기면 발음 구동과 수동 표정을 함께 시험할 수 있다. 상단 선택은 대기 영상, 발화, 수동 동작에도 적용된다. 실행 중 방식을 바꾸면 대화 세션이 새로 열린다.
3. 로컬 페이지에서 ‘Unity 비교 영상’을 열면 동일 Nala 비교 2편, 서연·도윤·하나 추가 검증 3편이 있다. 각 영상은 좌측 Unity Nala, 가운데 기존 Ditto, 우측 보정 Ditto 순서다. 아래에 고개 각도, 시선, 눈 감기 명령이 표시된다. 재생을 멈추고 40ms씩 이동할 수 있다. 영상은 무음 녹화본이다. 슬라이더는 현재 사진의 실시간 프리뷰를 바꾼다.
4. 로컬 영상 파일의 위치는 `artifacts/cog/`다. `Nala-SERA-Ditto.mp4` 21.72초, `Nala-Combined.mp4`, `Seoyeon-Combined.mp4`, `Doyun-Combined.mp4`, `Hana-Combined.mp4` 각 10.40초다. 웹을 다시 빌드하면 `./scripts/sera_capture/stage_review.ps1`로 이 다섯 파일만 로컬 dist에 다시 복사한다. 영상이 없는 설치에서는 비교 버튼을 숨긴다. 캡처와 영상은 Git에 포함하지 않는다.

## 구현 범위

[CogPortrait 논문](https://arxiv.org/html/2605.28056v1#S3.SS2)과 [눈 영역 생성 단계](https://arxiv.org/html/2605.28056v1#S3.SS3)는 인물별 중립 좌표에서 변화를 분리하고 눈썹·눈꺼풀·깜빡임 10개, 시선 4개, 머리 회전 3개를 62점으로 투영한다. [저자 저장소](https://github.com/fenghe12/cogportrait-io)는 코드 공개를 예고했다. 확인일 기준 모델 가중치, 실행 코드 라이선스, 실시간 처리 하드웨어와 지연은 미확인이다. 이번 구현은 제어 설계를 응용했다. 원 논문의 FLAME 투영·검색 에이전트·영상 확산 모델은 실행하지 않았다.

- SERA가 결정한 8개 상안면 입력에 좌우 폐안 2개를 더했다. 현재 Ditto가 양안 공통의 감은 눈 벡터를 사용하므로 두 폐안 값은 같다. 시선은 좌·우·하·상 양의 성분, 머리는 좌우·상하·기울기다. 세부 채널과 인덱스는 프로젝트에서 정했다. 입꼬리 올림·내림·당김은 별도 유지한다.
- [MediaPipe 연결표](https://github.com/google-ai-edge/mediapipe/blob/master/mediapipe/python/solutions/face_mesh_connections.py)로부터 각 눈의 윤곽 16, 눈썹 10, 홍채 중심과 테두리 5점을 선택했다. 양쪽 합계 62점이다. [측정 코드](../workers/avatar/app/cog_landmarks.py)는 양 눈꼬리 축으로 회전과 크기를 맞춘다. 각 인물의 고정된 중립 영상을 빼서 동작의 변화량을 구한다.
- [보정 코드](../workers/avatar/app/cog_calibration.py)는 같은 렌더러에서 기준 1장, 얼굴 동작 11장, 시선 4장, 머리 6장, 눈 감기 6장을 측정한다. 보정된 시선 끝값 4장을 다시 측정해 수평 시선이 수직으로 밀리는 양을 추정한다. 총 32장이다. 첫 보정은 준비된 RTX 5090 워커에서 인물당 0.84~1.17초였다. SDK 최초 로드와 얼굴 등록은 별도다.
- 인물별 8개 상안면 응답을 행렬 A, Unity의 중립 대비 변화량을 B로 두고 보정 행렬 W가 A를 B에 가깝게 옮기도록 최소제곱으로 푼다. 기존 변환을 유지하는 항 0.036²‖W−I‖²를 더했다. 위치별 눈꺼풀·눈썹·홍채 변화와 입 벌림 등 부작용을 가중한다. 최종 8개 기저를 미리 합성해 프레임마다 얼굴 검출기를 돌리지 않는다. [저장된 목표](../workers/avatar/app/sera_targets.json)는 Nala의 중립 대비 변화량과 방향별 응답이다. 원본 사진이나 개인의 기준점은 저장하지 않는다.
- 축별 머리 반응은 양수·음수를 따로 추정한다. 눈 감기는 6단계의 개방 곡선을 단조화해 역보간하고 가늘게 뜨기와 겹칠 때 감김을 보강한다. 지표용 보정 배율은 내부에만 적용한다. 외부 입력 범위는 [이전 SERA 버전](ditto-sera-rig-20261216.md)과 같다.
- 프로필은 워커 메모리에 두고 사진의 SHA-256이 변경되거나 인물이 삭제되면 제거한다. 대기 영상은 버전별 경로로 분리한다. 보정할 눈을 안정적으로 찾을 수 없을 때는 422로 실패를 알린다. 원본과 보정 모드가 섞이지 않도록 매 SDK 설정에서 상태를 초기화한다. 첫 준비 중에는 GPU 사용으로 대기할 수 있다.

## Unity 캡처와 평가 조건

원본 SERA-Unity와 분리한 복사본에서 Unity 6000.3.13f1, D3D11, HDRP의 `KYU-KEAD-1st-HDRP.unity` 장면과 Nala를 사용했다. 캡처 후 원본 작업공간의 `9266cd3c97740d88ab90b1a7562cc00120e3c74d`와 장면, BaseBlink, EmpathicEmotion, RigBinding, EmpathicEyeContact 파일의 해시가 일치했다. 장면 SHA-256은 `a3a4fd5926ec788319d47fa5b56970032b172d2a0bf41f3df5a62c941c5921d5`다.

[Unity 스크립트](../scripts/sera_capture/SeraRigCapture.cs)가 편집기 프리뷰 장면의 EmpathicEmotion 그룹과 별도 눈썹 메시, BaseBlink, CC_Base_Head, CC_Base_L_Eye, CC_Base_R_Eye를 구동한다. 시범 표정의 추가 강조나 대화 중 제한을 거치지 않고 공통 정규화 계수를 직접 넣었다. 1은 해당 그룹 가중치 100이며 정규화 시선 ±1은 이 실험에서 안구 좌우 ±12°, 상하 ±8°로 정했다. 잔상을 줄이기 위해 TAA를 끄고 처음 3장은 버렸다. 같은 512² 얼굴 렌더를 프레임별 PNG로 캡처했다.

Unity 중립 PNG 한 장을 Ditto에 등록했다. 같은 얼굴 비교에 해당하는 행은 Nala다. 나머지는 데모 사진 세 장으로 인물 전이 특성을 본 것이다. Ditto는 기존 사진 등록, 실제 motion stitch, warp, decoder를 사용한다. 얼굴 크롭은 Unity 카메라와 다르다. [공통 제어 시퀀스](../workers/avatar/app/paired_clip.py)의 프레임마다 정해진 목표를 적용했다. 동일 명령의 출력은 오프라인 평가에서 재사용했다. 두 엔진 모두 25fps로 합성했으며 렌더링 처리 속도나 실제 세션 지연의 측정은 별도다.

이 비교는 **같은 제어값을 받은 두 리그의 시각적 반응**을 검증한다. Unity 대화 정책이 직접 생성한 실시간 타임라인, A2F 음소, 마이크, 자동 시선 추적 및 몸 동작은 포함하지 않았다. 영상 기반 각도와 동공 추정은 조명과 표정에도 영향을 받는다. 절대적인 감정 인식률이나 실제 안구 회전 정확도로 해석할 수 없다.

## 네 번의 실험과 검증

입력을 고정한 571프레임 중 28장은 목표 측정, 365장은 기본 동작 조정, 178장은 복합 동작 점검에 배정했다. 세 번째 버전에서 복합 동작 결과를 확인한 뒤 네 번째 보정에 반영했다. 이에 따라 최종 독립 비교에는 새로 정한 260프레임을 썼다. 안심, 두려움, 생각 중, 혐오, 온화함에 고개 회전, 시선, 깜빡임을 동시에 넣었다. 모든 인물은 동일한 260개 입력을 받았다. 인물 네 명은 기존 조정에도 참여했으므로 미관측 인물 검증은 남아 있다.

아래 지표는 [측정 스크립트](../workers/avatar/app/compare_cog.py)의 평균 절대 오차다. **낮을수록 가깝다.** 중립 10프레임 평균을 뺀 뒤 활성 구간을 대상으로 계산했다. 눈썹은 각 점 x·y 좌표, 눈꺼풀은 양안 개방도, 시선은 양안 홍채 중심의 해당 축이다. 눈 영역 단위는 각 눈 너비의 %, 입 주변은 입 너비의 %, 깜빡임은 평상시 개방도 대비 감소율의 퍼센트포인트, 머리는 도다. 감는 프레임은 시선·표정에서 제외했다. 인물별 평균에 동일한 가중치를 부여했다.

| 365프레임 · 4명 | 눈썹 | 눈꺼풀 | 깜빡임 | 시선 X | 시선 Y | 좌우 | 상하 | 기울기 | 입꼬리 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 기존 aa5fea5 | 2.059 | 1.101 | 16.350 | 1.635 | .885 | 1.616 | .657 | .433 | .889 |
| 1차 역변환 | 1.510 | 1.145 | 1.806 | 1.382 | .888 | .319 | .546 | .134 | .871 |
| 2차 눈썹·눈꺼풀 간섭 완화 | 1.498 | .980 | 1.806 | 1.036 | .877 | .321 | .492 | .134 | .898 |
| 3차 시선 재측정 | 1.498 | .980 | 1.806 | .960 | .605 | .308 | .492 | .134 | .898 |
| 4차 복합 폐안·개안·기울기 보정 | 1.530 | .935 | 1.803 | .960 | .605 | .308 | .475 | .283 | .923 |

178프레임에서는 눈을 가늘게 뜨고 감는 동작이 겹칠 때 눈 감김 오차가 3차 12.285%p에서 4차 8.965%p로 낮아졌다. 기존은 13.428%p였다. 기울기 오차도 3차 .333°에서 4차 .282°로 줄었으나 기존 .249°보다 크다. 입꼬리 오차는 1.241%에서 1.596%로 증가했다. 이 때문에 순수 회전과 복합 회전, 얼굴 인물 전이를 따로 평가했다.

| 새 260프레임 | Nala 기존 | Nala 보정 | 4명 기존 평균 | 4명 보정 평균 |
| --- | ---: | ---: | ---: | ---: |
| 눈썹 | 1.855 | 1.582 | 2.261 | 2.143 |
| 눈꺼풀 | 1.129 | .942 | 1.444 | 1.377 |
| 깜빡임 | 8.588 | 7.305 | 13.745 | 6.028 |
| 시선 X | 2.426 | 1.020 | 2.234 | 1.541 |
| 시선 Y | .942 | .804 | 1.053 | .975 |
| 머리 좌우 | .955 | .293 | .876 | .301 |
| 머리 상하 | 1.176 | .551 | 1.089 | .514 |
| 머리 기울기 | .267 | .211 | .304 | .279 |
| 입꼬리 | 1.190 | 1.065 | 1.198 | 1.395 |
| 입 벌림 | 1.638 | 1.584 | 1.026 | 1.022 |

Nala 한 명에서는 전 지표가 개선됐다. 4명 평균의 깜빡임 개선에는 도윤의 32.514 → 5.258%p가 크게 작용했다. 서연은 6.805 → 7.401%p로 악화됐고 도윤은 눈썹 오차가 2.522 → 2.592%로 증가했다. 같은 측정기로 보정과 평가를 수행했다. 관찰자 연구, 도메인이 다른 새 인물, 실제 음소 간섭 비교가 필요하다. 입꼬리 오차가 늘어난 원인은 고개 회전과 2D 투영의 영향일 수 있으나 분리 실험은 하지 않았다.

## 실제 웹과 발화 확인

- 5개 영상 선택과 프레임 전·후 이동을 확인했다. 서연 고정 WAV의 기존 모드와 보정 모드에서 각각 161개 표시 프레임을 측정했다. 보정 모드 마지막 실행은 5개 명령 반영, 페이지 오류와 대체 프레임 0개였다.
- 발화 중 조작에서 첫 표시까지 깜빡임 426ms, 끄덕임 387ms, 오른쪽 시선 518ms, 자동 복귀 423ms였다. 눈 개방도 .366 → .075 → .368, 끄덕임 정점 부근 +6.46°, 수평 홍채 상대 위치 .403 → .652 → .515로 관측됐다. 이는 별도 브라우저 재생 결과다.
- 합격을 축하해 달라는 실제 Realtime 텍스트 턴에서 `cog=true`, SERA celebrate, 기쁨 0.8, 수용 7°와 620ms, 시선 회피·복귀를 확인했다. 영상 패킷 194개와 종료 신호를 받았다. 사용자의 카메라나 마이크는 사용하지 않았다.

## 재실행

바로 아래 명령은 이 PC의 개발용 바인드 마운트 환경을 기준으로 한다. Unity 원본에 편집기 코드를 설치하지 않는다. 별도 복사본은 프로젝트와 인접한 SharedPackages를 함께 유지한다. Unity 실행에 그래픽 장치가 필요하다.

```powershell
$env:PYTHONPATH = 'workers/avatar'
.venv/Scripts/python.exe -m app.paired_clip artifacts/cog/paired
.venv/Scripts/python.exe -m app.paired_clip artifacts/cog/challenge --challenge
$project = (Resolve-Path 'tmp/u/SERA-Unity-HDRP').Path
Copy-Item scripts/sera_capture/SeraRigCapture.cs "$project/Assets/Editor/SeraRigCapture.cs"
foreach ($set in @('paired','challenge')) {
  $env:SERA_CAPTURE_OUTPUT = (Resolve-Path "artifacts/cog/$set").Path
  $editor = 'C:/Program Files/Unity/Hub/Editor/6000.3.13f1/Editor/Unity.exe'
  $job = Start-Process $editor -WindowStyle Hidden -Wait -PassThru -ArgumentList "-batchmode -force-d3d11 -projectPath `"$project`" -executeMethod SeraRigCapture.Run -quit -logFile `"$env:SERA_CAPTURE_OUTPUT/Unity.log`""
  if ($job.ExitCode) {throw "Unity capture failed"}
  .venv-perception/Scripts/python.exe -m app.compare_cog "artifacts/cog/$set" --measure
}
```

목표 계수를 다시 계산할 때만 첫 번째 세트에 `--export artifacts/cog/targets.json`을 추가하고 기존 파일과 비교한다. 추가 검증 영상의 값을 기준으로 피팅하지 않는다. 새 실험은 기존 결과를 덮지 않도록 새 출력 경로를 지정한다.

```powershell
$worker = 'empathic-avatar-avatar-worker-trt10-1'
docker cp artifacts/cog/paired/0000.png "${worker}:/tmp/nala.png"
docker exec $worker python -m app.audit_cog --output /tmp/base
docker exec $worker python -m app.audit_cog --output /tmp/refined --cog
docker exec $worker python -m app.audit_cog --output /tmp/ref2 --challenge
docker exec $worker python -m app.audit_cog --output /tmp/test4 --challenge --cog
foreach ($r in @('base','refined','ref2','test4')) {
  New-Item -Type Directory -Force "artifacts/cog/$r"
  docker cp "${worker}:/tmp/$r/." "artifacts/cog/$r"
}
.venv/Scripts/python.exe -m app.compare_cog artifacts/cog/paired artifacts/cog/base artifacts/cog/refined
.venv/Scripts/python.exe -m app.compare_cog artifacts/cog/paired artifacts/cog/base artifacts/cog/refined --split holdout
.venv/Scripts/python.exe -m app.compare_cog artifacts/cog/challenge artifacts/cog/ref2 artifacts/cog/test4
.venv/Scripts/python.exe scripts/sera_capture/compare_video.py artifacts/cog/paired artifacts/cog/base artifacts/cog/refined artifacts/cog/Nala-SERA-Ditto.mp4
.venv/Scripts/python.exe scripts/sera_capture/compare_video.py artifacts/cog/challenge artifacts/cog/ref2 artifacts/cog/test4 artifacts/cog/Nala-Combined.mp4
```

데모별 영상은 두 번째 명령에 `--subject demo-seoyeon --name 서연` 등을 추가하고 출력 파일 이름을 바꾼다. 비교 영상 조립에는 Pillow, imageio-ffmpeg와 맑은 고딕이 필요하다. 브라우저 검사는 Playwright와 Chrome 환경에서 `RIG_METHOD=cog`, `RIG_REVIEW=1`, `RIG_OUTPUT=artifacts/cog/browser`를 지정하고 `node scripts/sera_rig_e2e.cjs`를 실행한다. 표시 프레임 평가는 기존 [검사 절차](ditto-sera-rig-20261216.md)를 따른다.
