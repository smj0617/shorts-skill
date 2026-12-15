"""쇼츠 나레이션 대본(say 문장) 기계 검사. 사용자에게 대본을 보이기 전에 돌린다.

    python .claude/skills/shorts/scripts/script_lint.py <영상 폴더>          # <영상 폴더>/narration/script.json
    python .claude/skills/shorts/scripts/script_lint.py <script.json 경로>   # 지난 판(script.v9.json 등)
    python .claude/skills/shorts/scripts/script_lint.py --text "문장1" "문장2"  # 그릴링의 훅·남길 문장 후보(줄 검사만)

걸린 것마다 `!! <장면> <문장 일부> — <까닭> — <고칠 방향>` 한 줄, 없으면 `OK`. `!!`가 하나라도 있으면 종료 코드 1.
`?? ` 줄은 참고(단정 낱말, 게시된 연작끼리 겹친 끝말)다. 사실 확인이 근거를 붙일 곳이고 종료 코드는 바꾸지 않는다.
뜻·흐름(훅이 억지인지, 비유가 맞는지)은 못 본다. 그건 references/script-judge.md 심사가 본다.

퇴짜 목록 출처(새 퇴짜가 나오면 여기 상수에 더한다):
- 메모리 no-vague-wording / no-word-meaning-gloss / accuracy-over-length
- .scratch/restapi-2-shorts/spec.md '## 의견 목록'(통째로, 맡아 둔, 둡니다, 남습니다, 그대로)
- docs/agents/planning-feedback.md(줄임 명사구·추상 묶음말 "이런 ~ 몇 개로", 2026-12-07 restapi-2 대본판)
- 대본 의견 51쌍(2026-12-15): 다리 말·예고하는 말, 줄임 표어, 이름 붙이기 수, 남길 문장 끝, 단정 낱말.
  같은 날 게시작 9편(restapi-1~7, cookie-1, jwt-1)에서 걸리던 승인 문장에 맞춰 좁혔다:
  '적어 둡니다'·'여러 대 둡니다'·'맡아 둔'은 허용, 낱말풀이는 낱말의 원래 뜻을 푸는 꼴만,
  '취소 버튼' 같은 두 낱말 이름은 반복에서 뺀다.
"""
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

# 뭉뚱그린 말: 가리키는 실체 대신 상태를 흐리게 말하는 낱말. (정규식, 까닭)
VAGUE = [
    (r"필요한 (걸|것을?|거) 다", "뭉뚱그린 말 '필요한 걸 다' — 무엇인지 실제 낱말로"),
    (r"(?<![가-힣])통(한다|합니다|했습니다|해요|하죠)", "뭉뚱그린 말 '통한다' — 무엇이 어떻게 되는지로"),
    (r"잘 (돌아|된다|됩니다|돼)", "뭉뚱그린 말 '잘 된다/돌아간다' — 결과로 무엇이 보이는지로"),
    (r"처리(된다|됩니다|돼요|했습니다|합니다)", "뭉뚱그린 말 '처리된다' — 실제 동작 동사로"),
    (r"(?<![가-힣])다 들고 (오|옵|와|온|올)", "뭉뚱그린 말 '다 들고 오게' — 무엇을 보내는지 실제 낱말로"),
    (r"남(습니다|는다|죠|아요|아 ?있)", "뭉뚱그린 말 '남습니다' — 지우지 않는다/저장된 등 실제 동작으로"),
    (r"그대로(입니다|예요|이죠|다\b| 남| 둡| 둔| 두| 있)", "뭉뚱그린 말 '그대로' — 바꾸지 않는다 등 실제 동작으로"),
    (r"이런 \S+ 몇 (개|가지)", "추상 묶음말 '이런 ~ 몇 개' — 실제 낱말을 늘어놓기"),
]

# '두다'가 본동사일 때만 뭉뚱그린 말이다("그대로 둡니다", "지울지 둘지").
# "적어 둡니다"·"외워 둡니다"(~어/아 두다)와 "여러 대 둡니다"(수량)는 실제 동작이 앞에 있어 허용한다.
_DUDA = re.compile(r"(?<![가-힣])(둡니다|둡니까|둘지)")
_DUDA_WHY = "뭉뚱그린 말 '둡니다' — 지운다/바꾸지 않는다/저장한다로"
_AUX_VOWELS = {0, 1, 4, 6, 9, 10, 14}  # ㅏ ㅐ ㅓ ㅕ ㅘ ㅙ ㅝ: 적어, 맡아, 저장해, 남겨, 외워
_COUNT_UNITS = {"대", "개", "명", "곳", "군데", "장", "줄", "칸", "쌍", "벌", "부"}

