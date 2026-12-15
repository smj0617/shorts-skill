"""제작 회고 R1·게시 완료 C4-5의 "추세" 숫자를 명세에서 센다(손셈 대신).

    python .claude/skills/shorts/scripts/review_counts.py restapi-1          # 또는 restapi-1-shorts

명세 `.scratch/<영상>/spec.md`의 `## 의견 목록`(과 `## Comments`, 예전 영상은 미리보기 의견을 거기 적었다)을 줄마다 읽어
summary.md "추세" 표에 붙일 표 한 줄, 센 근거 줄(명세 몇 행을 무엇으로 셌나), 세지 못한 줄(꼴이 안 맞아 판단 못 한 줄과
까닭)을 찍는다. 판단이 안 서는 것은 채우지 않고 세지 못한 줄로 드러낸다. 셈 기준 원본은 flows/review.md "### R1".

열마다 센 방법(줄의 "머리"는 날짜 뒤 첫 ':'까지, 괄호 속 ':'는 무시):
- 기획안: "대본 확인: n판", 승인 줄의 "대본 n판"·"기획안 n판". 기획안 승인 뒤 녹음 문턱에서 대본이 더 고쳐지면
  머리에 '대본'·'녹음 문턱'이 든 줄의 "대본 n판"·"(n판"이 더 크므로, 그 가장 큰 n을 쓴다(이때 확인·승인 줄끼리
  판 수가 달라도 세지 못한 줄로 올리지 않는다). 없으면 "대본판 n판"·"n판 의견"의 가장 큰 n(어림).
  기획안 승인 줄보다 앞에 러프 줄이 있으면 러프판 차수도 붙인다.
- 러프: 승인 줄의 "러프 n차". 없으면 "러프판 n차"의 가장 큰 n(어림).
- 곡: n곡 = 1 + 곡을 바꾼 의견 수("곡은/곡을/브금 … 다시·바꾸·다른 곡·새 곡", 승인 줄은 요약이라 뺌).
  구간 m안 = "곡 구간 m안"·"곡 m판"의 가장 큰 m, 그 줄이 의견 줄이고 뒤에 구간 승인·확정이 있으면 +1.
  그 표기가 없으면 '승인'·'미리 듣기'가 든 줄의 "곡 구간 a~b초" 숫자쌍 중 서로 다른 것의 수(같은 구간 반복은 하나).
- 미리보기 의견: 머리가 "미리보기 … 의견"(반영 빼고)·"사용자(미리보기)"·"M4 사용자"인 줄의 항목 수
  ((1)(2)… 있으면 그 수, 없으면 1). "M4 사용자 결정"(Claude가 물은 것에 답)은 결정으로 따로 세고 먼저 잡은 문제에
  넣지 않는다. "미리보기 다 봄"·"/shorts complete" 줄은 의견이 아니다.
- 사용자가 먼저 잡은 문제: 러프·애니메틱·미리보기 의견 항목 중 '→' 앞 사용자 말에 문제 낱말(PROBLEM)이 있는 것.
  요청 낱말(REQUEST)이면 요청, "그대로"면 그대로 둠으로 세지 않고, 셋 다 아니면 세지 못한 줄.
- 길이: 명세 "예상 길이"의 "약 n초" → 게시 목록(published.md)에서 이 영상 주소(명세·publish-state.json의 영상 id) 줄의 길이.
- 작업 시간: pace.report의 합계(끝 표시 없는 일이 있으면 세지 못한 줄에 적는다).
"""
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
sys.path.insert(0, str(HERE))
import pace  # noqa: E402

PROBLEM = ["갑자기", "튀어나", "끊김", "끊겨", "겹쳐", "겹침", "지저분", "이유 없", "사라짐", "사라져", "덮", "떠 있",
           "안 보이게", "안 들어와", "안 나와", "안 나옴", "같은 문제", "고치자", "어색", "자연스럽게", "지 말고", "지 마",
           "쓰지마", "틀렸", "잘못", "깨져", "어긋", "끝나기 전", "없는데"]
REQUEST = ["그려서 표현", "키움", "키워", "한 번만", "없앰", "넣어", "넣자", "추가", "피해서", "손봤으면", "했으면", "바꿔 줘"]
KEEP = ["그대로"]

