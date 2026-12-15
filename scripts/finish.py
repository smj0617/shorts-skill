"""게시 완료(C4)의 기계적인 정리 1~4를 한 번에 한다. 여러 번 돌려도 결과가 같고, 이미 된 것은 "건너뜀"으로 찍는다.

프로젝트 루트에서:

    PY .claude/skills/shorts/scripts/finish.py <영상 폴더>      # 예: cookie-1-shorts
    PY -m pytest .claude/skills/shorts/scripts/test_finish.py

1. mp4: <영상>/renders/final.mp4 를 루트 <영상 이름>.mp4 로 복사하고 바이트까지 비교한다(같으면 복사 생략).
2. 명세: .scratch/<영상 이름>/spec.md 의 `## Comments` 바로 아래에 게시 줄을 넣는다(같은 video_id 줄이 있으면 건너뜀).
   video_id·공개/예약은 <영상>/publish-state.json(publish/publish.py 첫 주석: video_id, released="public" 또는
   예약 시각 RFC3339)에서 읽는다. 날짜는 오늘(한국 날짜).
3. 곡 사용 기록: video.json music.src 의 곡에 music.cuts 구간마다 songs.add_use(같은 영상·구간이 있으면 건너뜀).
4. 낙서 모음: <영상>/doodles/*.json 중 영상·썸네일에 쓰인 것만 doodles/storyboard.py add <파일> --seed <씨앗>.
   씨앗은 그 파일의 seed > <영상>/storyboard/storyboard.json 의 seed. 모음에 같은 내용(같은 씨앗)이 있으면 건너뜀.
   "쓰인 것": 파일 이름(확장자 뺀 것)이 <영상>/compositions/, <영상>/storyboard/, <영상>/thumbnail/(drafts 제외),
   <영상>/index.html 의 .html/.json/.py 안에 (앞뒤가 영문·숫자·_ 가 아닌) 문자열로 나온다.
   그다음 후보를 지운다. 지우는 것은 정확히 .scratch/<영상 이름>/candidates.md 와
   <영상>/thumbnail/drafts/ 바로 아래에서 ROUGH 정규식(rough-<n>.json|png)에 맞는 파일뿐이다.
   rough-*.py, rough-*-faces.png, thumb_roughs.png 등 그 밖의 파일은 절대 건드리지 않는다(손 글롭으로 지워 잃은 적 있음).

종료 코드: 성공 0, 오류 1(stderr 에 "오류: 이유"; 무엇이든 바꾸기 전에 입력을 먼저 검사한다).
"""
import filecmp
import json
import re
import shutil
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]          # 프로젝트 루트(.claude/skills/shorts/scripts/ 의 네 단계 위)
KST = timezone(timedelta(hours=9))
ROUGH = re.compile(r"^rough-\d+\.(json|png)$")
USE_EXTS = {".html", ".json", ".py"}


class FinishError(Exception):
    pass


def today_kst():
    return datetime.now(KST).strftime("%Y-%m-%d")


