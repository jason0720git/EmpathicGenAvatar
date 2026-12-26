# ⑥-G · H05 머리와 상체의 연결, 한국어 조음
2026-12-26 genava-video. ⑥-F 재보정 R을 대조로 같은 H05 원본, 140.4초 합성 한국어 15문답과 제스처 네 시점을 고정한다. 가설은 머리·목·어깨의 영상 차이를 같이 최소화해 전환점을 고르고 양방향 이동을 정밀 추정하면 이중 윤곽이 줄고, 양순음 직전 원본 닫힌 입의 비중을 높이면 조음 누락이 준다는 것이다. 1차는 연결과 조음, 2차는 관찰 결과로 재조정한다. 반전 주변 머리 광류 오차, 목·어깨 경계 변화, 숙임, 양순음과 모음, 소리를 포함한 주관 검토 중 회귀는 운영 보류 사유다. Unity 자료를 사용하지 않는다. 기존 ⑥-F 문헌을 재사용한다.
## 외부 열람 설계 검토 · 승인 대기

DEMO의 미리보기는 127.0.0.1:4173이다. 휴대폰에서 localhost는 휴대폰 자신을 뜻한다. Jason Lab은 ResearchHub의 apps/jason-lab에 원본이 있고 본인 계정으로 접근하는 별도 Sites 서비스다. 기존 로그인 권한은 별도 파일 서버에 자동 전달되지 않는다.