LINE = re.compile(r"^- (\d{4}-\d{2}-\d{2}) (.*)$")
SONG_CHANGE = re.compile(r"(곡은|곡을|브금)[^→]*?(다시|바꾸|바꿈|바꿔|다른\s?곡|새 곡)")
SECTION_LABEL = re.compile(r"곡 구간 (\d+)안|곡 (\d+)판")
SECTION_OK = re.compile(r"곡 구간 승인|구간[^→]*(승인|확정)")
SECTION_SPAN = re.compile(r"곡 구간\s*(\d+(?:\.\d+)?)\s*[~～]\s*(\d+(?:\.\d+)?)\s*초")
DRAFT_HEAD = ("대본", "녹음 문턱")
PREVIEW_DONE = re.compile(r"다 봄|다 봤|/shorts complete")


class CountError(Exception):
    pass


def video_dir(name):
    name = name.strip().rstrip("/\\")
    return name if name.endswith("-shorts") else name + "-shorts"


def short(name):
    d = video_dir(name)
    return d[: -len("-shorts")]


def head_of(body):
    """날짜 뒤 첫 ':'(괄호 밖)까지. ':'가 없으면 몸 전체."""
    depth = 0
    for i, ch in enumerate(body):
        if ch in "(（":
            depth += 1
        elif ch in ")）":
            depth = max(0, depth - 1)
        elif ch == ":" and depth == 0:
            return body[:i].strip(), body[i + 1:].strip()
    return body.strip(), ""


def items_of(text):
    """(1) (2) … 차례대로 붙은 항목으로 나눈다. 없으면 통째 하나."""
    marks, want = [], 1
    for m in re.finditer(r"\((\d+)\)", text):
        if int(m.group(1)) == want:
            marks.append(m)
            want += 1
    if not marks:
        return [text.strip()]
    out = []
    for i, m in enumerate(marks):
        end = marks[i + 1].start() if i + 1 < len(marks) else len(text)
        out.append(text[m.end():end].strip())
    return out


def classify(item):
    said = item.split("→")[0]
    for kind, words in (("문제", PROBLEM), ("요청", REQUEST), ("그대로", KEEP)):
        hit = next((w for w in words if w in said), None)
        if hit:
            return kind, hit
    return None, None


def read_lines(spec_text):
    """[(행 번호, 절, 날짜, 머리, 나머지, 몸 전체)] — 의견 목록과 Comments 절의 '- 날짜' 줄."""
    out, section = [], None
    for no, ln in enumerate(spec_text.splitlines(), 1):
        if ln.startswith("## "):
            section = ln[3:].strip()
            continue
        if section not in ("의견 목록", "Comments"):
            continue
        m = LINE.match(ln.strip())
        if m:
            h, rest = head_of(m.group(2))
            out.append((no, section, m.group(1), h, rest, m.group(2)))
    return out


def _cut(s, n=40):
    return s if len(s) <= n else s[:n] + "…"


def _mmss(sec):
    return f"{int(sec) // 60}:{int(sec) % 60:02d}"


