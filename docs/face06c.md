# 얼굴 ⑥-B2 · H05
사전 설계. genava-video. H05 GENEA+영상 Ditto 기준으로 LongCat Avatar 1.6과 실제 촬영 영상 Ditto를 동일 joy1·sad1으로 비교한다. 가설은 자연스러운 상체 원본이 머리·옷·어깨의 동반 움직임을 개선한다는 것이다. 원본과 다른 인물은 모델 순위에서 제외한다. 원본 음성 누출, 입 밀림, 심한 왜곡, 인물 변화, 사용범위 미확인 시 운영 보류. 사람 표정 정답으로 사용하지 않는다.


## 입력과 환경

- 2026-12-23, RTX 5090 32GB 1장, 16kHz mono WAV joy1·sad1 4.68초, 117프레임. H05는 5번째 민트 카디건 후보를 상반신으로 확장했다. 이전 H03 비교 페이지와 기존 서비스는 유지한다.
- 기준은 [⑥-B1](face06b.md)의 GENEA 목·어깨 궤적과 창밖 잎 동작을 H05에 적용한 560×700 영상 Ditto TRT10 10스텝이다.
- [LongCat-Video-Avatar 1.6 가중치](https://huggingface.co/meituan-longcat/LongCat-Video-Avatar-1.6)와 [공식 구현](https://github.com/meituan-longcat/LongCat-Video/tree/58eb336edc5c8c63389838727e40b8c18434e54e)을 사용한다. 음성은 기존 WAV를 사용해 보컬 분리를 생략한다. Whisper와 UMT5를 별도 프로세스에서 처리하고 단일 GPU에 INT8 DiT, BF16 VAE, 4스텝씩 교체하는 LoRA A/B를 올린다. 단일 샘플의 어텐션은 PyTorch SDPA로 대체한다. 320×400 원본을 560×700으로 확대하므로 화질 차이를 고려한다. 감정별 영어 프롬프트를 주며 SERA 정책은 미적용이다.
- [KATRIN BOLOVTSOVA · Pexels 4053048](https://www.pexels.com/video/a-woman-in-a-video-call-while-staying-at-home-4053048/)의 첫 117프레임 중앙 부근을 자르고 원음은 제거했다. 실사 영상에는 한국어 합성 음성을 붙였다. 출연자의 발언이나 지지로 해석하지 않는다. 로컬 기술 검토만 진행하며 학습 및 인물별 정답에 사용하지 않는다. 실사 소스는 H05와 다른 인물이며 카메라·조명·발화·시선도 다르다.

## 재현

1. 프로젝트 루트에서 python scripts/face02/policy.py를 실행하고 artifacts/face06c에 ⑥-B1의 joy1.wav·sad1.wav, apps/api/app/assets/call-H05.png 사본 H05.png, 위 출처의 무음 영상 stock.mp4를 준비한다. 촬영본의 소리는 사용하지 않는다.
2. python scripts/face06b/source.py --h05로 만든 H05 입력을 artifacts/face06c에 복사한다. scripts/face06c에서 stock.py가 실사 크롭을 만들고 start.ps1이 기존 TRT10 워커에서 영상 Ditto를 실행한다. Fixed 조건은 같은 조건에 relative_d=False를 적용한 추가 입력이다. 재실행 시 /tmp/f06c의 기존 출력이 재사용되므로 입력을 변경할 때는 별도 작업 경로를 사용한다.
3. LongCat은 Linux GPU 격리 환경에서 /study에 artifacts/face06c를 연결한다. /study/LongCat에 위 커밋을 두고 PYTHONPATH에 추가한다. PyTorch 2.11 cu128, diffusers 0.35.1, transformers 4.49.0, tokenizers 0.21.4, accelerate 1.6.0, huggingface-hub 0.34.4 사용. /study/weights에 공식 저장소명대로 LongCat-Video의 tokenizer·text_encoder·vae, LongCat-Video-Avatar-1.6의 base_model_int8·scheduler·whisper-large-v3·loraA·loraB를 둔다. longcat.py를 audio, text, render 인자로 순차 실행한다. 두 번째 LoRA로 바뀔 때 첫 번째를 CPU로 이동한다. 자체 어텐션 대체는 단일 샘플용이며 원 구현과의 수치 동등성은 확인하지 않았다.
4. 루트에서 scripts/face06c/export.py에 --pre, --fixed, 인자 없음 순으로 적용하고 tuned.py, check.py, pnpm build를 실행한다. 실제 비교실은 [⑥-B2](http://localhost:4173/face06c/index.html)이다. 모델·영상·음성·검증 자료는 로컬 전용이다.

## 판정 · ⑥-B2

[기쁨](http://localhost:4173/face06c/index.html?s=joy1&m=tuned) · [슬픔](http://localhost:4173/face06c/index.html?s=sad1&m=tuned) · [실사 보정](http://localhost:4173/face06c/index.html?s=sad1&m=fixpair)

각 발화의 모든 방식은 동일 AAC 해시다. 브라우저에서 소리를 녹음하면서 기본 합본, 화면 80ms 선행 합본, 실사 보정 비교, 방식별 조정 합본을 각각 두 발화로 끝까지 재생했다. 프레임에서 확인한 관찰과 8개 출력 936프레임의 계측을 함께 기록한다.

| 방식 | 기쁨 원본 → 80ms | 슬픔 원본 → 80ms | 기쁨·슬픔 말끝 입술 간격 px |
|---|---:|---:|---:|
| H05 GENEA + Ditto | 0.654 → 0.765 | 0.495 → 0.551 | 4.53 / 0.43 |
| H05 LongCat | 0.681 → 0.672 | 0.503 → 0.399 | 0.42 / 0.25 |
| 촬영 + Ditto | 0.675 → 0.691 | 0.472 → 0.524 | 17.08 / 11.75 |
| 촬영 + Ditto 절대 제어 | 0.620 → 0.713 | 0.588 → 0.626 | 10.02 / 1.60 |

동일한 가운데 107개 음성 구간에서 40ms RMS와 MediaPipe 13·14번 입술 거리의 피어슨 상관을 구했다. 말끝은 마지막 12장 중앙값이다. 웃을 때 치아가 보여도 입술 간격은 커진다. 절대값은 인물·구도에 민감하며 두 발화 내에서 선택한 조정량이다. 한국어 음소 정답률로 해석할 수 없다.

- 기쁨 ‘와’에서 LongCat은 눈을 한 번 감으며 입을 둥글게 만들고, ‘해냈어요’에서 머리와 단발이 함께 기울고 약 2.7초에 눈가와 볼이 웃는다. H05에서 연결감이 가장 좋다. 원본 얼굴과 눈매, 머리 볼륨에 차이가 나고 가디건 단추 모양이 바뀐다. Ditto는 눈과 상체가 상대적으로 굳어 있다.
- 슬픔 ‘마음이 아파요’에서 두 H05 모두 말끝에 미소가 남는다. 촬영 영상은 어깨·손·시선의 동반 반응이 자연스럽지만 원본 웃음이 슬픈 대화에 어울리지 않는다. relative_d=False로 바꾸면 웃는 입이 줄고 턱이 다소 경직된다.
- tuned.py가 만드는 기본 비교에서는 H05 Ditto만 화면을 2프레임 앞당기고 끝 2프레임을 유지한다. 실사는 슬픔만 절대 제어로 바꾼다. LongCat은 기본 시차를 유지한다. 소리를 함께 확인했을 때 기쁨의 첫 단어 뒤 쉼은 개선되지만 슬픔의 미소는 해결되지 않았다.
- LongCat 추론은 38.82초와 39.21초, 약 3fps다. 텍스트·오디오 준비 및 모델 로딩을 제외한 생성 시간이다. 프로세스 최대 할당은 약 19.1GiB다. 사전 제작 후보로 남기고 실시간 승격은 보류한다. 다음은 중립 경청·진지한 발화 클립을 만들고 다른 문장으로 재더빙해서 말끝의 원래 발음 잔류와 H05 외형 일관성을 확인한다. SERA 감정 정책 적용은 별도 검증이다.