def _read_json(path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise FinishError(f"{path} 가 없다")


def release_label(state):
    """publish-state 의 released 로 '공개' 또는 '예약 YYYY-MM-DD 18:00'."""
    released = state.get("released")
    if released == "public":
        return "공개"
    m = re.match(r"^(\d{4}-\d{2}-\d{2})T(\d{2}:\d{2})", str(released or ""))
    if m:
        return f"예약 {m.group(1)} {m.group(2)}"
    raise FinishError(f"publish-state.json 에 공개·예약 결과(released)가 없다: {released!r}")


def comment_line(date, label, video_id):
    return (f"- {date} 게시({label}): https://www.youtube.com/shorts/{video_id}"
            f" / Studio: https://studio.youtube.com/video/{video_id}/edit")


# --- 1. mp4 --------------------------------------------------------------------

def step_mp4(video, root):
    src = video / "renders" / "final.mp4"
    dst = root / f"{video.name}.mp4"
    if dst.exists() and filecmp.cmp(src, dst, shallow=False):
        return f"1 mp4: 건너뜀(같음) {dst.name}"
    shutil.copyfile(src, dst)
    if not filecmp.cmp(src, dst, shallow=False):
        raise FinishError(f"복사한 {dst.name} 가 원본과 다르다")
    return f"1 mp4: 복사함 {dst.name} (바이트 같음)"


# --- 2. 명세 --------------------------------------------------------------------

def step_spec(spec, video_id, label, date):
    text = spec.read_text(encoding="utf-8")
    if f"/shorts/{video_id}" in text:
        return f"2 명세: 건너뜀(이미 있음) {video_id}"
    lines = text.split("\n")
    idx = next(i for i, line in enumerate(lines) if line.rstrip("\r") == "## Comments")
    eol = "\r" if lines[idx].endswith("\r") else ""
    lines.insert(idx + 1, comment_line(date, label, video_id) + eol)
    spec.write_text("\n".join(lines), encoding="utf-8", newline="")
    return f"2 명세: 덧붙임 {date} 게시({label}) {video_id}"


# --- 3. 곡 사용 기록 -------------------------------------------------------------

def step_songs(video, songs_mod):
    music = _read_json(video / "video.json")["music"]
    file = Path(music["src"]).name
    song = next((s for s in songs_mod.load() if s["file"] == file), None)
    if song is None:
        raise FinishError(f"곡 목록에 없는 곡 파일: {file}")
    out = []
    for c in music["cuts"]:
        start, end = c[0], c[1]          # 세 번째 값은 늘이기 비율(music.py)
        if {"video": video.name, "start": float(start), "end": float(end)} in song["uses"]:
            out.append(f"3 곡: 건너뜀(이미 있음) {start}~{end}")
        else:
            songs_mod.add_use(song["title"], video.name, start, end)
            out.append(f"3 곡: 덧붙임 {song['title']} {start}~{end}")
    return out


# --- 4. 낙서 모음과 후보 지우기 ----------------------------------------------------

def _use_texts(video):
    files = []
    for sub in ("compositions", "storyboard", "thumbnail"):
        base = video / sub
        if base.is_dir():
            for p in base.rglob("*"):
                rel = p.relative_to(video).parts
                if sub == "thumbnail" and len(rel) > 1 and rel[1] == "drafts":
                    continue
                if p.is_file() and p.suffix in USE_EXTS:
                    files.append(p)
    if (video / "index.html").is_file():
        files.append(video / "index.html")
    return [p.read_text(encoding="utf-8", errors="replace") for p in files]


def is_used(name, texts):
    pattern = re.compile(r"(?<![A-Za-z0-9_])" + re.escape(name) + r"(?![A-Za-z0-9_])")
    return any(pattern.search(t) for t in texts)


def _safe(s):  # doodles/doodle.py _safe 와 같은 규칙(모음 파일 이름)
    return "".join(c if c.isalnum() or c in "-_" else "_" for c in str(s))


def real_add(root, path, seed):
    subprocess.run([sys.executable, str(root / "doodles" / "storyboard.py"), "add", str(path), "--seed", str(seed)],
                   cwd=root, check=True, stdout=subprocess.DEVNULL)


def step_doodles(video, root, library, add):
    folder = video / "doodles"
    paths = sorted(folder.glob("*.json")) if folder.is_dir() else []
    if not paths:
        return ["4 낙서: 건너뜀(낙서 없음)"]
    board = video / "storyboard" / "storyboard.json"
    board_seed = _read_json(board).get("seed") if board.exists() else None
    texts = _use_texts(video)
    out = []
    for p in paths:
        if not is_used(p.stem, texts):
            out.append(f"4 낙서: 뺌(안 쓰임): {p.stem}")
            continue
        desc = _read_json(p)
        seed = desc.get("seed", board_seed)
        if seed is None:
            raise FinishError(f"{p.name} 의 씨앗이 없다(파일 seed, storyboard.json seed 모두 없음)")
        kept = library / (_safe(desc["id"]) + ".json")
        if kept.exists() and _read_json(kept) == dict(desc, seed=seed):
            out.append(f"4 낙서: 건너뜀(모음에 같음) {p.stem}")
            continue
        add(root, p, seed)
        out.append(f"4 낙서: 모음에 넣음 {p.stem} (씨앗 {seed})")
    return out


def step_cleanup(video, root):
    targets = []
    cand = root / ".scratch" / video.name / "candidates.md"
    if cand.is_file():
        targets.append(cand)
    drafts = video / "thumbnail" / "drafts"
    if drafts.is_dir():
        targets += sorted(p for p in drafts.iterdir() if p.is_file() and ROUGH.match(p.name))
    if not targets:
        return ["4 후보 지우기: 건너뜀(지울 것 없음)"]
    out = []
    for p in targets:
        p.unlink()
        out.append(f"4 후보 지우기: 지움 {p.relative_to(root).as_posix()}")
    return out


# --- 전체 --------------------------------------------------------------------------

def finish(video, root=ROOT, *, songs_mod=None, add=real_add, library=None, today=None):
    """출력할 줄 목록을 차례로 돌려준다(제너레이터). 입력을 모두 검사한 뒤에 바꾸기 시작한다."""
    root = Path(root)
    video = Path(video)
    if not video.is_absolute():
        video = root / video
    if not video.is_dir():
        raise FinishError(f"영상 폴더가 없다: {video}")
    state = _read_json(video / "publish-state.json")
    video_id = state.get("video_id")
    if not video_id:
        raise FinishError("publish-state.json 에 video_id 가 없다(아직 올리지 않았다)")
    label = release_label(state)
    if not (video / "renders" / "final.mp4").is_file():
        raise FinishError(f"{video.name}/renders/final.mp4 가 없다")
    spec = root / ".scratch" / video.name / "spec.md"
    if not spec.is_file():
        raise FinishError(f"{spec} 가 없다")
    if not any(line.rstrip("\r") == "## Comments" for line in spec.read_text(encoding="utf-8").split("\n")):
        raise FinishError(f"{spec} 에 '## Comments' 절이 없다")
    if songs_mod is None:
        sys.path.insert(0, str(root / "music"))
        import songs as songs_mod
    library = Path(library) if library else root / "doodles" / "library"

    yield step_mp4(video, root)
    yield step_spec(spec, video_id, label, today or today_kst())
    yield from step_songs(video, songs_mod)
    yield from step_doodles(video, root, library, add)
    yield from step_cleanup(video, root)


def main(argv):
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    if len(argv) != 1:
        print(__doc__, file=sys.stderr)
        return 2
    try:
        for line in finish(Path(argv[0]).resolve(), ROOT):
            print(line, flush=True)
    except Exception as err:
        if not (isinstance(err, (FinishError, subprocess.CalledProcessError)) or type(err).__name__ == "SongError"):
            raise
        print(f"오류: {err}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
