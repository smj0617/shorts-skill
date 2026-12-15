"""렌더된 영상의 나레이션을 받아써 대본과 줄마다 비교한다(complete C1-6).

video1 루트에서 시스템 python으로(faster-whisper는 venv에 없다):

    python .claude/skills/shorts/scripts/check_transcript.py <영상 폴더>

  영상: <영상>/renders/final.mp4, 대본: <영상>/narration/script.json(줄마다 say·cap).
  받아쓰기(구간 시각과 함께)는 <영상>/.harness/complete/transcript.txt에 남긴다.

맞추기: 대본 전체와 받아쓰기 전체를 한 번에 순서대로 맞추고(difflib, autojunk=False) 줄마다 맞은 글자 비율을 낸다.
say를 이어 붙인 것과 cap을 이어 붙인 것을 따로 맞춰 줄마다 높은 쪽을 쓴다(whisper는 "REST API"처럼 적기도 한다).
줄 하나를 받아쓰기 전체와 따로 맞추지 않는다: 빠진 줄도 흩어진 글자로 점수가 높게 나온다.
정규화는 소문자, 한글·영문·숫자만.

종료 코드: 0 모든 줄 통과 / 1 0.8 미만 줄(`!!`) 있음 / 2 도구 오류(줄 0개, say 없는 줄, 받아쓰기 빔, 파일·모듈 없음).
"""
import argparse
import difflib
import json
import re
import subprocess
import sys
from pathlib import Path

PASS = 0.8
MODEL = "small"


class ToolError(Exception):
    """검사를 할 수 없는 경우(종료 코드 2). 메시지는 한 줄 까닭."""


def normalize(text):
    return re.sub(r"[^0-9a-z가-힣]", "", text.lower())


def mmss(t):
    t = int(t)
    return f"{t // 60}:{t % 60:02d}"


def load_lines(script):
    """script.json → [(장면 id, say, cap)]. 줄이 없거나 say 없는 줄이 있으면 ToolError."""
    lines = []
    for sc in script.get("scenes", []):
        for i, ln in enumerate(sc.get("lines", [])):
            say = (ln.get("say") or "").strip()
            if not normalize(say):
                raise ToolError(f"say 없는 줄: 장면 {sc.get('id')} {i + 1}번째 줄")
            lines.append((sc.get("id"), say, ln.get("cap") or say))
    if not lines:
        raise ToolError("대본에 줄이 0개(scenes[].lines[] 없음)")
    return lines


def _flatten(segments):
    """받아쓰기 구간 → (정규화한 전체 글자, 글자마다 구간 번호)."""
    text, owner = [], []
    for k, (_, _, said) in enumerate(segments):
        n = normalize(said)
        text.append(n)
        owner += [k] * len(n)
    return "".join(text), owner


def _score(texts, heard):
    """줄 글자들을 이어 붙여 heard와 한 번에 맞춘다 → 줄마다 (맞은 비율, 받아쓰기 위치)."""
    norm = [normalize(t) for t in texts]
    whole = "".join(norm)
    hit = [None] * len(whole)       # 대본 글자 → 맞은 받아쓰기 글자 위치
    sm = difflib.SequenceMatcher(None, whole, heard, autojunk=False)
    for a, b, size in sm.get_matching_blocks():
        for j in range(size):
            hit[a + j] = b + j
    out, start, last = [], 0, -1
    for n in norm:
        span = hit[start:start + len(n)]
        got = [b for b in span if b is not None]
        # 맞은 글자가 없으면(빠진 줄) 앞 줄이 끝난 바로 다음 자리
        pos = got[0] if got else last + 1
        out.append((len(got) / len(n), pos))
        if got:
            last = got[-1]
        start += len(n)
    return out


