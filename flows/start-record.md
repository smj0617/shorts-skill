# 곡 받기와 녹음 (`/shorts <주제>` S6, 단계 3)

`<영상>`, `PY`의 뜻과 S1~S4는 [start.md](start.md)에 있다. 기획안 승인([start-rough.md](start-rough.md)) 다음에 온다.

## S6 — 곡 받기와 녹음 (단계 3)

녹음은 곡 파일이 필요 없으므로 곡 받기를 기다리지 않는다. 3단계에 들어서면 같은 메시지에서 셋을 함께 한다: 곡 받기 안내(사용자 차례), 녹음 문턱 묻기(아래 "녹음" 3, 사용자 차례), 낙서 그리기([make.md](make.md) M1, 움직임 없음). 녹음은 사용자의 "네"가 오는 대로 백그라운드로 돌린다.

### 녹음

1. 승인된 기획안 대본으로 `<영상>/narration/script.json`을 맞춘다(S5 대본판에서 옮긴 초안). 장면 id는 기획안 장면 목록의 id, `say`는 읽을 글, `cap`은 자막 글자다. `style`은 `"a"`(고정 말투, `docs/agents/shorts-defaults.md` "TTS")로 둔다. 곡 분위기에 맞춘다고 바꾸지 않는다(형식은 `make_tts.py` 첫 주석).
2. `<영상>/video.json`의 `keep`(남길 문장), `plan`(장면 id 순서, 배치는 아래 "곡 구간과 말 배치"), `ending.keep_lines`를 기획안대로 적는다.
3. **녹음 문턱**(다시 녹음 포함): TTS 요청을 보내기 전에 멈춘다. `<영상>/narration`에서 `python speed.py`로 대본 길이를 다시 재고 `python tts_budget.py`로 오늘 남은 횟수를 본다(둘 다 요청 없음). 그다음 녹음할 장면마다 읽힐 말(`say`) 전체를 답변 본문에 장면 id별로 다 적고(파일 링크만 주지 않는다), 녹음 계획(요청 횟수, 오늘 남은 횟수, `나레이션 n초 + 엔딩 3초 = 약 m초`)과 함께 "이대로 녹음할까요?"를 묻는다. 기획안 승인이 있어도 묻고, 번호 질문에 넣지 않고 따로 묻는다(한도를 쓰고 되돌리기 어려워). 사용자의 명시적인 "네" 없이는 `make_tts.py`를 부르지 않는다. 사용자가 먼저 녹음을 지시했으면("녹음해", "… 바꾸고 다시 녹음해") 그 글이 승낙이다. 되묻지 않고 그 턴에 녹음을 돌리고, 녹음하는 대본은 같은 답변에 적는다(2026-12-15 사용자 "녹음하라고 하면 녹음되게 해". 훅 `tts_guard.py`도 녹음 지시를 승낙으로 읽는다. "보여 주고 녹음하자"처럼 미루는 말이 붙으면 아니다). 대본 의견이 오면 기획안과 `script.json`을 고치고 같은 방식으로 다시 묻는다.
4. "네"가 오면 녹음을 백그라운드로 돌린다(Bash `run_in_background`, 또는 effort `low` 에이전트 하나). `<영상>/narration`에서:
   1. `PY make_tts.py`: 대본 전체를 요청 1회로 녹음해 `parts/<장면 id>.wav`로 자른다. 요청 전에 `script_lint.py`를 스스로 돌려 `!!`가 있으면 요청을 보내지 않는다(사용자가 이미 승인한 문장이면 `--lint-ok`로 건너뛴다). 자른 뒤 장면 안의 쉼을 0.2초로 줄이고, 400~420자/분 밖이면 atempo로 410에 맞춰 숫자(자/분, 0.4초 넘는 쉼 비율, 건 atempo)를 찍는다(제작 기본값 "TTS"의 목소리 목표). 필요한 atempo가 0.9~1.12 밖이면 맞추지 않고 `!!`를 낸다. `!!`가 뜨면 사용자에게 알리고 미리보기로 넘기지 않는다. 맞추기만 다시 할 때는 `python make_tts.py --fit`(요청 없음).
   2. `make_tts.py`가 장면 경계가 맞지 않는다며 멈추면 그 메시지대로 `--split`로 다시 자른다(요청 없음).
   3. `TTS 한도`로 멈추면 요청은 나가지 않았다. 메시지의 "다시 쓸 수 있는 시각"을 알리고 녹음을 그 뒤로 미룬다. 한도 오류나 시간 초과가 나면 장부가 그날을 막는다. 그날은 다시 돌리지 않는다.
5. 녹음이 끝나면 `python tts_budget.py`를 보고 한 줄로 알린다: "녹음 완료, TTS n회 사용, 오늘 남은 m회".

### 곡 받기

