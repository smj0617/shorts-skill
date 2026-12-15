"""시리즈 요약(references/summary.md)이 한도를 지키는지와 그 영상이 적혔는지 검사한다.

게시 완료(10단계)로 넘기기 전에 active.py stage가 부른다. 직접 돌릴 때(어느 폴더에서든):

    python .claude/skills/shorts/scripts/summary_check.py <영상 이름>    # 예: restapi-1-shorts 또는 restapi-1

어김을 한 줄씩 찍고 종료 1, 없으면 아무것도 찍지 않고 0.
검사: 전체 50줄 이하, 교훈 글머리 10개 이하·한 줄 300자 이하(공백 포함), 추세 표 데이터 줄 3개 이하, 최근 3개 영상·다음 편 후보 글머리 각 3개 이하,
영상 짧은 이름(restapi-1-shorts → restapi-1)이 다룬 주제·최근 3개 영상·추세에 모두 있는지.
절 제목은 꼬리("## 교훈 (10줄 안)")가 붙어도 앞부분으로 찾고, 절이 없으면 그것도 어김이다.
"""
import re
import sys
from pathlib import Path

SUMMARY = Path(".claude") / "skills" / "shorts" / "references" / "summary.md"  # 프로젝트 루트 기준
DEFAULT_FILE = Path(__file__).resolve().parents[1] / "references" / "summary.md"
MAX_LINES = 50
LESSON = "교훈"
LESSON_MAX_CHARS = 300  # 교훈 한 줄 길이(공백 포함 len) 상한, 넘으면 오래된 부분을 history.md로
BULLET_LIMITS = (("교훈", 10), ("최근 3개 영상", 3), ("다음 편 후보", 3))
TREND = "추세"
TREND_LIMIT = 3
NAME_SECTIONS = ("다룬 주제", "최근 3개 영상", "추세")
TABLE_SEPARATOR = re.compile(r"^\|[\s:|-]+\|$")


def short_name(video):
    return video[:-len("-shorts")] if video.endswith("-shorts") else video


def _sections(lines):
    """{'## ' 뒤 제목 전체(꼬리 포함): 그 절의 본문 줄 목록}."""
    sections, current = {}, None
    for line in lines:
        if line.startswith("## "):
            current = line[3:].strip()
            sections[current] = []
        elif current is not None:
            sections[current].append(line)
    return sections


def _find(sections, prefix):
    """제목이 prefix로 시작하는 첫 절의 본문(꼬리 '(…)' 허용). 없으면 None."""
    for title, body in sections.items():
        if title == prefix or title.startswith(prefix + " ") or title.startswith(prefix + "("):
            return body
    return None


def _bullets(body):
    return sum(1 for line in body if line.startswith("- "))


def _table_rows(body):
    table = [line.strip() for line in body if line.strip().startswith("|")]
    rows = [line for line in table[1:] if not TABLE_SEPARATOR.match(line)]  # 머리줄·구분줄 빼기
    return len(rows)


def check(text, video):
    """어긴 까닭 문자열 목록(지키면 빈 목록)."""
    lines = text.splitlines()
    problems = []
    if len(lines) > MAX_LINES:
        problems.append(f"전체 {len(lines)}줄: {MAX_LINES}줄 이하여야 한다")
    sections = _sections(lines)
    needed = [name for name, _ in BULLET_LIMITS] + [TREND] + list(NAME_SECTIONS)
    for name in dict.fromkeys(needed):  # 순서 지키며 겹침 빼기
        if _find(sections, name) is None:
            problems.append(f"'## {name}' 절이 없다")
    for name, limit in BULLET_LIMITS:
        body = _find(sections, name)
        if body is not None and _bullets(body) > limit:
            problems.append(f"'## {name}' 글머리 {_bullets(body)}개: {limit}개 이하여야 한다")
    lessons = _find(sections, LESSON)
    if lessons is not None:
        bullets = [line for line in lessons if line.startswith("- ")]
        for i, line in enumerate(bullets, 1):
            if len(line) > LESSON_MAX_CHARS:
                problems.append(f"교훈 {i}번째 줄 {len(line)}자 > {LESSON_MAX_CHARS}: 오래된 부분을 history.md로 내린다")
    trend = _find(sections, TREND)
    if trend is not None and _table_rows(trend) > TREND_LIMIT:
        problems.append(f"'## {TREND}' 표 데이터 줄 {_table_rows(trend)}개: {TREND_LIMIT}개 이하여야 한다")
    short = short_name(video)
    pattern = re.compile(r"(?<![\w-])" + re.escape(short) + r"(?!\d)")
    for name in NAME_SECTIONS:
        body = _find(sections, name)
        if body is not None and not pattern.search("\n".join(body)):
            problems.append(f"'## {name}' 절에 {short}이(가) 없다")
    return problems


def check_file(path, video):
    path = Path(path)
    if not path.exists():
        return [f"{path}가 없다"]
    return check(path.read_text(encoding="utf-8"), video)


def main(argv):
    if len(argv) != 1:
        raise SystemExit(__doc__)
    sys.stdout.reconfigure(encoding="utf-8")
    problems = check_file(DEFAULT_FILE, argv[0])
    for problem in problems:
        print(problem)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
