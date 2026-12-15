"""받아쓰기 검사(check_transcript.py) 테스트. whisper·ffmpeg 없이 가짜 받아쓰기 구간으로 돌린다.

    cd .claude/skills/shorts/scripts && python -m unittest test_check_transcript -v
"""
import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

import check_transcript as ct

LINES = [
    ("hook", "여러분은 이미 레스트 API를 쓰고 있을 겁니다.", "여러분은 이미\nREST API를 쓰고 있을 겁니다."),
    ("trouble", "부탁을 보낼 때는 서버의 웹 주소 하나를 부릅니다.", "부탁을 보낼 때는\n서버의 웹 주소 하나를 부릅니다."),
    ("trouble", "그러면 앱을 만드는 사람은 무슨 주소를 불러야 할지 알기 힘듭니다.",
     "그러면 앱을 만드는 사람은\n무슨 주소를 불러야 할지 알기 힘듭니다."),
    ("solve", "대상이 아무리 늘어도, 할 일을 나타내는 말은 그대로입니다.", "대상이 아무리 늘어도,\n할 일을 나타내는 말은 그대로입니다."),
    ("name", "이렇게 나눠서 부탁을 받는 창구가 바로 레스트 API입니다.", "이렇게 나눠서 부탁을 받는 창구가\n바로 REST API입니다."),
]


def script(lines=LINES):
    scenes = {}
    for sid, say, cap in lines:
        scenes.setdefault(sid, []).append({"say": say, "cap": cap})
    return {"style": "a", "scenes": [{"id": k, "lines": v} for k, v in scenes.items()]}


def heard(texts, step=5.0):
    """줄마다 한 구간, step초 간격."""
    return [(i * step, i * step + step - 0.5, t) for i, t in enumerate(texts)]


def fake(segments):
    calls = []

    def transcribe(mp4):
        calls.append(mp4)
        return segments
    transcribe.calls = calls
    return transcribe


class CompareTest(unittest.TestCase):
    def test_normalize_keeps_only_hangul_latin_digits_lowercased(self):
        self.assertEqual(ct.normalize("REST API, 2번째\n줄·끝!"), "restapi2번째줄끝")

    def test_all_lines_heard_pass(self):
        res = ct.compare(ct.load_lines(script()), heard([s for _, s, _ in LINES]))
        self.assertTrue(all(r["score"] == 1.0 for r in res))
        self.assertEqual(ct.report(res)[1], 0)

    def test_whisper_writing_cap_spelling_still_passes(self):
        # whisper가 "레스트 API" 대신 "REST API"로 적어도 cap 쪽 점수로 통과
        res = ct.compare(ct.load_lines(script()), heard([c.replace("\n", " ") for _, _, c in LINES]))
        self.assertTrue(all(r["score"] == 1.0 for r in res), [r["score"] for r in res])

    def test_whole_missing_line_is_flagged_not_rescued_by_scattered_chars(self):
        # 3번째 줄을 통째로 뺀다. 남은 줄들에 '주소를', '부', '을', '는' 같은 글자가 흩어져 있어도 !!여야 한다.
        texts = [s for _, s, _ in LINES]
        segs = heard(texts[:2] + texts[3:])
        res = ct.compare(ct.load_lines(script()), segs)
        self.assertLess(res[2]["score"], ct.PASS)
        self.assertTrue(all(r["score"] >= ct.PASS for i, r in enumerate(res) if i != 2))
        out, code = ct.report(res)
        self.assertEqual(code, 1)
        flagged = [l for l in out if l.startswith("!!")]
        self.assertEqual(len(flagged), 1)
        self.assertIn(LINES[2][1], flagged[0])
        # 시각은 빠진 자리 앞뒤 구간(흩어진 글자가 맞은 앞 구간 0:05, 또는 바로 다음 구간 0:10)
        self.assertRegex(flagged[0], r"^!! 0\.\d\d 0:(05|10) ")

    def test_missing_line_whose_words_appear_elsewhere_is_still_flagged(self):
        # 빠진 줄의 글자가 다른 줄에 모두 흩어져 있다: 줄 하나를 받아쓰기 전체와 따로 맞추면 1.0으로 통과한다.
        says = ["웹 주소마다 다른 대상을 적습니다.", "주소마다 할 일을 붙입니다.", "할 일은 몇 가지뿐입니다.", "말을 골라 따로 붙입니다."]
        segs = heard([says[0], says[2], says[3]])
        alone = ct._score([says[1]], ct._flatten(segs)[0])[0][0]
        self.assertGreaterEqual(alone, ct.PASS)          # 따로 맞추면 걸리지 않는 함정
        res = ct.compare([("a", s, s) for s in says], segs)
        self.assertLess(res[1]["score"], ct.PASS)
        self.assertEqual([r["score"] >= ct.PASS for r in res], [True, False, True, True])

    def test_misheard_line_shows_time_script_and_what_was_heard(self):
        texts = [s for _, s, _ in LINES]
        texts[3] = "다른 말이 완전히 들렸습니다 고양이 강아지"
        out, code = ct.report(ct.compare(ct.load_lines(script()), heard(texts, step=40.0)))
        self.assertEqual(code, 1)
        i = next(i for i, l in enumerate(out) if l.startswith("!!"))
        self.assertIn("2:00", out[i])                     # 4번째 구간 시작 120초
        self.assertIn(LINES[3][1], out[i])
        self.assertIn("고양이 강아지", out[i + 1])

    def test_time_is_start_of_matched_segment(self):
        segs = [(0.0, 3.0, LINES[0][1]), (63.4, 70.0, LINES[1][1] + " " + LINES[2][1]),
                (75.0, 80.0, LINES[3][1]), (125.0, 130.0, LINES[4][1])]
        res = ct.compare(ct.load_lines(script()), segs)
        self.assertEqual([ct.mmss(r["start"]) for r in res], ["0:00", "1:03", "1:03", "1:15", "2:05"])


