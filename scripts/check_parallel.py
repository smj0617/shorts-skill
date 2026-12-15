"""렌더 전 전체 검사: 장면 경계로 자른 구간마다 hyperframes check를 동시에 돌리고 결과를 합친다.

쓰는 법은 이것 하나다(complete C1, 렌더 직전 한 번, video1 루트에서):

    python .claude/skills/shorts/scripts/check_parallel.py <영상 폴더> --full

  --full: 구간(--range)마다 기본 표본 + 대비 + craft, 캐시 없이. 동시 수 6(--parts는 6 이상만).
          먼저 썸네일을 본다: thumbnail/thumb.png가 없으면 검사를 띄우지 않고 종료 코드 1(2026-12-15: 썸네일이 없어
          첫 업로드 실패). 있으면 thumbnail/test_thumbnail_rules.py(있을 때)를 PY로 돌려 실패를 전하고 종료 코드 1.
  규칙 원본은 docs/agents/shorts-defaults.md "검사와 점검". 제작(5)·미리보기(6) 중에는 검사하지 않는다
  (확인은 snapshot과 make_words.py의 !!).

훅 .claude/hooks/check_guard.py가 막는 것: `--full` 없는 실행(가벼운 검사, --range 구간 검사), `--full --parts` 6 미만,
`npm run check`·`npx hyperframes check`. 아래 옵션 중 막히지 않는 것만 쓴다.
  --cli   검사 CLI(기본 CHECK_CLI). "pinned"면 package.json 고정 판(그 판이 모르는 옵션은 빼고 알린다).
  -- 뒤:  check에 그대로 넘길 인자.
  (--full 없는 기본 모드, --range는 코드에 남아 있지만 훅이 막는다.)

구간마다 로그는 <영상>/.harness/check/<이름>.log. 끝나면 구간별 종료 코드와 error·warning 줄만 모아 찍고,
하나라도 실패하면 종료 코드 1.
"""
import argparse
import json
import re
import subprocess
import os
import sys
from pathlib import Path

import active

ROOT = Path(__file__).resolve().parents[4]
THUMB_WAIT = 300   # 썸네일 기준 테스트를 기다리는 최대 시간(초)
CHECK_CLI = "hyperframes@0.9.85"   # 0.9.30은 2026-11-23 Chrome을 못 띄움(장면 에이전트 셋이 모두 0.9.85로 돌림)
PARTS = 3          # --range로 바뀐 구간만 볼 때
WHOLE_PARTS = 6    # --range 없는 전체(가벼운 전체·--full): 12코어라 6갈래(2026-11-23 사용자: "전체검사 할 때도 구간별로 나눠서 병렬로 … 왜 안 지켜")
LIGHT = ["--no-craft", "--no-contrast", "--cache", "--budget=120s"]
FULL = ["--contrast", "--craft", "--no-cache"]


def cut(timing, parts):
    total = timing.get("total") or timing["scenes"][-1]["start"] + timing["scenes"][-1]["duration"]
    starts = sorted({round(s["start"], 2) for s in timing["scenes"]} | {0.0})
    want = [total * i / parts for i in range(1, parts)]
    bounds = [0.0] + sorted({min(starts, key=lambda s: abs(s - w)) for w in want} - {0.0}) + [round(total, 2)]
    return list(zip(bounds, bounds[1:]))


def event_times(vid, timing):
    """사건 시각: keys.py가 남긴 표의 줄 시각, 없으면 문장마다 시작·가운데."""
    p = vid / ".harness" / "check-times.json"
    if p.exists():
        return sorted(set(json.loads(p.read_text(encoding="utf-8"))["times"]))
    out = []
    for sc in timing["scenes"]:
        for s in sc.get("sentences", []):
            out += [s["start"] + 0.05, (s["start"] + s["end"]) / 2]
    return sorted({round(t, 2) for t in out})


