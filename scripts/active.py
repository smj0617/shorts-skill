"""진행 중 쇼츠 상태 기록(.scratch/shorts-active.json)과 쇼츠 명세(.scratch/<영상 이름>/spec.md)의 Stage: 줄.

두 곳의 단계를 항상 함께 바꾼다. 새 세션은 이 둘만 읽고 이어 간다. 프로젝트 루트(video1)에서:

    python .claude/skills/shorts/scripts/active.py show             # 진행 중 쇼츠·동시 진행 목록·보류 목록, 없으면 "없음"
                                                                     # 맨 끝에 PY=<파이썬 경로>(shorts-template/README.md "만드는 순서")
    python .claude/skills/shorts/scripts/active.py start <영상 이름>   # 1. 기획으로 시작(보류한 쇼츠면 그 단계로 이어 감)
    python .claude/skills/shorts/scripts/active.py stage <번호|이름>   # 단계 바꾸기
    python .claude/skills/shorts/scripts/active.py hold             # 진행 중 쇼츠를 보류 목록으로

연작을 편마다 다른 세션에서 동시에 만들 때(동시 진행 목록, 세션마다 자기 편만 --video로 바꾼다):

    python .claude/skills/shorts/scripts/active.py start <영상 이름> --parallel     # 진행 중 쇼츠가 있어도 동시 진행 목록에 더한다
    python .claude/skills/shorts/scripts/active.py stage <번호|이름> --video <영상>  # 그 영상의 단계만(진행 중 쇼츠든 목록이든)
    python .claude/skills/shorts/scripts/active.py show --video <영상>             # 그 영상의 단계만, 없으면 "없음"
    python .claude/skills/shorts/scripts/active.py hold --video <영상>             # 그 영상만 보류 목록으로

진행 중 쇼츠가 있는데(게시 완료 제외) 다른 쇼츠를 --parallel 없이 start하면 ActiveError로 멈춘다. 먼저 hold한다.
start --parallel은 명세가 이미 있으면 그 Stage 단계로, 없으면 1. 기획으로 더한다(보류 목록에 있던 편은 거기서 뺀다).
동시 진행 목록에서 10. 게시 완료가 된 편은 목록에 "게시 완료"로 남아 있다가 다음 start --parallel 때 빠진다
(빠진 뒤에도 명세 Stage 줄은 남으므로 pace.py --video report는 그대로 된다).
stage로 10. 게시 완료로 바꾸기 전에 시리즈 요약 한도 검사(summary_check.py)를 돌려, 어기면 단계를 그대로 두고 까닭을 찍고 1로 끝난다.
stage로 10. 게시 완료가 되면 규칙 집계(.claude/hooks/rule_audit.py)를 돌려 .scratch/rule-stats.md를 갱신하고,
알림 수 한 줄만 찍는다("규칙 알림 <n>개 → .scratch/rule-stats.md", 0개면 "규칙 알림 없음"). 같은 알림은 SessionStart 훅
(rule_audit.py --hook, 이 파일과 무관)에도 나오고, 표·알림 전체는 회고 흐름이 rule-stats.md에서 읽는다.
집계가 없거나 실패·시간 초과여도 단계 바꾸기는 그대로다(절차 원본: SKILL.md "규칙이 안 지켜질 때").
여러 세션이 거의 동시에 고쳐도 다른 편 기록이 날아가지 않게, 고치기는 잠금 파일(.scratch/shorts-active.lock) 안에서
읽고-고치고-쓰기를 한 번에 하고, 쓰기는 임시 파일을 만든 뒤 원자적으로 바꿔 끼운다.
stage 명령은 단계를 바꾼 뒤 두 가지를 더 한다(둘 다 단계 바꾸기를 막지 않고 종료 코드도 그대로다).
- 속도 장부(.scratch/<영상>/pace.jsonl)에 {"t": <epoch>, "ev": "stage", "stage": <번호>} 한 줄을 덧붙인다
  (pace.py report가 단계별 경과로 읽는다. 손으로 부르는 pace.py start/end가 끊겨도 단계 시간은 남는다).
- 10. 게시 완료가 아니면, 영상 폴더의 공통 스크립트(COMMON_DIRS의 .py 가운데 템플릿에도 있는 것, 테스트와
  PER_VIDEO 제외)를 shorts-template과 견주어(줄바꿈 CRLF/LF 차이는 무시) 다른 파일마다
  "!! 템플릿과 다름: <파일> (<n>줄) — 템플릿 수정이 빠졌는지 본다"를 찍는다(2026-12-15 회고: 템플릿의 keys.py·build.py
  수정이 진행 중이던 spring-security-1-shorts 복사본에 빠져 있었다).
"""
import difflib
import json
import os
import re
import subprocess
import sys
import time
from contextlib import contextmanager
from pathlib import Path