def compare(lines, segments):
    """줄마다 {scene, say, score, start, heard}. 받아쓰기가 비면 ToolError."""
    heard, owner = _flatten(segments)
    if not heard:
        raise ToolError("받아쓰기가 비었다(들린 말 없음)")
    by_say = _score([say for _, say, _ in lines], heard)
    by_cap = _score([cap for _, _, cap in lines], heard)
    results = []
    for (scene, say, _), s, c in zip(lines, by_say, by_cap):
        score, pos = max(s, c, key=lambda x: x[0])
        seg = segments[owner[min(pos, len(owner) - 1)]]
        results.append({"scene": scene, "say": say, "score": score, "start": seg[0], "heard": seg[2].strip()})
    return results


def report(results):
    """출력할 줄들과 종료 코드(0 통과 / 1 `!!` 있음)."""
    out, bad = [], 0
    for r in results:
        if r["score"] < PASS:
            bad += 1
            out.append(f"!! {r['score']:.2f} {mmss(r['start'])} [{r['scene']}] {r['say']}")
            out.append(f"   들린 말: {r['heard']}")
        else:
            out.append(f"ok {r['score']:.2f} {mmss(r['start'])} [{r['scene']}] {r['say']}")
    out.append(f"{len(results)}줄 중 {len(results) - bad}줄 통과" + (f", {bad}줄 !!(기준 {PASS})" if bad else ""))
    return out, (1 if bad else 0)


def transcribe(mp4):
    """faster-whisper로 받아쓴다 → [(시작, 끝, 글)]. 파일 경로를 넘기면 설치된 av와 안 맞아
    (open()의 metadata_errors) ffmpeg로 16kHz 모노 s16le를 뽑아 float32 배열로 넘긴다."""
    try:
        import numpy as np
        from faster_whisper import WhisperModel
    except ImportError as e:
        raise ToolError(f"모듈 없음({e.name}): 시스템 python으로 실행(venv에는 faster-whisper 없음)")
    try:
        pcm = subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-i", str(mp4),
                              "-f", "s16le", "-ac", "1", "-ar", "16000", "-"],
                             capture_output=True, check=True).stdout
    except FileNotFoundError:
        raise ToolError("ffmpeg 없음(PATH)")
    except subprocess.CalledProcessError as e:
        raise ToolError(f"ffmpeg 실패: {e.stderr.decode(errors='replace').strip().splitlines()[-1:]}")
    audio = np.frombuffer(pcm, dtype=np.int16).astype(np.float32) / 32768.0
    model = WhisperModel(MODEL, device="cpu", compute_type="int8")
    segs, _ = model.transcribe(audio, language="ko", vad_filter=True)
    return [(s.start, s.end, s.text) for s in segs]


def write_transcript(vid, segments):
    out = vid / ".harness" / "complete" / "transcript.txt"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("".join(f"[{mmss(a)}-{mmss(b)}] {t.strip()}\n" for a, b, t in segments), encoding="utf-8")
    return out


def run(vid, transcribe=transcribe):
    """출력 줄들과 종료 코드. 도구 오류는 ToolError."""
    script_p = vid / "narration" / "script.json"
    mp4 = vid / "renders" / "final.mp4"
    if not script_p.exists():
        raise ToolError(f"파일 없음: {script_p}")
    try:
        script = json.loads(script_p.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        raise ToolError(f"script.json을 못 읽음: {e}")
    lines = load_lines(script)
    if not mp4.exists():
        raise ToolError(f"파일 없음: {mp4}")
    segments = transcribe(mp4)
    out = [f"받아쓰기: {write_transcript(vid, segments)}"]
    lines_out, code = report(compare(lines, segments))
    return out + lines_out, code


def main(argv=None, transcribe=transcribe):
    for s in (sys.stdout, sys.stderr):
        if hasattr(s, "reconfigure"):
            s.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description="렌더된 나레이션을 받아써 대본과 줄마다 비교")
    ap.add_argument("video")
    a = ap.parse_args(argv)
    try:
        out, code = run(Path(a.video).resolve(), transcribe)
    except ToolError as e:
        print(f"오류: {e}")
        return 2
    print("\n".join(out))
    return code


if __name__ == "__main__":
    sys.exit(main())
