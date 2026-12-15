import tempfile
import unittest
from pathlib import Path

import summary_check


def summary(lessons=2, lesson_text=None, trend=("restapi-1",), recent=("restapi-1-shorts",), topics=("restapi-1",), candidates=2,
            extra_lines=0, drop=()):
    parts = {
        "교훈 (10줄 안)": [f"- [기획] 교훈 {i}" for i in range(lessons)] + list(lesson_text or ()),
        "추세 (최근 3편, 게시 완료 C4가 적는다)": ["| 영상 | 곡 |", "|---|---|"] + [f"| {n} | 1곡 |" for n in trend],
        "최근 3개 영상": [f"- 2026-12-08 {n} (1:17): 설명" for n in recent],
        "다룬 주제 (쇼츠만, 롱폼은 두지 않는다)": [f"- 2026-12-08 {n}: 주제" for n in topics],
        "다음 편 후보 (3줄까지)": [f"- 후보 {i}" for i in range(candidates)],
    }
    lines = ["# 시리즈 요약", ""] + ["설명"] * extra_lines
    for title, body in parts.items():
        if title.split(" ")[0] in drop:
            continue
        lines += ["", f"## {title}", ""] + body
    return "\n".join(lines) + "\n"


class SummaryCheckTest(unittest.TestCase):
    def test_within_limits_passes(self):
        self.assertEqual(summary_check.check(summary(), "restapi-1-shorts"), [])
        self.assertEqual(summary_check.check(summary(), "restapi-1"), [])

    def test_exact_limits_pass(self):
        text = summary(lessons=10, trend=("restapi-1", "a-1", "b-1"), recent=("restapi-1", "a", "b"), candidates=3)
        self.assertLessEqual(len(text.splitlines()), 50)
        self.assertEqual(summary_check.check(text, "restapi-1-shorts"), [])

    def test_too_many_lines(self):
        text = summary(extra_lines=40)
        problems = summary_check.check(text, "restapi-1-shorts")
        self.assertEqual(len(problems), 1)
        self.assertIn(f"전체 {len(text.splitlines())}줄", problems[0])

    def test_each_section_limit(self):
        text = summary(lessons=11, trend=("restapi-1", "a", "b", "c"), recent=("restapi-1", "a", "b", "c"), candidates=4)
        problems = summary_check.check(text, "restapi-1-shorts")
        self.assertEqual(problems, [
            "'## 교훈' 글머리 11개: 10개 이하여야 한다",
            "'## 최근 3개 영상' 글머리 4개: 3개 이하여야 한다",
            "'## 다음 편 후보' 글머리 4개: 3개 이하여야 한다",
            "'## 추세' 표 데이터 줄 4개: 3개 이하여야 한다",
        ])

    def test_lesson_line_length_limit(self):
        ok = "- " + "가" * 298  # 공백 포함 정확히 300자
        self.assertEqual(summary_check.check(summary(lesson_text=[ok]), "restapi-1-shorts"), [])
        long = "- " + "가 " * 150  # 302자
        problems = summary_check.check(summary(lesson_text=[ok, long]), "restapi-1-shorts")
        self.assertEqual(problems, ["교훈 4번째 줄 302자 > 300: 오래된 부분을 history.md로 내린다"])

    def test_name_missing_from_sections(self):
        problems = summary_check.check(summary(trend=("other-1",), recent=("restapi-1",), topics=()), "restapi-1-shorts")
        self.assertEqual(problems, [
            "'## 다룬 주제' 절에 restapi-1이(가) 없다",
            "'## 추세' 절에 restapi-1이(가) 없다",
        ])

    def test_longer_name_does_not_count(self):
        text = summary(trend=("restapi-10",), recent=("restapi-10-shorts",), topics=("xrestapi-1",))
        self.assertEqual(len(summary_check.check(text, "restapi-1-shorts")), 3)

    def test_missing_section_is_a_problem(self):
        problems = summary_check.check(summary(drop=("추세", "교훈")), "restapi-1-shorts")
        self.assertEqual(problems, ["'## 교훈' 절이 없다", "'## 추세' 절이 없다"])

    def test_missing_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            problems = summary_check.check_file(Path(tmp) / "summary.md", "restapi-1-shorts")
        self.assertEqual(len(problems), 1)
        self.assertIn("summary.md가 없다", problems[0])

    def test_cli_exit_codes(self):
        import contextlib
        import io
        out = io.StringIO()
        old = summary_check.DEFAULT_FILE
        with tempfile.TemporaryDirectory() as tmp:
            summary_check.DEFAULT_FILE = Path(tmp) / "summary.md"
            summary_check.DEFAULT_FILE.write_text(summary(), encoding="utf-8")
            try:
                with contextlib.redirect_stdout(out):
                    out.reconfigure = lambda **_: None
                    self.assertEqual(summary_check.main(["restapi-1-shorts"]), 0)
                    self.assertEqual(summary_check.main(["nothing-1-shorts"]), 1)
            finally:
                summary_check.DEFAULT_FILE = old
        self.assertEqual(out.getvalue().count("nothing-1이(가) 없다"), 3)


if __name__ == "__main__":
    unittest.main()