import summary_check

ROOT = Path(__file__).resolve().parents[4]
STAGES = (
    "기획",
    "기획안 승인 대기",
    "곡 받기와 녹음",
    "애니메틱 연출 확인",
    "제작",
    "미리보기",
    "완성",
    "업로드",
    "썸네일",
    "게시 완료",
)
STAGE_LINE = re.compile(r"^Stage: (\d+)\. .*$")
LOCK_WAIT = 10      # 잠금을 기다리는 최대 시간(초)
LOCK_STALE = 30     # 이보다 오래된 잠금 파일은 죽은 세션이 남긴 것으로 보고 지운다(초)
RULE_AUDIT = Path(".claude") / "hooks" / "rule_audit.py"
RULE_AUDIT_WAIT = 120  # 규칙 집계를 기다리는 최대 시간(초)
RULE_STATS = ".scratch/rule-stats.md"
README = Path("shorts-template") / "README.md"  # PY 경로의 원본(프로젝트 루트 기준)
PY_LINE = re.compile(r"`PY`는 `([^`]+)`")
TEMPLATE = "shorts-template"
COMMON_DIRS = ("compositions", "narration", "thumbnail")  # 이 안의 .py는 영상마다 값을 바꾸지 않는 공통 스크립트다
PER_VIDEO = {"compositions/make_scene_a.py"}              # 예외: 영상마다 다시 쓰는 파일(hero.py·props.py는 템플릿에 없다)


class ActiveError(Exception):
    pass


def _state_path(root):
    return Path(root) / ".scratch" / "shorts-active.json"


def _spec_path(root, name):
    return Path(root) / ".scratch" / name / "spec.md"


def _load(root):
    path = _state_path(root)
    state = {"active": None, "held": [], "parallel": []}
    for _ in range(50):
        try:
            if path.exists():
                state.update(json.loads(path.read_text(encoding="utf-8")))
            break
        except (PermissionError, json.JSONDecodeError):  # 다른 세션이 바꿔 끼우는 순간
            time.sleep(0.02)
    state.setdefault("parallel", [])
    return state