고른 곡이 곡 목록에 있으면 받을 것이 없다(샘플을 만들며 받은 보관함 곡도 여기에 든다). 그렇다고 알리고 끝. 아니면 [references/music.md](../references/music.md) "곡 받기"대로 받는다.

### 곡 구간과 말 배치 (옛 이름 "곡 구간과 타격점")

기본은 말을 바로 잇는다: 장면을 곡의 센 대목에 맞추지 않고, 앞 말이 끝나면 다음 장면의 말이 이어진다(2026-12-15 사용자 "곡맞춤 이런거에 맞추지말고 바로이어". openapi-typescript-1: name 장면을 곡 peak에 묶어 1:29에 말 없는 5.66초가 생겼고 같은 의견이 세 번 나왔다). 곡 맞춤은 사용자가 원한다고 했을 때만 한다(아래 5). 곡이 곡 목록에 있으면 바로 한다.

1. `video.json`의 `music.src`를 `../music/<파일 이름>`으로, `music.cuts`를 기획안의 구간(원곡 초)으로 적는다. 구간마다 `python music/find_music.py preview "music/<파일 이름>" --start <초> --end <초>`로 미리 듣기 mp3를 만들어 SendUserFile로 들려준다. 녹음 뒤 구간을 옮겨야 하면(제작 기본값 "곡과 배치") 바꾼 구간의 미리 듣기를 들려주고 승인받은 뒤 적는다.
2. `plan`은 장면 id를 순서대로 적고 첫 장면에만 `"at": 0.0`을 둔다. `music.hits`는 `[]`로 둔다. `music.landmarks`에는 움직임 계획이 읽을 표지(합주, 마지막 화음 등)를 직접 재서 이름을 붙여 적는다: 구간 안에서 음량이 갑자기 커지는 어택을 찾는다(예: `ffmpeg -i <곡> -af ebur128=metadata=1,ametadata=print:key=lavfi.r128.M -f null -`의 0.1초 단위 순간 음량).
3. 녹음이 끝났으면 `<영상>/narration`에서 `python make_timeline.py`. 그다음 엔딩을 말에 맞춘다: 템플릿의 `ending.start`·`keep_at`·`logo_at`은 예시 landmark(`seam`, `final_chord`) 그대로라, 말을 바로 이으면 남길 문장이 그 자리에 오지 않는다. `timing.json`에서 남길 문장 장면의 시작과 마지막 말 끝을 읽어 `start`·`keep_at`은 남길 문장 시작(숫자), `logo_at`은 마지막 말 끝 + 0.5초(숫자)로 적고 다시 돌린다. 로고는 마지막 말 끝에서 0.5~1초 안에 나온다(openapi-typescript-1: 말 끝 뒤 8초는 새 정보 없이 길이만 늘렸다).
4. `make_timeline.py`를 `!!` 없이 끝낸다. `!!`는 말과 말 사이 말 없는 구간이 1.5초를 넘거나 마지막 말 끝에서 로고까지 1.0초를 넘을 때 뜬다(종료 코드는 그대로라 출력을 읽어야 보인다). 그 줄의 "까닭 후보 → 할 일"대로 `plan`·`breath`·`ending.logo_at`을 고친다. 일부러 둔 쉼만 `video.json` 맨 위 `allow_gaps` 배열에 적는다: 쉼 뒤에 말하는 장면 id(`"name"`), 장면 안의 줄은 `"장면:줄번호"`(`"use:1"`), 로고 앞은 `"logo"`(`holds`가 양수인 줄은 저절로 건너뛴다). `TimelineError`(나레이션 겹침)가 나면 대본이 아니라 `plan`의 `at`·`holds`를 고친다. 그다음 `python -m unittest test_music test_timeline`.
5. 사용자가 곡 맞춤을 원할 때만: 맞출 장면의 `plan`에 `at`(숫자나 landmark 이름)·`between`을, `music.hits`에 landmark 이름을 적는다. `hits`를 적으면 타격점 앞 0.3초~뒤 0.6초에 걸린 나레이션이 `TimelineError`로 멈추고, 그때도 대본이 아니라 `plan`의 `at`·`between`·`holds`를 고친다.
6. `make_timeline.py`가 찍는 이음매 검수를 본다. BAD가 있으면 들려 주지 않고 고친다(`PY narration/seam/check_seams.py video.json --cuts ...`로 후보를 잰다). 곡을 들려 줄 때는 WARN 이음매의 영상 시각만 "들어 볼 곳"으로 짚는다([references/seam.md](../references/seam.md) 7).

S6 완료: 곡이 곡 목록에 있고 출처 표기를 보여 줬다. `narration/parts/`에 장면마다 녹음이 있다. `make_timeline.py`가 오류도 `!!`도 없이 돌았고 테스트가 통과한다. 그러면 [make.md](make.md) M2로 간다.