# 낱말풀이: 기술 이름(영어·외래어)의 원래 뜻을 풀어 주는 문장(이름은 "개발에서는 ~을 X라고 부릅니다" 한 문장만).
# "~는다는 뜻입니다"처럼 개념이 무엇을 하는지 말하는 문장은 낱말풀이가 아니라서 잡지 않는다.
GLOSS = [
    r"(영어|한자)로",
    r"(이)?라는 뜻",
    r"(이)?란 뜻",
    r"뜻하는 (말|낱말|단어)",
    r"뜻을 가진",
    r"줄임말|준말|의 약자",
    r"에서 (온|따온) (말|이름)",
    r"말 그대로",
]

# AI스러운 다리 말·예고하는 말. (정규식, 까닭) 문장 어디에 있든 걸린다.
BANNED = [
    (r"풀어 ?낸", "AI스러운 문구 '풀어 낸' — 무엇을 어떻게 바꿨는지 실제 동작으로"),
    (r"따로 만들지 않고", "AI스러운 문구 '따로 만들지 않고' — 실제로 하는 일을 긍정문으로"),
    (r"(질문|이야기)[이가] 있습니다", "예고하는 말 '질문이 있습니다' — 예고 없이 그 질문·이야기를 바로"),
    # '알아볼까요'만으로는 안 잡는다("사이트는 어떻게 나를 알아볼까요?"의 알아보다는 예고가 아니다).
    (r"알아(보겠습니다|봅시다|보도록)|[인는은]지 (한번 |같이 |함께 )?알아볼까요|에 대해 알아"
     r"|살펴(보겠습니다|봅시다|볼까요|보죠|보도록)|(소개|설명)(하겠습니다|해 드리겠습니다)"
     r"|이야기해 보겠습니다|말씀드리겠습니다",
     "예고하는 말 '알아보겠습니다' — 예고 없이 내용을 바로"),
]
# 일반화로 장면을 잇는 문장("웹도 같습니다.", "앱에서도 마찬가지입니다."). 두 낱말짜리 문장이거나 '마찬가지'로 끝날 때만
# ("몇 번을 보내도 결과는 같습니다"는 잡지 않는다).
BRIDGE_SENTENCE = [r"^\S+도 (같습니다|똑같습니다)[.!]?$", r"웹도 같습니다", r"도 마찬가지(입니다|예요|죠)[.!]?$"]
BRIDGE_WHY = "AI스러운 다리 말 '웹도 같습니다' 꼴(~도 같습니다/마찬가지입니다) — 다음 장면에서 누가 무엇을 하는지로 바로 잇기"

# 종결어미: 나레이션 문장은 '~니다.', '~까요?', '~요.'로 끝난다. 아니면 줄임 표어·생략("고칠까 다시 보낼까").
_FINAL_ENDINGS = ("다", "죠", "니까", "요")
_NOUN_YO = ("필요", "중요", "수요", "주요", "개요", "소요")

# 이름 붙이는 문장("개발에서는 ~을 X라고 부릅니다")은 한 편에 하나. 이만큼이면 걸린다.
NAMING = r"(이)?라고 (부릅니다|부르죠|불러요|부릅니까)|(이)?라 부릅니다"
NAMING_MAX = 2

# 남길 문장(마지막 장면의 마지막 문장)이 부정어로 끝나면 걸린다.
NEGATIVE_END = r"(않습니다|없습니다|아닙니다|못합니다|않아요|없어요|아니에요|못해요)[.!?\"'”’]*$"

# 단정 낱말: 걸러 내지 않고 '?? ' 참고로만 보인다(사실 확인이 근거를 붙일 곳).
ASSERTIVE = r"(?<![가-힣])(모든|항상|반드시|절대로?|이미|언제나)(?![가-힣])"

# 구어체 낱말: 따옴표 대사 밖에서는 일반적인 말로("통째로" → 전체를 바꾸는).
COLLOQUIAL_WORDS = ["통째로", "되게", "엄청", "근데", "걍", "좀", "막", "뭐", "완전", "애들", "쫌", "젤", "제일루"]
VERB_GE_BEFORE = {"안", "못", "잘", "꼭"}
COLLOQUIAL_ENDINGS = ["거든요", "잖아요", "는데요?", "걸요"]