1. 연구 결과 저장소는 DEMO에 둔다. 빌드가 지우는 dist와 실험 중간 파일이 섞인 artifacts를 서비스 경로로 쓰지 않는다. 검증이 끝난 회차에서 선정한 MP4·PNG·미리보기와 목록 JSON만 별도 읽기 전용 폴더에 복사한다. 프레임 수·오디오·파일 해시·저장 공간을 확인한 뒤 목록을 원자적으로 교체한다. 원본과 버전별 결과를 구분하고 백업한다.
2. 결과 전용 사이트에서 날짜·회차·인물·발화별 필터, 이전 회차와 동시 재생, 한쪽 음성만 듣기, 같은 시각 캡처와 구간 링크를 지원한다. 음성이 다르면 동기 비교를 끈다. Jason Lab은 별도 탭으로 연결한다. 목록과 파일 모두 인증하며 임의 경로 열람, 업로드, 모델 호출 및 실험 서버 접근은 제공하지 않는다.
3. 개인 기기에 앱 설치가 가능하면 [Tailscale Serve](https://tailscale.com/docs/features/tailscale-serve)로 해당 사용자만 접근하도록 제한한다. 브라우저만 쓰려면 [Cloudflare Tunnel](https://developers.cloudflare.com/cloudflare-one/networks/connectors/cloudflare-tunnel/)과 [Access](https://developers.cloudflare.com/cloudflare-one/access-controls/applications/http-apps/self-hosted-public-app/)를 함께 검토한다. 도메인과 동영상 전송 조건 확인이 필요하다. [GitHub Pages](https://docs.github.com/en/pages/getting-started-with-github-pages/github-pages-limits)는 사이트 크기와 비공개 영상 관리 측면에서 적합하지 않다.
4. 외부 모바일망에서 비로그인·미승인 계정·직접 MP4 URL 차단, 로그인 후 탐색 요청(HTTP 206), 화면 꺼짐 복귀, 재부팅과 오프라인 표시를 확인한다. DEMO가 꺼져도 보려면 선택 영상만 별도 비공개 객체 저장소로 복제하는 방안을 검토한다.

외부 연결, 앱 설치, Jason Lab 변경, 미디어 업로드는 수행하지 않았다.

## 실험 결과와 판정

[⑥-F 대 ⑥-G](http://localhost:4173/face06i/index.html?v=compare) · [1차 대 2차](http://localhost:4173/face06i/index.html?v=refine). ⑥-F와 같은 25fps, 인물당 320×400, 3510프레임. R은 기존 재보정, J는 고해상도 광류로 연결부를 계산하고 머리·목·소매의 색 차이를 전환 비용에 더했다. CTC 양순음 정렬점 2프레임 전에는 발화 입 모양 가중치를 2%로 낮췄다. K는 J에 빠른 원본 회전 시 얼굴 회전을 감쇠하고 H24의 손 정점 이후 각속도에 따라 같은 상체 영상을 시간 재배치했다. L은 K의 46.8초와 93.6초 전후에서 세라 음성 무음을 검증하고 각 6프레임을 양방향 광류로 다시 이었다. 연속 생성 모델이나 실시간 동작은 아니다. 얼굴 피드백은 같은 F 패스를 사용했다.

|측정|R|J|K|L 최종|
|---|---:|---:|---:|---:|
|46.8초 머리 윗부분과 얼굴 이동 차이 px|.956|1.156|.731|.116|
|93.6초 같은 지표 px|.323|.391|.377|.149|
|99~102초 기울기 최고 속도 °/s|17.47|16.92|10.35|10.35|
|같은 구간 기울기 폭 °|8.96|8.85|9.01|9.01|
|R 방향 전환 구간 머리 윗부분과 얼굴 p95 px|.540|.527|.551|.551|
|같은 시점 머리 끝과 목선 p95 px|.319|.323|.321|.321|
|같은 시점 목선과 어깨 p95 px|.299|.297|.297|.297|

- ⑥-F와 같은 방식으로 측정한 방향 전환 주변 각 버전 자체의 p95는 .540→.492px였으나 시점이 달라진다. R에 맞춰 고정한 104프레임에서는 개선되지 않았다. 목선·어깨는 고정 영역의 영상 특징점 이동 차이다. 머리 윗부분은 얼굴 평행 이동과 기울기에서 예상한 이동과의 차이다. 실제 관절 각도나 이중 윤곽의 직접 측정이 아니다. 전편 최고 오차는 .956→.807px(64.76초), 짧은 숙임은 2→1회, 상하 급반전은 5→7회다.
- 발화 직전 3프레임 중 입술 간격 1.5px 미만, 이후 4프레임 중 2px 초과를 따로 검사했다. 단독 MP4 CRF14에서 30→33/35, 최종 CRF9에서 30→35/35, 닫힘 후 열림까지 29→34/35다. 압축과 검출 오차에 민감하다. 열린 모음 평균 최대 간격은 렌더 기준 7.60→7.67px, 발화 입 벌림과 음량 상관은 .645→.639다. 같은 자동 정렬을 보정과 측정에 사용해 독립적인 한국어 정확도는 알 수 없다.
- 브라우저에서 J의 99초 부근을 듣고, R/L의 전체 음성을 0~36, 33~73, 69~108, 99~끝으로 겹쳐 재생하면서 30개 시점의 화면을 비교했다. 최종 압축 변경 후 118초 부근도 다시 확인했다. 46.8초의 순간적인 튐과 100초 부근 기울기 진입이 덜 급했다. 큰 이중 윤곽은 확인하지 못했으나 전환 때 단발 끝이 여전히 부드럽게 흐려지고, 공감 표현에 웃음기가 남는다. 일부 합성 음성 발음과 규칙적인 문답 길이도 한계다. ⑥-G는 오프라인 후보로 유지하고 운영 승격은 보류한다.
- 다음 제안은 전환점이 없는 연속 상체 원본과 가변 길이의 별도 한국어 대화에서 같은 평가를 반복하는 것이다. 기존 ⑥-F의 문헌만 재사용했고 신규 PaperNest·Obsidian 동기화는 없다. 외부 열람 선택은 별도 승인 대상이다.

## 재현

⑥-F 환경과 로컬 F/R 출력 및 원본이 필요하다. 루트 PowerShell에서 아래 순서로 수행한다. 매체는 로컬 보관한다.

~~~powershell
python scripts/face02/policy.py guard
if ($LASTEXITCODE) {throw "guard"}
python scripts/face06i/join.py J
python scripts/face06i/join.py K
./scripts/face06h/run.ps1 -Jobs J0,J1,J2,K0,K1,K2
python scripts/face06i/bridge.py
$files=Get-ChildItem artifacts/face06h/[JKL][012].npy -Name | ForEach-Object { "artifacts/face06h/$_" }
python scripts/face06h/check.py @files
python scripts/face02/policy.py guard
if ($LASTEXITCODE) {throw "guard"}
python scripts/face06h/check.py report R J K L
python scripts/face06h/check.py hair R J K L
python scripts/face06i/measure.py R J K L
python scripts/face06i/publish.py compare final first refine base bundle
python scripts/face06i/encoded.py
~~~