def split(times, parts):
    """시각들을 parts 묶음으로(이어진 시각끼리, 개수가 비슷하게)."""
    n = max(1, min(parts, len(times)))
    size = -(-len(times) // n)
    return [times[i:i + size] for i in range(0, len(times), size)]


def supported(cli, vid):
    """그 CLI의 check가 아는 옵션 이름들."""
    cmd = ["npm.cmd" if sys.platform == "win32" else "npm", "run", "check", "--", "--help"] if cli == "pinned" else \
        ["npx.cmd" if sys.platform == "win32" else "npx", "--yes", cli, "check", "--help"]
    text = subprocess.run(cmd, cwd=vid, capture_output=True, text=True, encoding="utf-8", errors="replace").stdout
    return set(re.findall(r"(--[a-z][a-z-]*)", text))


def keep_known(args, known):
    """(그 CLI가 아는 옵션만, 뺀 옵션). 옵션은 "--이름" 또는 "--이름=값" 한 덩어리."""
    out = [x for x in args if x.split("=")[0] in known]
    return out, [x for x in args if x not in out]


def thumbnail_python(root=ROOT):
    """썸네일 테스트를 돌릴 파이썬(numpy·PIL이 있는 PY): SHORTS_PY, README의 PY, 없으면 지금 파이썬."""
    for py in (os.environ.get("SHORTS_PY"), active.python_path(root)):
        if py and Path(py).exists():
            return py
    return sys.executable


def check_thumbnail(vid, py=None):
    """렌더 전 썸네일 검사. (문제 없나, 찍을 줄들)."""
    folder = Path(vid) / "thumbnail"
    if not (folder / "thumb.png").is_file():
        return False, ["!! thumbnail/thumb.png 없음 — python thumbnail/promote_rough.py <고른 러프 번호>"]
    if not (folder / "test_thumbnail_rules.py").is_file():
        return True, []
    try:
        done = subprocess.run([py or thumbnail_python(), "-m", "unittest", "test_thumbnail_rules"], cwd=folder,
                              capture_output=True, encoding="utf-8", errors="replace", timeout=THUMB_WAIT)
    except (OSError, subprocess.SubprocessError) as error:
        return False, [f"!! 썸네일 기준 테스트를 돌리지 못함(thumbnail/test_thumbnail_rules.py): {error}"]
    if done.returncode == 0:
        return True, ["썸네일 기준 테스트 통과(thumbnail/test_thumbnail_rules.py)"]
    tail = [ln for ln in (done.stderr + done.stdout).splitlines() if ln.strip()][-30:]
    return False, ["!! 썸네일 기준 테스트 실패(thumbnail/test_thumbnail_rules.py):"] + ["   " + ln for ln in tail]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("video")
    ap.add_argument("--parts", type=int, default=None)
    ap.add_argument("--full", action="store_true", help="렌더 직전 전체 검사(구간마다 대비·craft)")
    ap.add_argument("--light", action="store_true", help="(예전 이름) 기본과 같다")
    ap.add_argument("--range", action="append", default=[])
    ap.add_argument("--cli", default=CHECK_CLI)
    ap.add_argument("extra", nargs="*")
    a = ap.parse_args()
    vid = Path(a.video).resolve()
    sys.stdout.reconfigure(encoding="utf-8")
    thumb_ok = True
    if a.full:
        thumb_ok, lines = check_thumbnail(vid)
        if lines:
            print("\n".join(lines), flush=True)
        if not (vid / "thumbnail" / "thumb.png").is_file():
            sys.exit(1)
    timing = json.loads((vid / "narration" / "timing.json").read_text(encoding="utf-8"))
    ranges = [tuple(float(x) for x in r.split(",")) for r in a.range]
    if a.parts is None:
        a.parts = PARTS if ranges else WHOLE_PARTS
    if a.full:
        jobs = [(f"{lo:g}-{hi:g}", ["--range", f"{lo},{hi}"]) for lo, hi in (ranges or cut(timing, a.parts))]
        base = FULL
    else:
        times = event_times(vid, timing)
        if ranges:
            times = [t for t in times if any(lo <= t <= hi for lo, hi in ranges)]
        if not times:
            raise SystemExit("볼 사건 시각이 없다(--range를 넓히거나 --full)")
        jobs = [(f"at{g[0]:g}-{g[-1]:g}", ["--at", ",".join(f"{t:g}" for t in g)]) for g in split(times, a.parts)]
        base = LIGHT
    known = supported(a.cli, vid)
    base, dropped = keep_known(base, known) if known else (base, [])
    if dropped:
        print(f"{a.cli}가 모르는 옵션은 뺐다: {' '.join(dropped)}")
    logdir = vid / ".harness" / "check"
    logdir.mkdir(parents=True, exist_ok=True)
    if a.cli == "pinned":
        head = ["npm.cmd" if sys.platform == "win32" else "npm", "run", "check", "--"]
    else:
        head = ["npx.cmd" if sys.platform == "win32" else "npx", "--yes", a.cli, "check"]
    procs = []
    for name, sel in jobs:
        args = head + sel + base + a.extra
        log = logdir / f"{name}.log"
        procs.append((name, log, subprocess.Popen(args, cwd=vid, stdout=log.open("w", encoding="utf-8"),
                                                  stderr=subprocess.STDOUT)))
        print(f"시작 {name} -> {log.relative_to(vid)}", flush=True)
    bad = not thumb_ok
    for name, log, p in procs:
        code = p.wait()
        text = log.read_text(encoding="utf-8", errors="replace")
        hits = [ln.strip() for ln in text.splitlines() if re.search(r"\b(error|errors|warning|warn|fail)", ln, re.I)]
        print(f"\n== {name}  종료 {code}")
        for ln in hits[:30]:
            print("  ", ln)
        bad |= code != 0
    if not thumb_ok:
        print("\n!! 썸네일 기준 테스트 실패(맨 위 출력을 본다)")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
