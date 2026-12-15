import tempfile
import unittest
from pathlib import Path

import active


class ActiveTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def spec(self, name):
        return (self.root / ".scratch" / name / "spec.md").read_text(encoding="utf-8")

    def test_nothing_in_progress(self):
        self.assertIsNone(active.show(self.root))

    def test_start_records_first_stage_in_state_and_spec(self):
        active.start(self.root, "cache-shorts")
        self.assertEqual(active.show(self.root), {"name": "cache-shorts", "stage": 1, "stage_name": "기획"})
        self.assertEqual(self.spec("cache-shorts").splitlines()[0], "Stage: 1. 기획")

    def test_stage_by_name_or_number_rewrites_only_the_stage_line(self):
        active.start(self.root, "cache-shorts")
        spec = self.root / ".scratch" / "cache-shorts" / "spec.md"
        spec.write_text("Stage: 1. 기획\n\n# 캐시\n\n## 기획안\n\n남길 문장: 캐시는 빠르다.\n", encoding="utf-8")
        active.set_stage(self.root, "기획안 승인 대기")
        self.assertEqual(self.spec("cache-shorts"), "Stage: 2. 기획안 승인 대기\n\n# 캐시\n\n## 기획안\n\n남길 문장: 캐시는 빠르다.\n")
        active.set_stage(self.root, 9)
        self.assertEqual(active.show(self.root)["stage_name"], "썸네일")
        self.assertEqual(self.spec("cache-shorts").splitlines()[0], "Stage: 9. 썸네일")

    def test_unknown_stage_changes_nothing(self):
        active.start(self.root, "cache-shorts")
        for bad in ("기획안 승인", 0, 11):
            with self.assertRaises(active.ActiveError):
                active.set_stage(self.root, bad)
        self.assertEqual(active.show(self.root)["stage"], 1)

    def test_stage_without_active_short_fails(self):
        with self.assertRaises(active.ActiveError):
            active.set_stage(self.root, "제작")

    def test_second_short_waits_until_first_is_held(self):
        active.start(self.root, "cache-shorts")
        with self.assertRaises(active.ActiveError):
            active.start(self.root, "jwt-shorts")
        self.assertEqual(active.show(self.root)["name"], "cache-shorts")

    def test_held_short_resumes_at_its_spec_stage(self):
        active.start(self.root, "cache-shorts")
        active.set_stage(self.root, "제작")
        active.hold(self.root)
        self.assertIsNone(active.show(self.root))
        self.assertEqual(active.held(self.root), ["cache-shorts"])
        active.start(self.root, "jwt-shorts")
        active.hold(self.root)
        active.start(self.root, "cache-shorts")
        self.assertEqual(active.show(self.root), {"name": "cache-shorts", "stage": 5, "stage_name": "제작"})
        self.assertEqual(active.held(self.root), ["jwt-shorts"])

    def test_published_short_makes_room_for_a_new_one(self):
        active.start(self.root, "cache-shorts")
        active.set_stage(self.root, "게시 완료")
        active.start(self.root, "jwt-shorts")
        self.assertEqual(active.show(self.root)["name"], "jwt-shorts")
        self.assertEqual(active.held(self.root), [])
        self.assertEqual(self.spec("cache-shorts").splitlines()[0], "Stage: 10. 게시 완료")

    def test_parallel_start_joins_without_stopping_the_active_one(self):
        active.start(self.root, "xss-1-shorts")
        with self.assertRaises(active.ActiveError):
            active.start(self.root, "xss-2-shorts")
        active.start(self.root, "xss-2-shorts", parallel=True)
        self.assertEqual(active.show(self.root)["name"], "xss-1-shorts")
        self.assertEqual(active.parallel(self.root), [{"name": "xss-2-shorts", "stage": 1, "stage_name": "기획"}])
        self.assertEqual(self.spec("xss-2-shorts").splitlines()[0], "Stage: 1. 기획")

    def test_parallel_start_keeps_the_stage_already_in_the_spec(self):
        spec = self.root / ".scratch" / "xss-3-shorts" / "spec.md"
        spec.parent.mkdir(parents=True)
        spec.write_text("Stage: 3. 곡 받기와 녹음\n\n# XSS 3\n", encoding="utf-8")
        active.start(self.root, "xss-3-shorts", parallel=True)
        self.assertEqual(active.show(self.root, "xss-3-shorts")["stage"], 3)
        self.assertEqual(self.spec("xss-3-shorts"), "Stage: 3. 곡 받기와 녹음\n\n# XSS 3\n")

    def test_stage_with_video_changes_only_that_video(self):
        active.start(self.root, "xss-1-shorts")
        active.start(self.root, "xss-2-shorts", parallel=True)
        active.start(self.root, "xss-3-shorts", parallel=True)
        active.set_stage(self.root, "제작", video="xss-2-shorts")
        active.set_stage(self.root, 2, video="xss-1-shorts")
        self.assertEqual(active.show(self.root, "xss-1-shorts")["stage"], 2)
        self.assertEqual(active.show(self.root, "xss-2-shorts")["stage"], 5)
        self.assertEqual(active.show(self.root, "xss-3-shorts")["stage"], 1)
        self.assertEqual(self.spec("xss-2-shorts").splitlines()[0], "Stage: 5. 제작")
        self.assertEqual(self.spec("xss-3-shorts").splitlines()[0], "Stage: 1. 기획")
        self.assertIsNone(active.show(self.root, "xss-9-shorts"))
        with self.assertRaises(active.ActiveError):
            active.set_stage(self.root, 2, video="xss-9-shorts")

    def test_hold_with_video_moves_only_that_video_and_start_resumes_it(self):
        active.start(self.root, "xss-1-shorts")
        active.start(self.root, "xss-2-shorts", parallel=True)
        active.set_stage(self.root, 4, video="xss-2-shorts")
        active.hold(self.root, video="xss-2-shorts")
        self.assertEqual(active.parallel(self.root), [])
        self.assertEqual(active.held(self.root), ["xss-2-shorts"])
        self.assertEqual(active.show(self.root)["name"], "xss-1-shorts")
        active.start(self.root, "xss-2-shorts", parallel=True)
        self.assertEqual(active.show(self.root, "xss-2-shorts")["stage"], 4)
        self.assertEqual(active.held(self.root), [])

    def test_published_parallel_short_stays_until_the_next_parallel_start(self):
        active.start(self.root, "xss-2-shorts", parallel=True)
        active.set_stage(self.root, "게시 완료", video="xss-2-shorts")
        self.assertEqual(active.show(self.root, "xss-2-shorts")["stage_name"], "게시 완료")
        active.start(self.root, "xss-3-shorts", parallel=True)
        self.assertEqual([e["name"] for e in active.parallel(self.root)], ["xss-3-shorts"])
        self.assertEqual(active.spec_stage(self.root, "xss-2-shorts")["stage"], 10)

    def test_old_state_file_without_parallel_list_still_works(self):
        state = self.root / ".scratch" / "shorts-active.json"
        state.parent.mkdir(parents=True)
        state.write_text('{"active": {"name": "xss-1-shorts", "stage": 1}, "held": []}', encoding="utf-8")
        active.start(self.root, "xss-2-shorts", parallel=True)
        self.assertEqual(active.show(self.root)["name"], "xss-1-shorts")
        self.assertEqual(len(active.parallel(self.root)), 1)

    def test_sessions_changing_at_once_lose_no_video(self):
        import threading
        names = [f"xss-{i}-shorts" for i in range(1, 7)]

        def session(name):
            active.start(self.root, name, parallel=True)
            for stage in range(2, 7):
                active.set_stage(self.root, stage, video=name)

        threads = [threading.Thread(target=session, args=(n,)) for n in names]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(sorted((e["name"], e["stage"]) for e in active.parallel(self.root)), [(n, 6) for n in names])
        self.assertFalse((self.root / ".scratch" / "shorts-active.lock").exists())
        self.assertEqual(list((self.root / ".scratch").glob("*.tmp")), [])

    def test_cli_show_lists_active_parallel_and_held(self):
        import contextlib
        import io
        active.start(self.root, "xss-1-shorts")
        active.start(self.root, "xss-2-shorts", parallel=True)
        out = io.TextIOWrapper(io.BytesIO(), encoding="utf-8")
        old = active.ROOT
        active.ROOT = self.root
        try:
            with contextlib.redirect_stdout(out):
                active.main(["stage", "3", "--video", "xss-2-shorts"])
                active.main(["show"])
                active.main(["show", "--video", "xss-2-shorts"])
        finally:
            active.ROOT = old
        out.flush()
        self.assertEqual(out.buffer.getvalue().decode("utf-8").splitlines(), [
            "xss-1-shorts: 1. 기획",
            "동시 진행: xss-2-shorts: 3. 곡 받기와 녹음",
            "보류: 없음",
            "xss-2-shorts: 3. 곡 받기와 녹음",
        ])

    def _cli(self, *argv):
        import contextlib
        import io
        out = io.TextIOWrapper(io.BytesIO(), encoding="utf-8")
        err = io.TextIOWrapper(io.BytesIO(), encoding="utf-8")
        old = active.ROOT
        active.ROOT = self.root
        try:
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                code = active.main(list(argv))
        finally:
            active.ROOT = old
        out.flush()
        err.flush()
        self.err = err.buffer.getvalue().decode("utf-8")
        return code, out.buffer.getvalue().decode("utf-8")

    def _fake_audit(self, body):
        script = self.root / active.RULE_AUDIT
        script.parent.mkdir(parents=True, exist_ok=True)
        script.write_text(body, encoding="utf-8")

    def _summary(self, *shorts, lessons=1):
        """임시 루트에 시리즈 요약(references/summary.md)을 둔다. shorts는 짧은 이름(xss-1)."""
        path = self.root / active.summary_check.SUMMARY
        path.parent.mkdir(parents=True, exist_ok=True)
        names = list(shorts)
        lines = ["# 시리즈 요약", "", "## 교훈 (10줄 안)", ""] + [f"- 교훈 {i}" for i in range(lessons)]
        lines += ["", "## 추세 (최근 3편)", "", "| 영상 | 곡 |", "|---|---|"] + [f"| {n} | 1곡 |" for n in names]
        lines += ["", "## 최근 3개 영상", ""] + [f"- {n}-shorts" for n in names]
        lines += ["", "## 다룬 주제 (쇼츠만)", ""] + [f"- {n}: 주제" for n in names]
        lines += ["", "## 다음 편 후보 (3줄까지)", "", "- 후보"]
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    def test_publishing_checks_summary_before_changing_the_stage(self):
        active.start(self.root, "xss-1-shorts")
        self._summary("xss-2", lessons=11)
        code, out = self._cli("stage", "10")
        self.assertNotEqual(code, 0)
        self.assertIn("xss-1-shorts: 1. 기획 그대로", self.err)
        self.assertIn("'## 교훈' 글머리 11개", self.err)
        self.assertIn("'## 다룬 주제' 절에 xss-1이(가) 없다", self.err)
        self.assertEqual(active.show(self.root)["stage"], 1)
        self.assertEqual(self.spec("xss-1-shorts").splitlines()[0], "Stage: 1. 기획")
        self._summary("xss-1")
        self.assertEqual(self._cli("stage", "10"), (0, ""))
        self.assertEqual(active.show(self.root)["stage"], 10)

    def test_publishing_without_summary_file_keeps_the_stage(self):
        active.start(self.root, "xss-1-shorts")
        code, _ = self._cli("stage", "게시 완료")
        self.assertNotEqual(code, 0)
        self.assertIn("summary.md가 없다", self.err)
        self.assertEqual(active.show(self.root)["stage"], 1)

    def test_publishing_with_video_checks_that_video(self):
        active.start(self.root, "xss-1-shorts")
        active.start(self.root, "xss-2-shorts", parallel=True)
        self._summary("xss-1")
        code, _ = self._cli("stage", "10", "--video", "xss-2-shorts")
        self.assertNotEqual(code, 0)
        self.assertIn("xss-2", self.err)
        self.assertEqual(active.show(self.root, "xss-2-shorts")["stage"], 1)
        self.assertEqual(self._cli("stage", "10"), (0, ""))  # 진행 중 쇼츠 xss-1은 적혀 있다

    def test_publishing_prints_rule_audit_summary(self):
        active.start(self.root, "xss-1-shorts")
        self._summary("xss-1")
        self._fake_audit("import sys\nsys.stdout.reconfigure(encoding='utf-8')\n"
                         "print('규칙 감사 최근 14일\\n  녹음 허락: 0/0/0\\n알림:\\n  - 검사 시점 2번\\n  - 녹음 허락 3번')\n")
        code, out = self._cli("stage", "게시 완료")
        self.assertEqual(code, 0)
        self.assertEqual(out.splitlines(), ["규칙 알림 2개 → .scratch/rule-stats.md"])  # 표·알림 본문은 찍지 않는다
        self.assertEqual(active.show(self.root)["stage"], 10)

    def test_publishing_without_alarms_prints_no_alarm_line(self):
        active.start(self.root, "xss-1-shorts")
        self._summary("xss-1")
        self._fake_audit("print('rule table')\n")
        code, out = self._cli("stage", "10")
        self.assertEqual((code, out.splitlines()), (0, ["규칙 알림 없음"]))

    def test_rule_alert_line_counts_alarms(self):
        self.assertIsNone(active.rule_alert_line(""))
        self.assertEqual(active.rule_alert_line("규칙 감사\n  녹음 허락: 0/0/0\n자세히: .scratch/rule-stats.md"), "규칙 알림 없음")
        self.assertEqual(active.rule_alert_line("표\n  - 표 안의 줄\n알림:\n  - 하나"), "규칙 알림 1개 → .scratch/rule-stats.md")

    def test_cli_show_ends_with_python_path_from_readme(self):
        readme = self.root / active.README
        readme.parent.mkdir(parents=True, exist_ok=True)
        readme.write_text("# 템플릿\n\n`PY`는 `C:\\wrong\\python.exe`다.\n\n## 만드는 순서\n\n"
                          "`PY`는 `C:\\venv\\Scripts\\python.exe`(numpy)다.\n\n## 다음 절\n", encoding="utf-8")
        code, out = self._cli("show")
        self.assertEqual(code, 0)
        self.assertEqual(out.splitlines(), ["없음", "동시 진행: 없음", "보류: 없음", "PY=C:\\venv\\Scripts\\python.exe"])
        readme.write_text("## 만드는 순서\n\nPY 없음\n", encoding="utf-8")
        self.assertEqual(self._cli("show")[1].splitlines()[-1], "보류: 없음")  # 못 찾으면 줄 생략

    def test_real_readme_has_python_path(self):
        self.assertTrue(active.python_path(active.ROOT).endswith("python.exe"))

    def test_other_stages_do_not_run_rule_audit(self):
        active.start(self.root, "xss-1-shorts")
        self._fake_audit("print('불리면 안 됨')\n")
        code, out = self._cli("stage", "9")
        self.assertEqual((code, out), (0, ""))

    def test_publishing_works_without_or_with_broken_rule_audit(self):
        active.start(self.root, "xss-1-shorts")
        active.start(self.root, "xss-2-shorts", parallel=True)
        self._summary("xss-1", "xss-2")
        self.assertEqual(self._cli("stage", "10"), (0, ""))  # 스크립트 없음
        self._fake_audit("raise SystemExit('깨짐')\n")
        self.assertEqual(self._cli("stage", "10", "--video", "xss-2-shorts"), (0, ""))
        self.assertEqual(active.spec_stage(self.root, "xss-2-shorts")["stage"], 10)

    def test_slow_rule_audit_times_out_without_blocking_the_stage(self):
        active.start(self.root, "xss-1-shorts")
        self._fake_audit("import time\ntime.sleep(5)\nprint('늦음')\n")
        self.assertEqual(active.rule_audit_summary(self.root, wait=0.5), "")


    def _common(self, folder, rel, text, newline="\n"):
        path = self.root / folder / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text.replace("\n", newline).encode("utf-8"))

    def test_stage_warns_about_common_scripts_that_differ_from_the_template(self):
        active.start(self.root, "xss-1-shorts")
        for folder in ("shorts-template", "xss-1-shorts"):
            self._common(folder, "compositions/keys.py", "a = 1\nb = 2\nc = 3\n")
            self._common(folder, "narration/build.py", "x = 1\n")
            self._common(folder, "compositions/make_scene_a.py", "scene = 'a'\n")
            self._common(folder, "thumbnail/test_thumbnail.py", "t = 1\n")
        self._common("xss-1-shorts", "narration/build.py", "x = 1\n", newline="\r\n")      # 줄바꿈만 다름
        self._common("xss-1-shorts", "compositions/hero.py", "hero = 1\n")                  # 템플릿에 없는 파일
        self._common("shorts-template", "narration/music.py", "m = 1\n")                    # 영상에 없는 파일
        self.assertEqual(self._cli("stage", "4"), (0, ""))
        self._common("shorts-template", "compositions/keys.py", "a = 1\nb = 20\nc = 3\nd = 4\n")  # 템플릿만 고침
        self._common("xss-1-shorts", "compositions/make_scene_a.py", "scene = 'hook'\n")    # 영상마다 다시 쓰는 파일
        self._common("xss-1-shorts", "thumbnail/test_thumbnail.py", "t = 2\n")              # 테스트는 보지 않는다
        code, out = self._cli("stage", "5")
        self.assertEqual(code, 0)
        self.assertEqual(out.splitlines(), ["!! 템플릿과 다름: compositions/keys.py (2줄) — 템플릿 수정이 빠졌는지 본다"])
        self.assertEqual(active.show(self.root)["stage"], 5)                                # 막지 않는다

    def test_stage_is_quiet_without_a_video_folder_and_when_publishing(self):
        active.start(self.root, "xss-1-shorts")
        self._common("shorts-template", "compositions/keys.py", "a = 1\n")
        self.assertEqual(self._cli("stage", "2"), (0, ""))                                  # 영상 폴더가 아직 없다
        self._common("xss-1-shorts", "compositions/keys.py", "a = 2\n")
        self._summary("xss-1")
        self.assertEqual(self._cli("stage", "10"), (0, ""))                                 # 게시가 끝난 단계

    def test_cli_stage_appends_a_stage_line_to_the_pace_ledger(self):
        import json
        active.start(self.root, "xss-1-shorts")
        active.start(self.root, "xss-2-shorts", parallel=True)
        ledger = self.root / ".scratch" / "xss-2-shorts" / "pace.jsonl"
        self.assertFalse(ledger.exists())
        self._cli("stage", "3", "--video", "xss-2-shorts")
        self._cli("stage", "제작", "--video", "xss-2-shorts")
        self.assertNotEqual(self._cli("stage", "11", "--video", "xss-2-shorts")[0], 0)      # 없는 단계는 적지 않는다
        recs = [json.loads(ln) for ln in ledger.read_text(encoding="utf-8").splitlines()]
        self.assertEqual([(r["ev"], r["stage"]) for r in recs], [("stage", 3), ("stage", 5)])
        self.assertTrue(all(isinstance(r["t"], float) for r in recs))
        self.assertFalse((self.root / ".scratch" / "xss-1-shorts" / "pace.jsonl").exists())  # 다른 영상 장부는 그대로


if __name__ == "__main__":
    unittest.main()