def count(name, root=ROOT):
    root = Path(root)
    vdir = video_dir(name)
    spec = root / ".scratch" / vdir / "spec.md"
    if not spec.exists():
        raise CountError(f"명세가 없다: {spec}")
    text = spec.read_text(encoding="utf-8")
    if "## 의견 목록" not in text:
        raise CountError(f"명세에 '## 의견 목록' 절이 없다: {spec}")
    lines = read_lines(text)
    ev, unk = [], []      # 근거 줄, 세지 못한 줄
    cell = {}

    # 기획안 승인 줄(러프판이 기획안 안이었나 가르는 기준)
    plan_ok = next((no for no, _, _, h, _, body in lines if "승인" in h and "기획안" in body), None)

    # --- 기획안(대본 판)
    sure = []
    for no, _, _, h, rest, body in lines:
        for m in re.finditer(r"대본 확인:\s*(\d+)판", body):
            sure.append((int(m.group(1)), no, "대본 확인"))
        if "승인" in h:
            for m in re.finditer(r"대본 (\d+)판", body):
                sure.append((int(m.group(1)), no, "승인 줄 대본"))
            for m in re.finditer(r"기획안 (\d+)판", body):
                sure.append((int(m.group(1)), no, "승인 줄 기획안"))
    drafts = []   # 기획안 승인 뒤 녹음 문턱에서 더 고친 대본 판
    for no, _, _, h, rest, body in lines:
        if any(w in h for w in DRAFT_HEAD):
            for m in re.finditer(r"대본\s*(\d+)판|\((\d+)판", body):
                drafts.append((int(m.group(1) or m.group(2)), no))
    drafts = list(dict.fromkeys(drafts))
    if sure:
        vals = sorted({v for v, _, _ in sure})
        script_n = max(vals)
        ev.append("기획안: " + ", ".join(f"{k} {v}판(L{no})" for v, no, k in sure))
        later = max((v for v, _ in drafts), default=0)
        if later > script_n:
            script_n = later
            ev.append(f"기획안: 대본·녹음 문턱 줄에 더 큰 판 → 가장 큰 {later}판: "
                      + ", ".join(f"{v}판(L{no})" for v, no in drafts))
        elif len(vals) > 1:
            unk.append(f"기획안: 확인·승인 줄의 판 수가 다르다({', '.join(map(str, vals))}) → 가장 큰 {script_n}판으로 적음, 확인 필요")
        plan_cell = f"대본 {script_n}판"
    else:
        guess = []
        for no, _, _, h, rest, body in lines:
            for m in re.finditer(r"대본판?\s*(\d+)판", body):
                guess.append((int(m.group(1)), no))
            m = re.match(r"^(\d+)판\s*의견", h)
            if m:
                guess.append((int(m.group(1)), no))
        if guess:
            n = max(v for v, _ in guess)
            plan_cell = f"대본 {n}판(어림)"
            ev.append("기획안: 확인·승인 줄 없음 → '대본판 n판'·'n판 의견' 가장 큰 n: "
                      + ", ".join(f"{v}판(L{no})" for v, no in guess))
        else:
            plan_cell = "?"
            unk.append("기획안: '대본 확인: n판'·승인 줄·'n판 의견' 꼴이 하나도 없다")

    # --- 러프
    rough_sure = list(dict.fromkeys((int(m.group(1)), no) for no, _, _, h, _, body in lines if "승인" in h
                                    for m in re.finditer(r"러프 (\d+)차", body)))
    rough_seen = list(dict.fromkeys((int(m.group(1)), no) for no, _, _, h, _, body in lines
                                    for m in re.finditer(r"러프판?\s*(\d+)차", body)))
    if rough_sure:
        rn = max(v for v, _ in rough_sure)
        cell["러프"] = f"{rn}차"
        ev.append("러프: 승인 줄 " + ", ".join(f"러프 {v}차(L{no})" for v, no in rough_sure))
        top = max((v for v, _ in rough_seen), default=0)
        if top > rn:
            unk.append(f"러프: 승인 줄은 {rn}차인데 의견 줄에 {top}차까지 있다")
    elif rough_seen:
        rn = max(v for v, _ in rough_seen)
        cell["러프"] = f"{rn}차(어림)"
        ev.append("러프: 승인 줄 없음 → '러프판 n차' 가장 큰 n: " + ", ".join(f"{v}차(L{no})" for v, no in rough_seen))
    else:
        rn = None
        cell["러프"] = "?"
        unk.append("러프: '러프 n차'·'러프판 n차' 꼴이 없다(러프판을 건너뛰었는지 명세로 판단 못 함)")
    if rn is not None and plan_ok and any(no <= plan_ok for _, no in rough_seen + rough_sure):
        plan_cell += f", 러프판 {rn}차"
    elif rn is not None:
        ev.append("기획안: 러프 줄이 모두 기획안 승인 줄 뒤(또는 승인 줄 없음)라 기획안 칸에 러프판을 붙이지 않음")
    cell["기획안"] = plan_cell

    # --- 곡
    changes = []
    for no, _, _, h, rest, body in lines:
        if "승인" in h:
            continue
        for it in items_of(body):
            m = SONG_CHANGE.search(it)
            if m:
                changes.append((no, m.group(0)))
    songs = 1 + len(changes)
    ev.append(f"곡: {songs}곡 = 1 + 곡 바꿈 {len(changes)}"
              + ("".join(f", L{no} '{_cut(s, 30)}'" for no, s in changes)))
    labels = []
    for idx, (no, _, _, h, rest, body) in enumerate(lines):
        for m in SECTION_LABEL.finditer(body):
            labels.append((int(m.group(1) or m.group(2)), idx, no))
    if labels:
        top, idx, no = max(labels)
        sec = top
        how = f"가장 큰 표기 {top}(L{no})"
        if "의견" in lines[idx][3]:
            later = next((ln for ln in lines[idx + 1:] if SECTION_OK.search(ln[5])), None)
            if later:
                sec = top + 1
                how += f" 의견 줄 + 뒤 구간 승인(L{later[0]}) → +1"
        cell["곡"] = f"{songs}곡, 구간 {sec}안"
        ev.append(f"곡 구간: {how}")
    elif spans := list(dict.fromkeys(
            ((m.group(1), m.group(2)), no) for no, _, _, h, _, body in lines
            if "승인" in body or "미리 듣기" in body for m in SECTION_SPAN.finditer(body))):
        uniq = list(dict.fromkeys(pair for pair, _ in spans))
        cell["곡"] = f"{songs}곡, 구간 {len(uniq)}안"
        ev.append(f"곡 구간: 승인·미리 듣기 줄의 서로 다른 구간 {len(uniq)}개 — "
                  + ", ".join(f"{a}~{b}초(" + ", ".join(f"L{no}" for pr, no in spans if pr == (a, b)) + ")"
                              for a, b in uniq))
    else:
        cell["곡"] = f"{songs}곡(구간 안 ?)"
        sec_lines = [no for no, _, _, h, _, body in lines if "구간" in body and "곡" in body]
        unk.append("곡 구간: '곡 구간 n안'·'곡 n판' 표기가 없다(구간을 다룬 줄 "
                   + (", ".join(f"L{n}" for n in sec_lines) or "없음") + ") → 몇 안인지 판단 못 함")

    # --- 미리보기 의견·사용자가 먼저 잡은 문제
    pv, prob, skipped, decided, not_opinion = [], [], [], [], []
    for no, sec_name, _, h, rest, body in lines:
        if "반영" in h:
            continue
        stage = None
        if h.startswith("M4 사용자"):
            if "결정" in h:
                decided.append(no)
                continue
            if PREVIEW_DONE.search((rest or body).split("→")[0]) or "/shorts complete" in body:
                not_opinion.append(no)
                continue
            stage = "미리보기"
        elif h.startswith("사용자(미리보기") or re.match(r"^미리보기.*의견", h):
            stage = "미리보기"
        elif h.startswith("사용자(러프") or re.match(r"^러프판?\s*\d+차.*의견", h):
            stage = "러프"
        elif h.startswith("사용자(애니메틱") or re.match(r"^애니메틱.*의견", h):
            stage = "애니메틱"
        if not stage:
            continue
        its = items_of(rest or body)
        if stage == "미리보기":
            pv.append((no, len(its), sec_name))
        for i, it in enumerate(its, 1):
            kind, word = classify(it)
            tag = f"L{no}" + (f"({i})" if len(its) > 1 else "")
            if kind == "문제":
                prob.append(f"{tag} {stage} '{word}'")
            elif kind is None:
                unk.append(f"먼저 잡은 문제: {tag} {stage} \"{_cut(it.split('→')[0].strip().strip('"'), 36)}\" — 문제·요청·그대로 낱말이 없어 판단 못 함")
            else:
                skipped.append(f"{tag} {stage} {kind}('{word}')")
    n_pv = sum(n for _, n, _ in pv)
    cell["미리보기 의견"] = f"{n_pv}개" + (f"(결정 {len(decided)})" if decided else "")
    ev.append("미리보기 의견: " + (", ".join(f"L{no} {n}" + ("(Comments)" if s == "Comments" else "") for no, n, s in pv)
                                   or "해당 줄 없음"))
    if decided:
        ev.append("미리보기 결정(Claude 질문에 답, 의견 수에 안 넣음): " + ", ".join(f"L{no}" for no in decided))
    if not_opinion:
        ev.append("미리보기 의견에서 뺀 줄(다 봄·complete): " + ", ".join(f"L{no}" for no in not_opinion))
    if not pv:
        unk.append("미리보기 의견: 머리가 '미리보기 … 의견'·'사용자(미리보기)'·'M4 사용자'인 줄이 없다"
                   "(0인지 다른 꼴로 적었는지 판단 못 함)")
    cell["사용자가 먼저 잡은 문제"] = str(len(prob))
    ev.append("먼저 잡은 문제: " + ("; ".join(prob) or "없음"))
    if skipped:
        ev.append("먼저 잡은 문제에서 뺀 것: " + "; ".join(skipped))

    # --- 길이
    plan_len = None
    tl = text.splitlines()
    for i, ln in enumerate(tl):
        if "예상 길이" in ln:
            chunk = " ".join(tl[i:i + 3])
            m = re.search(r"약\s*(\d+):(\d{2})", chunk) or re.search(r"약\s*(\d+(?:\.\d+)?)초", chunk)
            if m:
                plan_len = (int(m.group(1)) * 60 + int(m.group(2))) if m.lastindex == 2 else round(float(m.group(1)))
                ev.append(f"예상 길이: L{i + 1} '{m.group(0)}' → {_mmss(plan_len)}")
            break
    if plan_len is None:
        unk.append("예상 길이: 명세에 '예상 길이 … 약 n초' 꼴이 없다")
    real, why = published_length(root, vdir, text)
    if real:
        ev.append(f"실제 길이: {why}")
    else:
        unk.append(f"실제 길이: {why}")
    cell["예상 → 실제 길이"] = f"{_mmss(plan_len) if plan_len is not None else '?'} → {real or '?'}"

    # --- 작업 시간
    ledger = root / ".scratch" / vdir / "pace.jsonl"
    if ledger.exists():
        try:
            rep = pace.report(root, video=vdir)
            total = rep[-1].split("합계")[-1].strip()
            cell["작업 시간"] = f"장부 {total}"
            ev.append(f"작업 시간: pace.report 합계 {total}")
            opened = [s for s in pace.spans(pace._read(ledger)) if not s[4]]
            if opened:
                unk.append("작업 시간: 끝 표시 없는 일 " + ", ".join(f"'{s[0]}'" for s in opened)
                           + " — 지금까지로 잼(합계가 부풀었을 수 있다)")
        except pace.PaceError as e:
            cell["작업 시간"] = "?"
            unk.append(f"작업 시간: {e}")
    else:
        cell["작업 시간"] = "?"
        unk.append(f"작업 시간: 장부가 없다({ledger})")

    cols = ["기획안", "러프", "곡", "미리보기 의견", "사용자가 먼저 잡은 문제", "예상 → 실제 길이", "작업 시간"]
    row = "| " + " | ".join([short(name)] + [cell[c] for c in cols]) + " |"
    return {"row": row, "cells": cell, "evidence": ev, "uncounted": unk}


def _plan_body(lines, no):
    return next((b for n, _, _, _, _, b in lines if n == no), "")


def published_length(root, vdir, spec_text):
    """(길이, 근거) 또는 (None, 까닭)."""
    ids = re.findall(r"youtube\.com/shorts/([\w-]{6,})", spec_text)
    state = root / vdir / "publish-state.json"
    if state.exists():
        try:
            vid = json.loads(state.read_text(encoding="utf-8")).get("video_id")
            if vid:
                ids.append(vid)
        except json.JSONDecodeError:
            pass
    ids = list(dict.fromkeys(ids))
    if not ids:
        return None, "명세·publish-state.json에 영상 id가 없다(아직 안 올렸나)"
    found = list(root.glob("published.md")) or [p for p in root.glob("*/published.md") if ".scratch" not in p.parts]
    if not found:
        return None, "게시 목록 published.md를 못 찾았다"
    pub = found[0]
    header = None
    for no, ln in enumerate(pub.read_text(encoding="utf-8").splitlines(), 1):
        if not ln.startswith("|"):
            continue
        cells = [c.strip() for c in ln.strip().strip("|").split("|")]
        if header is None and "길이" in cells:
            header = cells
            continue
        if header and any(i in ln for i in ids):
            return cells[header.index("길이")], f"{pub.name} L{no}(영상 id {next(i for i in ids if i in ln)})"
    return None, f"{pub.name}에 영상 id {', '.join(ids)} 줄이 없다"


def render(res):
    out = [res["row"], "", "센 근거:"]
    out += [f"- {e}" for e in res["evidence"]]
    out += ["", "세지 못한 줄:"]
    out += [f"- {u}" for u in res["uncounted"]] or ["- 없음"]
    return out


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) != 1:
        raise SystemExit("사용법: review_counts.py <영상 이름>  (예: restapi-1 또는 restapi-1-shorts)")
    try:
        res = count(argv[0], ROOT)
    except CountError as e:
        raise SystemExit(str(e))
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    print("\n".join(render(res)))


if __name__ == "__main__":
    main()
