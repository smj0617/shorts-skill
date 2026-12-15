import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

import script_lint

ROOT = Path(__file__).resolve().parents[4]
PUBLISHED = ["restapi-1", "addressbar-5", "addressbar-7", "closure-1", "xss-1", "xss-4"]
# 게시 뒤에 생긴 퇴짜 낱말로만 걸린다(2026-12-07 restapi-2 대본판의 '그대로'·'통째로', restapi-1의 '웹도 같습니다').
FLAGGED_BY_LATER_RULES = {"restapi-1": {"그대로"}, "addressbar-5": {"웹도 같습니다"},
                          "addressbar-7": {"통째로", "웹도 같습니다"}, "xss-1": {"웹도 같습니다"}}
# 2026-12-15 사용자가 승인한 게시작 9편에서 남아도 되는 것(편마다 까닭에 든 낱말). 나머지는 걸리면 안 된다.
APPROVED = {"restapi-1": ["그대로"], "restapi-2": [], "restapi-3": ["상한"], "restapi-4": [], "restapi-5": [],
            "restapi-6": [], "restapi-7": ["상한"], "cookie-1": [], "jwt-1": []}


def script(*scenes):
    return {"style": "a", "scenes": [{"id": sid, "lines": [{"say": s, "cap": s} for s in says]}
                                     for sid, says in scenes]}


def reasons(found):
    return [why for _, _, why in found]


def flagged(say, word):
    return any(word in why for why in reasons(script_lint.lint(script(("a", [say])))))


def series(tmp, endings, published=()):
    """<tmp>/x-<번호>-shorts/narration/script.json을 남길 문장 하나씩으로 만든다."""
    for num, ending in endings.items():
        video = Path(tmp) / f"x-{num}-shorts"
        (video / "narration").mkdir(parents=True)
        (video / "narration" / "script.json").write_text(
            json.dumps(script(("hook", ["서버가 글을 지웁니다."]), ("ending", [ending]))), encoding="utf-8")
        if num in published:
            (video / "publish-state.json").write_text(json.dumps({"video_id": "abc"}), encoding="utf-8")
    return Path(tmp)


def run_main(*args):
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
        code = script_lint.main(["script_lint.py", *args])
    return code, out.getvalue()