# 한 문장 글자 수 상한(공백·문장부호 포함). 게시작 6편 분포: 최댓값 75(restapi-1),
# 그다음 61·59·54, 대부분 15~45. 귀로 한 번에 못 읽는 긴 조건절을 거른다.
MAX_SAY_LEN = 80

# 같은 구절 반복: 두 낱말 이상, 공백 빼고 4글자 이상인 구절이 대본 전체에서 이만큼 나오면 걸린다.
REPEAT_MIN_CHARS = 4
REPEAT_MIN_COUNT = 4
REPEAT_MAX_WORDS = 4

# 구절 끝 낱말의 조사·어미를 떼고 비교한다("보내는 방법은/을/으로/입니다"는 같은 구절).
_JOSA = sorted(["은", "는", "이", "가", "을", "를", "에", "의", "로", "으로", "도", "만", "와", "과",
                "에서", "에게", "까지", "부터", "입니다", "이라고", "라고", "이고", "인데", "이죠"],
               key=len, reverse=True)
_QUOTED = re.compile(r"\"[^\"]*\"|'[^']*'|“[^”]*”|‘[^’]*’")
_PUNCT = re.compile(r"[^\w가-힣#]")
_QUOTE_MARK = "〃"  # 따옴표 대사를 지운 자리
_SENTENCE_END = re.compile(r"(?<=[.?!])\s+")
_SERIES_DIR = re.compile(r"(.+)-(\d+)-shorts")
# 이 글자로 끝나는 낱말은 조사·어미가 붙은 꼴로 본다(반복 검사의 '두 낱말 이름' 판정).
_JOSA_EOMI_LAST = set("은는이가을를에의로도만와과서고면어아게지며해여워")


def load(path):
    p = Path(path)
    if p.is_dir():
        p = p / "narration" / "script.json"
    return json.loads(p.read_text(encoding="utf-8"))


def lines_of(script):
    for scene in script.get("scenes", []):
        for line in scene.get("lines", []):
            say = line.get("say", "")
            if say:
                yield scene.get("id", "?"), say


def snippet(say, start=0, width=22):
    begin = max(0, min(start - 6, len(say) - width))
    part = say[begin:begin + width]
    return ("…" if begin > 0 else "") + part + ("…" if begin + width < len(say) else "")


def _stem(word):
    for j in _JOSA:
        if len(word) > len(j) + 1 and word.endswith(j):
            return word[: -len(j)]
    return word


def _words(text):
    return [w for w in (_PUNCT.sub("", t) for t in text.split()) if w]


