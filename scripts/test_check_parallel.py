"""렌더 전 검사의 썸네일 확인(check_parallel.py check_thumbnail) 테스트. hyperframes는 부르지 않는다.

    cd .claude/skills/shorts/scripts && python -m unittest test_check_parallel -v
"""
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import check_parallel

SCRIPT = Path(check_parallel.__file__)


class ThumbnailCheckTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.vid = Path(self._tmp.name) / "demo-shorts"
        (self.vid / "thumbnail").mkdir(parents=True)

    def tearDown(self):
        self._tmp.cleanup()

    def _rules(self, body):
        (self.vid / "thumbnail" / "test_thumbnail_rules.py").write_text(
            "import unittest\n\n\nclass T(unittest.TestCase):\n    def test_rule(self):\n        " + body + "\n",
            encoding="utf-8")

    def test_missing_thumbnail_fails_with_the_command_to_make_it(self):
        self._rules("pass")
        self.assertEqual(check_parallel.check_thumbnail(self.vid, sys.executable), (
            False, ["!! thumbnail/thumb.png 없음 — python thumbnail/promote_rough.py <고른 러프 번호>"]))

    def test_thumbnail_without_a_rules_test_passes_quietly(self):
        (self.vid / "thumbnail" / "thumb.png").write_bytes(b"png")
        self.assertEqual(check_parallel.check_thumbnail(self.vid, sys.executable), (True, []))

    def test_rules_test_runs_in_the_thumbnail_folder_and_its_failure_is_reported(self):
        (self.vid / "thumbnail" / "thumb.png").write_bytes(b"png")
        self._rules("from pathlib import Path; self.assertTrue(Path('thumb.png').exists())")
        self.assertEqual(check_parallel.check_thumbnail(self.vid, sys.executable),
                         (True, ["썸네일 기준 테스트 통과(thumbnail/test_thumbnail_rules.py)"]))
        self._rules("self.fail('big line under 60px')")
        ok, lines = check_parallel.check_thumbnail(self.vid, sys.executable)
        self.assertFalse(ok)
        self.assertEqual(lines[0], "!! 썸네일 기준 테스트 실패(thumbnail/test_thumbnail_rules.py):")
        self.assertTrue(any("big line under 60px" in ln for ln in lines))

    def test_cli_full_stops_before_the_frame_check_when_the_thumbnail_is_missing(self):
        done = subprocess.run([sys.executable, str(SCRIPT), str(self.vid), "--full"], capture_output=True,
                              encoding="utf-8", errors="replace", timeout=60)
        self.assertEqual(done.returncode, 1)
        self.assertEqual(done.stdout.splitlines(),
                         ["!! thumbnail/thumb.png 없음 — python thumbnail/promote_rough.py <고른 러프 번호>"])
        self.assertFalse((self.vid / ".harness").exists())            # 검사는 띄우지 않았다


if __name__ == "__main__":
    unittest.main()