class ScriptLintTest(unittest.TestCase):
    def test_clean_script_passes(self):
        s = script(("hook", ["사이트에 비밀번호를 치면, 그게 진짜 그 사이트로 가는지 어떻게 알까요?"]),
                   ("name", ["개발에서는 이걸 TLS라고 부릅니다."]))
        self.assertEqual(script_lint.lint(s), [])

    def test_vague_words_flagged(self):
        s = script(("a", ["본문은 지우지 않고 둡니다.", "본문은 서버에 남습니다.",
                          "제목은 그대로입니다.", "요청마다 필요한 걸 다 들고 오면 통합니다."]))
        text = " ".join(reasons(script_lint.lint(s)))
        for word in ("둡니다", "남습니다", "그대로", "필요한 걸 다", "통한다"):
            self.assertIn(word, text)

    def test_vague_inflections_flagged(self):
        self.assertTrue(flagged("글을 지울지 둘지 정합니다.", "둡니다"))
        self.assertTrue(flagged("요청마다 증명서를 다 들고 오게 합니다.", "다 들고 오게"))
        self.assertTrue(flagged("서버에 남아 있는 글을 보냅니다.", "남습니다"))

    def test_auxiliary_duda_and_count_allowed(self):
        for say in ("취소를 부탁할 인터넷 주소도 앱이 외워 둡니다.", "번호를 저장소의 목록에 적어 둡니다.",
                    "쇼핑 앱은 손님이 많아서, 서버를 여러 대 둡니다.", "앱은 글을 맡아 둔 컴퓨터인 서버에 부탁을 보냅니다.",
                    "서버를 3대 둡니다.", "적어 둘지 지울지 정합니다."):
            self.assertEqual(script_lint.lint(script(("a", [say]))), [], say)
        for say in ("본문은 그대로 둡니다.", "제목은 서버가 둡니다."):
            self.assertTrue(flagged(say, "둡니다"), say)

    def test_word_meaning_gloss_flagged(self):
        for say in ("풋은 영어로 놓다라는 뜻입니다.", "패치는 덧대는 천 조각이라는 뜻이고,", "고치다를 뜻하는 말입니다."):
            found = script_lint.lint(script(("name", [say])))
            self.assertTrue(any("낱말풀이" in r for r in reasons(found)), say)
        for say in ("멱등은 한자로 거듭해도 같다는 말입니다.", "API는 응용 프로그램 인터페이스의 약자입니다."):
            self.assertTrue(flagged(say, "낱말풀이"), say)

    def test_concept_definition_is_not_gloss(self):
        for say in ("무상태는, 서버가 방금 누가 요청했는지 기억하지 않는다는 뜻입니다.",
                    "앞자리 4는 부탁이 잘못됐다는 뜻입니다."):
            self.assertEqual(script_lint.lint(script(("hook", [say]))), [], say)

    def test_bridge_and_preview_phrases_flagged(self):
        for say, word in (("웹도 같습니다.", "웹도 같습니다"), ("앱에서도 마찬가지입니다.", "마찬가지"),
                          ("레스트가 풀어 낸 방식입니다.", "풀어 낸"), ("주소를 따로 만들지 않고 씁니다.", "따로 만들지 않고"),
                          ("레스트가 답한 질문이 있습니다.", "질문이 있습니다"), ("오늘은 쿠키를 알아보겠습니다.", "알아보겠습니다"),
                          ("요청을 하나씩 살펴보겠습니다.", "알아보겠습니다")):
            self.assertTrue(flagged(say, word), say)

    def test_bridge_and_preview_lookalikes_pass(self):
        for say in ("몇 번을 보내도 서버에 저장되는 내용은 같습니다.", "두 번 계산해도 같습니다.",
                    "로그인은 한 번 했는데, 사이트는 다음 페이지에서 어떻게 나를 알아볼까요?",
                    "제목만 고쳤더니 본문이 빈칸이 되는 버그가 있습니다.", "비밀 키를 가진 서버는 민지를 알아봅니다."):
            self.assertEqual(script_lint.lint(script(("a", [say]))), [], say)

    def test_sentence_without_final_ending_flagged(self):
        for say in ("고칠까 다시 보낼까", "전체가 있으면 전체를, 한 칸만 있으면 그 칸만.", "자바 코드 위에 핀 장미 한 송이."):
            self.assertTrue(flagged(say, "종결어미"), say)

    def test_finished_sentences_pass_across_lines_and_quotes(self):
        s = script(("a", ["사이트가 남의 글을 화면에 내보내면,", "그 글을 연 브라우저가", "글 속 스크립트를 실행합니다.",
                          "'들리나, 오버.'", "앱은 어느 쪽인지 어떻게 알까요?", "신호가 끊겼다고 칩시다.",
                          "그래서 감독은 이렇게 외칩니다. '컷, 처음부터.'"]))
        self.assertEqual(script_lint.lint(s), [])

    def test_two_naming_sentences_flagged(self):
        one = ["개발에서는 이 번호를 쿠키라고 부릅니다.", "서버는 다시 로그인하라고 합니다."]
        self.assertEqual(script_lint.lint(script(("name", one))), [])
        found = script_lint.lint(script(("name", one + ["이 칸에 적는 이름을 메서드라고 부릅니다."])))
        self.assertEqual(len(found), 1)
        self.assertIn("이름 붙이는 문장이 2개", found[0][2])
        self.assertIn("메서드", found[0][1])

    def test_ending_with_negative_flagged_only_in_last_scene(self):
        negative = "무엇과 어떻게를 나눠 받으면, 대상이 늘어도 복잡해지지 않습니다."
        found = script_lint.lint(script(("hook", ["서버가 글을 지웁니다."]), ("ending", [negative])))
        self.assertEqual(len(found), 1)
        self.assertIn("부정어", found[0][2])
        self.assertEqual(script_lint.lint(script(("hook", [negative]), ("ending", ["서버가 글을 지웁니다."]))), [])

    def test_series_ending_word_overlap(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = series(tmp, {1: "레스트 API는 부탁을 받는 창구입니다.", 2: "레스트 API는 숫자로 답하는 창구입니다.",
                                3: "무상태는 요청마다 누구인지 담는 규칙입니다."}, published={1})
            (root / "x-4-shorts").mkdir()  # 대본이 없는 편은 건너뛴다
            new, old, other = (root / f"x-{n}-shorts" for n in (2, 1, 3))
            found = script_lint.lint(script_lint.load(new), new)
            self.assertEqual(len(found), 1)
            self.assertIn("'창구입니다'가 x-1 편과 같음", found[0][2])
            self.assertEqual(script_lint.notes(script_lint.load(new), new), [])
            # 이미 게시된 편은 참고(??)로만
            self.assertEqual(script_lint.lint(script_lint.load(old), old), [])
            self.assertIn("x-2 편과 같음", script_lint.notes(script_lint.load(old), old)[0][2])
            self.assertEqual(run_main(str(old))[0], 0)
            self.assertEqual(run_main(str(new / "narration" / "script.json"))[0], 1)
            self.assertEqual(script_lint.lint(script_lint.load(other), other), [])
            self.assertEqual(script_lint.lint(script_lint.load(new)), [])  # 경로 없이는 연작을 모른다

    def test_assertive_words_are_notes_only(self):
        s = script(("a", ["모든 앱은 서버에 요청을 보냅니다.", "서버는 항상 이미지를 보냅니다."]))
        self.assertEqual(script_lint.lint(s), [])
        noted = reasons(script_lint.notes(s))
        self.assertEqual(len(noted), 2)  # '이미지'의 '이미'는 아니다
        self.assertIn("'모든'", noted[0])
        self.assertIn("'항상'", noted[1])

    def test_two_noun_name_is_not_a_repeat(self):
        says = ["취소 버튼에서 보입니다.", "취소 버튼이 있습니다.", "취소 버튼을 띄웁니다.", "취소 버튼을 누릅니다."]
        self.assertEqual(script_lint.lint(script(("a", says))), [])

    def test_text_mode_checks_lines_only(self):
        found, noted = script_lint.lint_text(["고칠까 다시 보낼까", "모든 요청에 풋이라고 적습니다."])
        self.assertEqual([(scene, "종결어미" in why) for scene, _, why in found], [("문장1", True)])
        self.assertEqual([scene for scene, _, _ in noted], ["문장2"])
        repeated = ["보내는 방법은 둘입니다.", "보내는 방법을 고릅니다.", "보내는 방법으로 보냅니다.", "보내는 방법입니다."]
        self.assertEqual(script_lint.lint_text(repeated), ([], []))
        self.assertEqual(run_main("--text", *repeated), (0, "OK\n"))
        code, out = run_main("--text", "웹도 같습니다.", "서버가 지웁니다.")
        self.assertEqual(code, 1)
        self.assertTrue(out.startswith("!! 문장1 "), out)
        self.assertEqual(run_main("--text")[0], 2)

    def test_long_sentence_flagged(self):
        say = "가" * (script_lint.MAX_SAY_LEN + 1)
        found = script_lint.lint(script(("a", [say])))
        self.assertTrue(any("상한" in r for r in reasons(found)))
        self.assertEqual(script_lint.lint(script(("a", ["가" * (script_lint.MAX_SAY_LEN - 1) + "다"]))), [])

    def test_repeated_phrase_flagged_with_josa_ignored(self):
        says = ["보내는 방법은 둘입니다.", "보내는 방법을 고릅니다.", "보내는 방법으로 보냅니다.", "보내는 방법입니다."]
        found = script_lint.lint(script(("a", says)))
        self.assertEqual(len(found), 1)
        self.assertIn("보내는 방법", found[0][1])
        self.assertIn("4번", found[0][2])
        self.assertEqual(script_lint.lint(script(("a", says[:3]))), [])

    def test_colloquial_outside_quotes_only(self):
        found = script_lint.lint(script(("a", ["세트를 통째로 삽니다."])))
        self.assertTrue(any("구어체" in r for r in reasons(found)))
        self.assertEqual(script_lint.lint(script(("a", ["손님이 '그거 통째로 주세요'라고 합니다."]))), [])
        self.assertEqual(script_lint.lint(script(("a", ["끊어 읽어 명령이 안 되게 합니다."]))), [])

    def test_main_exit_code_and_output(self):
        with tempfile.TemporaryDirectory() as tmp:
            video = Path(tmp) / "x-shorts"
            (video / "narration").mkdir(parents=True)
            path = video / "narration" / "script.json"
            path.write_text(json.dumps(script(("hook", ["서버에 남습니다."]))), encoding="utf-8")
            self.assertEqual(script_lint.main(["script_lint.py", str(video)]), 1)
            path.write_text(json.dumps(script(("hook", ["서버가 지웁니다."]))), encoding="utf-8")
            self.assertEqual(script_lint.main(["script_lint.py", str(video)]), 0)
            self.assertEqual(script_lint.main(["script_lint.py", str(path)]), 0)

    def test_notes_only_prints_question_marks_and_exits_zero(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "script.json"
            path.write_text(json.dumps(script(("hook", ["모든 서버가 글을 지웁니다."]))), encoding="utf-8")
            code, out = run_main(str(path))
            self.assertEqual(code, 0)
            self.assertTrue(out.startswith("?? hook "), out)
            self.assertNotIn("!!", out)
            self.assertNotIn("OK", out)
            path.write_text(json.dumps(script(("hook", ["모든 서버에 남습니다."]))), encoding="utf-8")
            code, out = run_main(str(path))
            self.assertEqual(code, 1)
            self.assertEqual([line[:2] for line in out.splitlines()], ["!!", "??"])


@unittest.skipUnless((ROOT / "restapi-2-shorts").is_dir(), "작업 폴더 대본 없음")
class RealScriptsTest(unittest.TestCase):
    def test_restapi2_v9_caught_by_repeated_phrase(self):
        found = script_lint.lint(script_lint.load(ROOT / "restapi-2-shorts/narration/script.v9.json"))
        self.assertTrue(any("보내는 방법" in part and "반복" in why for _, part, why in found))

    def test_published_scripts_mostly_pass(self):
        for name in PUBLISHED:
            found = script_lint.lint(script_lint.load(ROOT / f"{name}-shorts"))
            if name not in FLAGGED_BY_LATER_RULES:
                self.assertEqual(found, [], name)
                continue
            words = FLAGGED_BY_LATER_RULES[name]
            for _, _, why in found:
                self.assertTrue(any(w in why for w in words), f"{name}: {why}")

    def test_approved_nine_scripts(self):
        for name, words in APPROVED.items():
            video = ROOT / f"{name}-shorts"
            if not (video / "narration" / "script.json").is_file():
                continue
            found = reasons(script_lint.lint(script_lint.load(video), video))
            self.assertEqual(len(found), len(words), f"{name}: {found}")
            for word, why in zip(words, found):
                self.assertIn(word, why, name)


if __name__ == "__main__":
    unittest.main()