def _jamo(ch):
    """한글 음절의 (중성, 종성) 번호. 한글 음절이 아니면 None."""
    code = ord(ch) - 0xAC00
    if not 0 <= code < 11172:
        return None
    return (code // 28) % 21, code % 28


def _aux_or_count_before(text):
    """'둡니다' 바로 앞 낱말이 '~어/아' 꼴 동사(적어, 외워)이거나 수량(여러 대, 3개)인가."""
    words = _words(text)
    if not words:
        return False
    prev = words[-1]
    if prev in _COUNT_UNITS or re.fullmatch(r"\d+\D{1,2}", prev):
        return True
    if prev[-1] in "가서와과":  # 조사(서버가, 서버에서, 앱과)
        return False
    jamo = _jamo(prev[-1])
    return bool(jamo) and jamo[1] == 0 and jamo[0] in _AUX_VOWELS


def _sentences(text):
    """따옴표 대사를 지운 자리(〃)로 바꾸고 문장으로 나눈다."""
    plain = _QUOTED.sub(_QUOTE_MARK, text)
    return [s.strip() for s in _SENTENCE_END.split(plain) if s.strip()]


def check_line(scene, say):
    found = []
    for pattern, why in VAGUE + BANNED:
        m = re.search(pattern, say)
        if m:
            found.append((scene, snippet(say, m.start()), why))
    for m in _DUDA.finditer(say):
        if not _aux_or_count_before(say[:m.start()]):
            found.append((scene, snippet(say, m.start()), _DUDA_WHY))
            break
    for pattern in GLOSS:
        m = re.search(pattern, say)
        if m:
            found.append((scene, snippet(say, m.start()), "낱말풀이 — 이름은 '개발에서는 ~을 X라고 부릅니다' 한 문장만"))
            break
    for sentence in _sentences(say):
        if any(re.search(p, sentence) for p in BRIDGE_SENTENCE):
            found.append((scene, snippet(sentence), BRIDGE_WHY))
    if len(say) > MAX_SAY_LEN:
        found.append((scene, snippet(say), f"한 문장 {len(say)}자(상한 {MAX_SAY_LEN}) — 사실 하나씩 두 문장으로"))
    plain = _QUOTED.sub(" ", say)
    words = _words(plain)
    for i, word in enumerate(words):
        if word == "되게" and i > 0 and words[i - 1] in VERB_GE_BEFORE:
            continue  # "안 되게 합니다"는 동사 '되다'
        if word in COLLOQUIAL_WORDS or any(word.endswith(e) for e in COLLOQUIAL_ENDINGS):
            found.append((scene, snippet(say, say.find(word)), f"구어체 '{word}' — 따옴표 대사 밖에서는 일반적인 말로"))
    return found


def note_line(scene, say):
    """참고(??)로만 보일 것: 단정 낱말."""
    return [(scene, snippet(say, m.start()), f"단정 낱말 '{m.group(1)}' — 사실 확인 근거를 붙이거나 '많은'·'대개'로 좁히기")
            for m in re.finditer(ASSERTIVE, say)]


def _unfinished(sentence):
    core = sentence.rstrip(" .?!…~,;:)]")
    if not core or core.endswith(_QUOTE_MARK):  # 따옴표 대사로 끝난 문장은 보지 않는다
        return False
    return core.endswith(_NOUN_YO) or not core.endswith(_FINAL_ENDINGS)


def check_endings(lines):
    """종결어미 없이 끝난 문장. 한 문장이 여러 줄에 걸칠 수 있어, 문장부호로 안 끝난 줄은 다음 줄에 잇는다."""
    found = []
    tail, scene = "", None
    for scene, say in lines:
        parts = _SENTENCE_END.split((tail + " " + _QUOTED.sub(_QUOTE_MARK, say)).strip())
        tail = "" if re.search(r"[.?!]$", parts[-1]) else parts.pop()
        found.extend(_unfinished_found(scene, parts))
    if tail:
        found.extend(_unfinished_found(scene, [tail]))
    return found


def _unfinished_found(scene, sentences):
    return [(scene, snippet(s, len(s)), "종결어미 없이 끝난 문장 — 줄임 표어 말고 주어·목적어·서술어가 다 있는 문장으로")
            for s in sentences if _unfinished(s)]


def check_naming(lines):
    hits = [(scene, say, m) for scene, say in lines for m in [re.search(NAMING, say)] if m]
    if len(hits) < NAMING_MAX:
        return []
    return [(scene, snippet(say, m.start()), f"이름 붙이는 문장이 {len(hits)}개 — 한 편에 이름 하나, 주제 밖 용어는 이름 없이 풀어서")
            for scene, say, m in hits[1:]]


def _ending(script):
    """남길 문장: 마지막 장면의 마지막 문장. (장면, 문장) 또는 None."""
    for scene in reversed(script.get("scenes", [])):
        says = [line.get("say", "") for line in scene.get("lines", []) if line.get("say")]
        if says:
            return scene.get("id", "?"), _SENTENCE_END.split(" ".join(says).strip())[-1]
    return None


def check_ending(script):
    end = _ending(script)
    if end and re.search(NEGATIVE_END, end[1]):
        return [(end[0], snippet(end[1], len(end[1])), "남길 문장이 부정어로 끝남 — 무엇을 하는지 긍정문으로 마무리")]
    return []


def _video_dir(path):
    """경로가 든 <이름>-<번호>-shorts 꼴 영상 폴더. 없으면 None."""
    p = Path(path).resolve()
    return next((d for d in [p, *p.parents] if _SERIES_DIR.fullmatch(d.name)), None)


def _published(video):
    try:
        return bool(json.loads((video / "publish-state.json").read_text(encoding="utf-8")).get("video_id"))
    except (OSError, ValueError, AttributeError):
        return False


def series_overlap(script, path):
    """같은 연작 다른 편과 남길 문장의 마지막 어절이 같으면 (이 편이 게시됐는가, 항목). 아니면 None."""
    end = _ending(script)
    video = _video_dir(path) if path else None
    words = _words(end[1]) if end else []
    if not video or not words:
        return None
    name, num = _SERIES_DIR.fullmatch(video.name).groups()
    same = []
    for other in sorted(video.parent.glob(f"{name}-*-shorts")):
        m = _SERIES_DIR.fullmatch(other.name)
        if not m or m.group(1) != name or m.group(2) == num:
            continue
        try:
            other_end = _ending(load(other))
        except (OSError, ValueError):
            continue  # 대본이 없는 편은 건너뛴다
        if other_end and _words(other_end[1])[-1:] == words[-1:]:
            same.append(f"{name}-{m.group(2)}")
    if not same:
        return None
    why = f"남길 문장 끝말 '{words[-1]}'가 {'·'.join(same)} 편과 같음 — 연작 안에서 끝말이 겹치지 않게 다른 꼴로"
    return _published(video), (end[0], snippet(end[1], len(end[1])), why)


def _bare_noun(word):
    """조사·어미가 안 붙은 명사 꼴인가(취소, 레스트, API). 관형형(보내는, 고친, 보낼)은 아니다."""
    if len(word) < 2 or word[-1] in _JOSA_EOMI_LAST:
        return False
    jamo = _jamo(word[-1])
    return jamo is None or jamo[1] not in (4, 8)  # ㄴ·ㄹ 받침은 관형형일 수 있다


def check_repeats(lines):
    counts = defaultdict(int)
    first = {}
    shown = {}
    josa_tail = set()  # 끝 낱말에 조사가 붙어 나온 적이 있는 구절(끝 낱말이 명사)
    for scene, say in lines:
        words = _words(say)
        for n in range(2, REPEAT_MAX_WORDS + 1):
            for i in range(len(words) - n + 1):
                key = tuple(words[i:i + n - 1]) + (_stem(words[i + n - 1]),)
                if len("".join(key)) < REPEAT_MIN_CHARS:
                    continue
                counts[key] += 1
                first.setdefault(key, scene)
                shown.setdefault(key, " ".join(key))
                if key[-1] != words[i + n - 1]:
                    josa_tail.add(key)
    # "취소 버튼"처럼 명사 둘로 된 이름은 그 자체가 가리키는 이름이라 반복으로 치지 않는다.
    hits = [k for k, c in counts.items() if c >= REPEAT_MIN_COUNT
            and not (len(k) == 2 and _bare_noun(k[0]) and k in josa_tail)]
    # 더 긴 반복 구절에 들어 있는 짧은 구절은 따로 보고하지 않는다(같은 횟수일 때만).
    keep = [k for k in hits
            if not any(len(o) > len(k) and counts[o] >= counts[k] and " ".join(k) in " ".join(o)
                       for o in hits)]
    keep.sort(key=lambda k: -counts[k])
    return [(first[k], f"\"{shown[k]}\"", f"같은 구절이 대본 전체에서 {counts[k]}번 반복 — 가리키는 것을 이름이나 다른 말로")
            for k in keep]


def lint(script, path=None):
    """걸린 것(!!) 목록. path(영상 폴더나 script.json)를 주면 연작 끝말 겹침도 본다."""
    lines = list(lines_of(script))
    found = []
    for scene, say in lines:
        found.extend(check_line(scene, say))
    found.extend(check_endings(lines))
    found.extend(check_naming(lines))
    found.extend(check_ending(script))
    overlap = series_overlap(script, path)
    if overlap and not overlap[0]:
        found.append(overlap[1])
    found.extend(check_repeats(lines))
    return found


def notes(script, path=None):
    """참고(??) 목록: 단정 낱말, 이미 게시된 편의 연작 끝말 겹침. 종료 코드에 영향 없다."""
    noted = [n for scene, say in lines_of(script) for n in note_line(scene, say)]
    overlap = series_overlap(script, path)
    if overlap and overlap[0]:
        noted.append(overlap[1])
    return noted


def lint_text(texts):
    """script.json 없이 문장만 검사(줄 검사만, 반복·이름 수·남길 문장 검사는 뺀다). (걸린 것, 참고)."""
    found, noted = [], []
    for i, text in enumerate(texts, 1):
        label = f"문장{i}"
        found.extend(check_line(label, text))
        found.extend(check_endings([(label, text)]))
        noted.extend(note_line(label, text))
    return found, noted


def main(argv):
    args = argv[1:]
    if len(args) >= 2 and args[0] == "--text":
        found, noted = lint_text(args[1:])
    elif len(args) == 1 and not args[0].startswith("--"):
        script = load(args[0])
        found, noted = lint(script, args[0]), notes(script, args[0])
    else:
        print("사용: script_lint.py <영상 폴더 | script.json>\n      script_lint.py --text \"문장\" [\"문장\" …]", file=sys.stderr)
        return 2
    if not found and not noted:
        print("OK")
        return 0
    for mark, items in (("!!", found), ("??", noted)):
        for scene, part, why in items:
            print(f"{mark} {scene} {part} — {why}")
    return 1 if found else 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main(sys.argv))