class ToolErrorTest(unittest.TestCase):
    def test_no_lines(self):
        with self.assertRaises(ct.ToolError):
            ct.load_lines({"style": "a", "scenes": [{"id": "hook", "lines": []}]})

    def test_line_without_say(self):
        with self.assertRaisesRegex(ct.ToolError, "say"):
            ct.load_lines({"style": "a", "scenes": [{"id": "hook", "lines": [{"cap": "자막만"}]}]})

    def test_empty_transcript(self):
        with self.assertRaisesRegex(ct.ToolError, "비었"):
            ct.compare(ct.load_lines(script()), [(0.0, 1.0, " ... ")])


class MainTest(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.TemporaryDirectory()
        self.vid = Path(self.d.name) / "demo-shorts"
        (self.vid / "narration").mkdir(parents=True)
        (self.vid / "renders").mkdir()
        (self.vid / "renders" / "final.mp4").write_bytes(b"")
        self.write_script(script())

    def tearDown(self):
        self.d.cleanup()

    def write_script(self, s):
        (self.vid / "narration" / "script.json").write_text(json.dumps(s, ensure_ascii=False), encoding="utf-8")

    def run_main(self, transcribe):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = ct.main([str(self.vid)], transcribe=transcribe)
        return code, buf.getvalue()

    def test_exit_0_and_transcript_written_with_times(self):
        t = fake(heard([s for _, s, _ in LINES]))
        code, out = self.run_main(t)
        self.assertEqual(code, 0, out)
        self.assertNotIn("!!", out)
        self.assertEqual(t.calls, [self.vid.resolve() / "renders" / "final.mp4"])
        saved = (self.vid / ".harness" / "complete" / "transcript.txt").read_text(encoding="utf-8")
        self.assertIn("[0:05-0:09] " + LINES[1][1], saved)

    def test_exit_1_when_a_line_is_missing(self):
        texts = [s for _, s, _ in LINES]
        code, out = self.run_main(fake(heard(texts[:4])))
        self.assertEqual(code, 1, out)
        self.assertIn("!!", out)
        self.assertIn(LINES[4][1], out)

    def test_exit_2_cases_print_one_line_reason(self):
        cases = {}
        cases["빈 받아쓰기"] = (script(), fake([]))
        cases["줄 0개"] = ({"style": "a", "scenes": []}, fake(heard(["아무 말"])))
        cases["say 없는 줄"] = ({"style": "a", "scenes": [{"id": "a", "lines": [{"cap": "자막"}]}]},
                             fake(heard(["자막"])))

        def no_module(mp4):
            raise ct.ToolError("모듈 없음(faster_whisper): 시스템 python으로 실행")
        cases["모듈 없음"] = (script(), no_module)
        for name, (s, t) in cases.items():
            with self.subTest(name):
                self.write_script(s)
                code, out = self.run_main(t)
                self.assertEqual(code, 2, out)
                self.assertTrue(out.startswith("오류: "), out)
                self.assertEqual(len(out.strip().splitlines()), 1, out)

    def test_exit_2_when_files_missing(self):
        (self.vid / "renders" / "final.mp4").unlink()
        code, out = self.run_main(fake(heard(["x"])))
        self.assertEqual(code, 2)
        self.assertIn("final.mp4", out)
        (self.vid / "narration" / "script.json").unlink()
        code, out = self.run_main(fake(heard(["x"])))
        self.assertEqual(code, 2)
        self.assertIn("script.json", out)


if __name__ == "__main__":
    unittest.main()