def _save(root, state):
    path = _state_path(root)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.{os.getpid()}.{time.monotonic_ns()}.tmp")
    tmp.write_text(json.dumps(state, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    for _ in range(100):
        try:
            os.replace(tmp, path)
            return
        except PermissionError:  # Windows: 다른 세션이 읽는 중
            time.sleep(0.02)
    tmp.unlink(missing_ok=True)
    raise ActiveError(f"{path}를 바꿔 끼우지 못했다.")


@contextmanager
def _locked(root):
    """읽고-고치고-쓰기를 다른 세션과 겹치지 않게 한다. 안에서 state를 고치면 나갈 때 저장한다(예외면 저장 안 함)."""
    lock = _state_path(root).with_suffix(".lock")
    lock.parent.mkdir(parents=True, exist_ok=True)
    deadline = time.monotonic() + LOCK_WAIT
    while True:
        try:
            fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            break
        except FileExistsError:
            try:
                if time.time() - lock.stat().st_mtime > LOCK_STALE:
                    lock.unlink()
                    continue
            except (FileNotFoundError, PermissionError):
                pass
        except PermissionError:  # Windows: 다른 세션이 잠금 파일을 지우는 순간
            pass
        if time.monotonic() > deadline:
            raise ActiveError(f"{lock} 잠금이 {LOCK_WAIT}초 넘게 풀리지 않는다.")
        time.sleep(0.01)
    try:
        state = _load(root)
        yield state
        _save(root, state)
    finally:
        os.close(fd)
        try:
            lock.unlink()
        except FileNotFoundError:
            pass


def _stage_number(stage):
    if isinstance(stage, int) or str(stage).isdigit():
        number = int(stage)
        if 1 <= number <= len(STAGES):
            return number
    elif stage in STAGES:
        return STAGES.index(stage) + 1
    raise ActiveError(f"없는 단계: {stage}. 단계는 " + ", ".join(f"{i}. {s}" for i, s in enumerate(STAGES, 1)))


def _write_spec_stage(root, name, number):
    path = _spec_path(root, name)
    line = f"Stage: {number}. {STAGES[number - 1]}"
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f"{line}\n\n# {name}\n\n## 기획안\n\n## 의견 목록\n\n## Comments\n", encoding="utf-8")
        return
    lines = path.read_text(encoding="utf-8").split("\n")
    if lines and STAGE_LINE.match(lines[0]):
        lines[0] = line
    else:
        lines[:0] = [line, ""]
    path.write_text("\n".join(lines), encoding="utf-8")


def _view(entry):
    return {"name": entry["name"], "stage": entry["stage"], "stage_name": STAGES[entry["stage"] - 1]}


def _find(state, name):
    """진행 중 쇼츠나 동시 진행 목록에서 그 영상의 기록(고치면 state에 반영된다). 없으면 None."""
    if state["active"] is not None and state["active"]["name"] == name:
        return state["active"]
    return next((e for e in state["parallel"] if e["name"] == name), None)


def show(root=ROOT, video=None):
    state = _load(root)
    current = state["active"] if video is None else _find(state, video)
    return None if current is None else _view(current)


def held(root=ROOT):
    return list(_load(root)["held"])


def parallel(root=ROOT):
    return [_view(e) for e in _load(root)["parallel"]]


def spec_stage(root, name):
    """명세 Stage 줄의 단계(목록에서 빠진 게시 완료 편 등). 없으면 None."""
    try:
        return _view({"name": name, "stage": _spec_stage(root, name)})
    except ActiveError:
        return None


def start(root, name, parallel=False):
    with _locked(root) as state:
        if _find(state, name) is not None:
            return
        current = state["active"]
        if not parallel and current is not None and current["stage"] != len(STAGES):
            raise ActiveError(f"{current['name']}이(가) {current['stage']}. {STAGES[current['stage'] - 1]} 단계로 진행 중이다. "
                              "이어 하거나, hold로 보류한 뒤 시작한다(동시에 만들면 --parallel).")
        if name in state["held"]:
            number = _spec_stage(root, name)
            state["held"].remove(name)
        elif parallel and spec_stage(root, name) is not None:
            number = _spec_stage(root, name)
        else:
            number = 1
            _write_spec_stage(root, name, number)
        if parallel:
            state["parallel"] = [e for e in state["parallel"] if e["stage"] != len(STAGES)]
            state["parallel"].append({"name": name, "stage": number})
        else:
            state["active"] = {"name": name, "stage": number}


def hold(root=ROOT, video=None):
    with _locked(root) as state:
        if video is None:
            if state["active"] is None:
                raise ActiveError("보류할 진행 중 쇼츠가 없다.")
            name = state["active"]["name"]
            state["active"] = None
        else:
            if _find(state, video) is None:
                raise ActiveError(f"{video}은(는) 진행 중 쇼츠도 동시 진행 목록에도 없다.")
            name = video
            if state["active"] is not None and state["active"]["name"] == video:
                state["active"] = None
            state["parallel"] = [e for e in state["parallel"] if e["name"] != video]
        state["held"].append(name)


def _spec_stage(root, name):
    path = _spec_path(root, name)
    first = path.read_text(encoding="utf-8").split("\n", 1)[0] if path.exists() else ""
    match = STAGE_LINE.match(first)
    if not match:
        raise ActiveError(f"{path} 첫 줄에 Stage: 줄이 없다.")
    return _stage_number(int(match.group(1)))


def set_stage(root, stage, video=None):
    number = _stage_number(stage)
    with _locked(root) as state:
        entry = state["active"] if video is None else _find(state, video)
        if entry is None:
            if video is None:
                raise ActiveError("진행 중인 쇼츠가 없다. 먼저 start한다.")
            raise ActiveError(f"{video}은(는) 진행 중 쇼츠도 동시 진행 목록에도 없다. 먼저 start --parallel한다.")
        entry["stage"] = number
        _write_spec_stage(root, entry["name"], number)


def log_stage(root, name, number, now=None):
    """속도 장부에 단계가 바뀐 시각을 덧붙인다(pace.py report의 단계별 경과)."""
    path = Path(root) / ".scratch" / name / "pace.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps({"t": time.time() if now is None else now, "ev": "stage", "stage": number}) + "\n")


def _lines(path):
    return path.read_text(encoding="utf-8", errors="replace").splitlines()  # splitlines: CRLF/LF 차이는 사라진다


def template_diffs(root, name):
    """[(파일, 다른 줄 수)]: 영상 폴더의 공통 스크립트 가운데 템플릿과 내용이 다른 것. 영상 폴더가 없으면 빈 목록."""
    template, video = Path(root) / TEMPLATE, Path(root) / name
    out = []
    if not video.is_dir() or video == template:
        return out
    for folder in COMMON_DIRS:
        for src in sorted((template / folder).glob("*.py")):
            rel = f"{folder}/{src.name}"
            if src.name.startswith("test_") or rel in PER_VIDEO or not (video / rel).is_file():
                continue
            a, b = _lines(src), _lines(video / rel)
            if a == b:
                continue
            codes = difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes()
            out.append((rel, sum(max(i2 - i1, j2 - j1) for tag, i1, i2, j1, j2 in codes if tag != "equal")))
    return out


def rule_audit_summary(root=ROOT, wait=RULE_AUDIT_WAIT):
    """규칙 집계 요약·알림. 스크립트가 없거나 실패·시간 초과면 빈 문자열(단계 바꾸기와 무관)."""
    script = Path(root) / RULE_AUDIT
    if not script.exists():
        return ""
    try:
        done = subprocess.run([sys.executable, str(script), "--root", str(root)], cwd=str(root), capture_output=True,
                              encoding="utf-8", errors="replace", timeout=wait)
    except (OSError, subprocess.SubprocessError):
        return ""
    return done.stdout.strip() if done.returncode == 0 else ""


def rule_alert_line(summary):
    """rule_audit.py 출력에서 '알림:' 아래 '  - ' 줄 수를 세어 한 줄로. 출력이 비면(집계 실패) None."""
    if not summary:
        return None
    lines = summary.splitlines()
    count = 0
    if "알림:" in lines:
        count = sum(1 for line in lines[lines.index("알림:") + 1:] if line.startswith("  - "))
    return f"규칙 알림 {count}개 → {RULE_STATS}" if count else "규칙 알림 없음"


def python_path(root=ROOT):
    """shorts-template/README.md "만드는 순서" 절의 `PY`는 `<경로>`. 못 찾으면 None."""
    path = Path(root) / README
    if not path.exists():
        return None
    section = path.read_text(encoding="utf-8").split("## 만드는 순서", 1)
    if len(section) < 2:
        return None
    match = PY_LINE.search(section[1].split("\n## ", 1)[0])
    return match.group(1) if match else None


def _line(entry):
    return f"{entry['name']}: {entry['stage']}. {entry['stage_name']}"


def main(argv):
    if not argv:
        raise SystemExit(__doc__)
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    command, args = argv[0], list(argv[1:])
    video = None
    if "--video" in args:
        i = args.index("--video")
        if i + 1 >= len(args):
            raise SystemExit(__doc__)
        video = args[i + 1]
        del args[i:i + 2]
    is_parallel = "--parallel" in args
    if is_parallel:
        args.remove("--parallel")
    try:
        if command == "show" and not args and not is_parallel:
            if video is not None:
                current = show(ROOT, video)
                print("없음" if current is None else _line(current))
            else:
                current = show(ROOT)
                print("없음" if current is None else _line(current))
                print("동시 진행: " + (", ".join(_line(e) for e in parallel(ROOT)) or "없음"))
                print("보류: " + (", ".join(held(ROOT)) or "없음"))
                py = python_path(ROOT)
                if py:
                    print(f"PY={py}")
        elif command == "start" and len(args) == 1 and video is None:
            start(ROOT, args[0], parallel=is_parallel)
        elif command == "stage" and len(args) == 1 and not is_parallel:
            publishing = _stage_number(args[0]) == len(STAGES)
            if publishing:
                current = show(ROOT, video)
                if current is not None:  # 없으면 set_stage가 ActiveError로 알린다
                    problems = summary_check.check_file(Path(ROOT) / summary_check.SUMMARY, current["name"])
                    if problems:
                        print(f"게시 완료로 바꾸지 않음({_line(current)} 그대로): references/summary.md를 고친다.",
                              file=sys.stderr)
                        for problem in problems:
                            print(f"- {problem}", file=sys.stderr)
                        return 1
            set_stage(ROOT, args[0], video)
            current = show(ROOT, video)
            log_stage(ROOT, current["name"], current["stage"])
            if not publishing:
                for rel, count in template_diffs(ROOT, current["name"]):
                    print(f"!! 템플릿과 다름: {rel} ({count}줄) — 템플릿 수정이 빠졌는지 본다")
            if publishing:
                line = rule_alert_line(rule_audit_summary(ROOT))  # 집계 파일 갱신은 rule_audit.py가 한다
                if line:
                    print(line)
        elif command == "hold" and not args and not is_parallel:
            hold(ROOT, video)
        else:
            raise SystemExit(__doc__)
    except ActiveError as error:
        print(f"상태 기록 실패: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
