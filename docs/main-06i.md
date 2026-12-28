# GenAva-Video MAIN 인계와 ⑥-I 사전 계획

2026-12-28 · [⑥-H 기록](face06j.md) · [연구 큐](research-queue.md)

ResearchHub ID는 genava-video다. MAIN에서 오프라인·GPU 작업을 맡고 현장 요청은 DEMO에 남긴다. 연구 시작 전 Hub의 lab.ps1 plan genava-video와 실제 실행 상태를 확인한다. 이번 복원은 고정 회귀이며 회차에 산입하지 않는다.

## ⑥-H 복원

- 기준 d905479. MAIN.txt의 두 ZIP 해시와 ditto-sha256.txt 28개 항목이 일치했다. Ditto c3e47eee2e626500017a0556b470d6d4182f85e8에 워커 패치를 적용하고 역검사했다. 기존 모델과 입력은 로컬에만 둔다.
- 저장소 .venv는 Python 3.11이다. 한국어 정렬은 이 저장소의 artifacts/hf를 HF_HOME으로 지정한다. kresnik/wav2vec2-large-xlsr-korean의 로컬 1초 무음 추론은 49×1205 logits를 반환했다. 음소 정확도는 미검증이다.
- [②](face02.md)의 STEER inputs.npz와 CK+ 문헌을 복원했다. 매 실행과 판정 전에 .venv/Scripts/python scripts/face02/policy.py guard를 실행한다. scripts/face06j/audit.py로 인계 MP4 재측정 시 양순음 32→33/34, 별도 7→7/8, 모음 벌림 1.887→3.193px, 폭 1.799→4.744px였다.
- 로컬 열람은 저장소 루트에서 아래 서버를 실행한 후 [비교](http://127.0.0.1:4173/face06j/index.html?v=compare)로 한다. ⑥-H 이전 미디어와 TTS 키는 이관 범위 밖이다.

Chrome에서 119.12초 탐색까지 검증한 로컬 서버 명령이다. PowerShell에서 실행한다.

```powershell
.venv/Scripts/python -c "import uvicorn; from starlette.staticfiles import StaticFiles; uvicorn.run(StaticFiles(directory='apps/web/public',html=True),host='127.0.0.1',port=4173)"
```

## ⑥-I 자료 검토

MAIN의 KOR_VOICE_3DFACE 분할 파일 21개에서 ZIP 중앙 디렉터리를 읽었다. 학습과 검증은 각각 WAV 4,000/500개, 정면 PNG·OBJ·JSON 각 461,043/58,397개다. 두 분할 각각에서 PNG·OBJ·JSON의 전체 프레임 ID 집합이 일치하고 모든 발화 ID가 WAV와 연결된다. 양쪽에서 각 형식 한 건씩 압축 해제와 CRC를 확인했다. JSON에는 subject, script, video, image, audio, 3d_data가 있다. 전체 무결성·시간 대응·주석 생성 방식·이용 승인 범위는 별도 확인이 필요하다. 양쪽 Model ID 10개가 모두 겹치고 파일명 기준 문장 번호(S) 교집합은 0이다. 대본 문자열 중복은 별도 점검한다.

NalaLipSync korean-v8의 tcn17과 gru17은 평균·표준편차 105차원, 은닉 24, 출력 13이다. TCN은 커널 3인 합성곱 세 블록을 쓴다. chosen.json의 5,982프레임에서 TCN과 GRU 모두 양성 386 중 271개를 검출했으며 오검출은 533/611개였다. 기존 실험 내부 수치다. ResearchHub의 한국어 립싱크 단계별 개선 ㉝에서 B11의 과폐쇄를 제한한 B13은 빠른 전환 방향이 B6와 같은 39/56이었다. 움직임 크기와 오닫힘을 함께 점검할 근거다. 입력 특징과 정답 정의가 다른 Ditto에 가중치나 임계값을 이식하지 않는다. Unity·CC5·A2F 출력은 기준이나 보정에 쓰지 않는다.

## 다음 연구의 승인 조건과 순서

1. 71683 이용 근거와 출처, 주석의 사람 검수 범위·동기·좌표계를 문서화한다. 독립 검증과 거부 테스트 후에만 정책에 등록한다. 미충족 시 연구를 중단한다. 현재 허용 목록은 변경하지 않았다.
2. 화자 2명을 외부 평가에 고정하고 나머지 8명 중 2명으로 개발한다. 정규화 대본 중복까지 제거하고 분리 목록을 먼저 동결한다. 실제 수동 주석으로 양순음 시작·해제, 모음, 휴지와 불확실 구간을 구분한다. CTC는 정렬 보조로만 쓴다.
3. 가설은 인과적 음성 특징과 짧은 닫힘·해제 예측으로 짧은 ‘부’를 개선할 수 있다는 것이다. 동일 음원·초상·시드·25fps·눈·고개 제어를 고정한다. Ditto 기본, ⑥-H 오프라인 보조 비교, 음성 단독 TCN과 GRU를 비교한다. 온라인 경로에 미래 대본·영상·정답·2차 보정을 넣지 않는다.
4. 제안 기준은 화자별 양순음 F1 평균 0.03 이상 개선, 비양순음 오닫힘률 증가 1%p 이하, 개폐 시점 절대오차 중앙값 40ms 이하, 추가 처리 p95 40ms 이하다. 모음 분리와 깜박임 회귀, 119.12초 구간, 버퍼를 포함한 전체 지연도 보고한다. 미측정 또는 기준 미달 시 승격을 보류한다.
5. 새 연구는 ResearchHub 공통 절차로 별도 등록한다. 원본과 개별 결과는 로컬에 유지하며 검증된 집계와 결정만 게시한다.

## MAIN 고정 회귀 검증

RTX 5090, 드라이버 610.88, TensorRT 10.8.0.43. [엔진 절차](ditto-tensorrt10-rtx5090.md)의 지원 모델 12개가 모두 빌드와 실행을 통과했다. 대체 warp_network_ori는 파싱 불가다. 실제 warp_network의 PyTorch 대비 최대 절대오차 0.008789, 평균 0.000350으로 두 한계 0.03과 0.003 이내다. 엔진은 Docker의 empathic-avatar 프로젝트 전용 avatar-data 볼륨에 보관한다.

기존 level·prior 입력과 art 관측 CSV를 고정해 scripts/face06j/run.ps1의 tuned0~2와 baseline0~2를 다시 실행했다. TTS·CTC·1차 보정은 다시 수행하지 않았다. 기존 export.video로 각 3,510프레임, 25fps, 140.4초 영상을 별도 이름으로 내보내고 오디오 구간별 정렬 검사를 통과했다. [MAIN 비교 영상](http://127.0.0.1:4173/face05/media/j/main-compare.mp4)은 로컬 전용이다.

| 최종 영상 지표 | MAIN 기준판 | MAIN 재보정판 | DEMO 재보정판 |
|---|---:|---:|---:|
| 양순음 닫힘 후 열림 | 32/34 | 33/34 | 33/34 |
| 별도 문답 | 7/8 | 7/8 | 7/8 |
| 모음 벌림 차이 px | 1.875 | 3.209 | 3.193 |
| 모음 폭 차이 px | 1.768 | 4.726 | 4.744 |

제목 영역을 제외한 재보정판 전체 프레임의 평균 절대 채널 차이 1.016/255. 양순음 결과와 모음 분리 개선 방향을 재현했다. 픽셀 차이가 있으며 실시간 성능과 독립 화자 일반화는 미검증이다.
