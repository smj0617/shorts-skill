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


def write_judgement(video, name, verdict, heads=(), flows=()):
    """<저장소>/.scratch/<영상>/judge/<이름>.md를 script-judge.md 출력 형식으로 쓴다."""
    folder = Path(video).parent / ".scratch" / Path(video).name / "judge"
    folder.mkdir(parents=True, exist_ok=True)
    lines = ["[hook] 통과 | 서버가 글을 지웁니다."]
    lines += [f"[fix] 퇴짜 | {head} — 한 문장에 사실 둘" for head in heads]
    lines += [f"흐름 퇴짜 — {flow}" for flow in flows]
    (folder / f"{name}.md").write_text("\n".join(lines + [verdict]) + "\n", encoding="utf-8")


def rejected(count, start=0):
    return [f"퇴짜 {i}번 문장은 설정에 한 줄씩 적습" for i in range(start, start + count)]


def judged_video(tmp, files):
    """깨끗한 대본의 <tmp>/x-shorts와 판정 파일들. files: {파일 이름: (판정, 퇴짜 문장 머리들)}"""
    video = Path(tmp) / "x-shorts"
    (video / "narration").mkdir(parents=True)
    (video / "narration" / "script.json").write_text(
        json.dumps(script(("hook", ["서버가 글을 지웁니다."]))), encoding="utf-8")
    for name, (verdict, heads) in files.items():
        write_judgement(video, name, verdict, heads)
    return video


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

    # spring-security-1 심사(2026-12-15)가 실제로 퇴짜 놓은 문장들.
    def test_chained_condition_flagged(self):
        for say in ("로그인은 했어도 설정에서 막힌 주소면, 스프링 시큐리티는 403 오류를 돌려보냅니다.",
                    "로그인은 했어도 관리자가 아니면, 관리자 주소로 간 요청은 게이트에서 거절됩니다.",
                    "로그인했지만 관리자가 아닌 사람이 관리자 주소로 요청하면, 권한이 없다는 답이 갑니다.",
                    "로그인했어도 관리자가 아니면, 관리자 주소에서는 권한이 없다는 답을 받습니다.",
                    "그런데 개발자가 새 기능을 만들다가 로그인 검사를 빠뜨리면, 그 기능도 막힐까요?"):
            self.assertTrue(flagged(say, "긴 조건절"), say)
        found = script_lint.lint(script(("a", ["로그인은 했어도", "관리자가 아니면,", "서버는 요청을 거절합니다."])))
        self.assertEqual(len(found), 1)  # 여러 줄에 걸친 한 문장
        self.assertIn("'했어도' 뒤에 '아니면'", found[0][2])
        found, _ = script_lint.lint_text(["로그인했어도 관리자가 아니면, 서버는 요청을 거절합니다."])
        self.assertEqual([scene for scene, _, _ in found], ["문장1"])

    def test_chained_condition_lookalikes_pass(self):
        for say in ("같은 약속을 두 군데에 따로 적어 두면, 한쪽만 바뀌어도 둘이 어긋납니다.",  # openapi-typescript-1 게시
                    "그런데 개발자가 새 기능에서 로그인 검사를 빠뜨리면, 그 기능도 막힐까요?",  # 고친 뒤(spring-security-1 게시)
                    "많은 앱에서 로그인하지 않고 내 주문 내역을 누르면, 로그인 화면이 뜹니다.",
                    "인터넷은 보내면 다 도착할 것 같지만, 사실 중간에 데이터를 잃어버려도 책임지지 않습니다.",
                    "나머지는 바뀌었는지만 묻고, 그대로라는 답이면 가진 걸 씁니다.",
                    "하지만 남의 글을 내보내는 곳이 수백 개면, 한 곳쯤은 깜빡합니다.",
                    "믿을 만한 사이트 주소인데도 왜 누르면 위험할까요?",
                    "제목을 고쳐도 목록 화면 맨 위에는 고치기 전 제목이 뜹니다.",
                    "서버는 주소가 수백 개여도, 로그인 검사를 하나도 빠뜨리지 않을 수 있을까요?"):
            self.assertFalse(flagged(say, "긴 조건절"), say)

    def test_three_pairs_in_one_sentence_flagged(self):
        three = "웹으로 치면 층은 주소, 층의 직원은 그 주소의 데이터를 꺼내 주는 코드, 게이트는 코드 앞의 필터입니다."
        found = script_lint.lint(script(("name", [three])))
        self.assertEqual(len(found), 1)
        self.assertIn("짝이 3개", found[0][2])
        for say in ("웹으로 치면 방송국은 서버, 스피커는 브라우저입니다.", "택시로 치면, 반복문은 이렇게 안내합니다.",
                    "주소창에 주소를 치면, 요청은 그 사이트의 컴퓨터를 찾아갑니다."):
            self.assertEqual(script_lint.lint(script(("name", [say]))), [], say)

    def test_naming_fused_to_explanation_flagged(self):
        for say in ("이 프로그램이 서버의 출입 게이트이고, 이름은 스프링 시큐리티입니다.",
                    "요청은 코드보다 먼저 이 설정대로 검사를 받고, 개발에서는 이걸 스프링 시큐리티라고 부릅니다."):
            self.assertTrue(flagged(say, "한 문장에 사실 둘"), say)
        for say in ("개발에서는 이걸 TLS라고 부릅니다.",
                    # restapi-6 게시: 이름 문장 안의 '~고,'는 이름이 가리키는 것을 꾸민다
                    "이렇게 할 일은 할 일 칸에만 적고, 읽기 요청에는 글을 바꾸지 않는 서버의 창구를 레스트 API라고 부릅니다.",
                    "앱은 이름표를 찾지 못하고, 글쓴이 자리에 언디파인드라는 글자를 띄웁니다."):
            self.assertFalse(flagged(say, "한 문장에 사실 둘"), say)

    def test_new_topic_after_go_is_note_only(self):
        two_facts = ["권한이 없는 요청은 게이트에서 돌아가고, 그 주소의 일을 하는 코드는 실행되지 않습니다.",
                     "관리자 주소는 관리자만 들어간다고 적고, 마지막 줄에는 나머지 주소 전부를 로그인한 사람만 들어간다고 적습니다."]
        one_fact = ["요청이 코드에 닿습니다.",  # '코드'가 명사로 나온 곳
                    "검사는 위 줄에서 그 주소를 찾지 못하고, 마지막 줄 규칙을 적용하는 곳까지 내려옵니다.",  # '적용하는'은 관형형
                    "목록 화면에 띄우려고, 앱은 서버에서 글의 제목만 받아 왔습니다.",  # '~려고,'는 잇는 '~고,'가 아니다
                    "누구나 들어간다고, 설정의 첫 줄에는 적습니다."]
        s = script(("fix", two_facts + one_fact))
        self.assertFalse(any("새 주제" in why for why in reasons(script_lint.lint(s))))
        noted = [why for why in reasons(script_lint.notes(s)) if "새 주제" in why]
        self.assertEqual(len(noted), 2, noted)
        self.assertIn("'돌아가고,' 뒤에 새 주제 '코드는'", noted[0])
        self.assertIn("'적고,' 뒤에 새 주제 '줄에는'", noted[1])
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "script.json"
            path.write_text(json.dumps(script(("fix", two_facts[:1] + one_fact[:1]))), encoding="utf-8")
            code, out = run_main(str(path))
            self.assertEqual(code, 0)
            self.assertTrue(out.startswith("?? fix "), out)

    def test_absolute_negation_is_note_only(self):
        s = script(("a", ["검사를 하나도 빠뜨리지 않으려고 규칙을 한곳에 모읍니다."]))
        self.assertEqual(script_lint.lint(s), [])
        self.assertIn("'하나도'", reasons(script_lint.notes(s))[0])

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


class JudgeRoundsTest(unittest.TestCase):
    def test_no_judge_folder_prints_nothing_more(self):
        with tempfile.TemporaryDirectory() as tmp:
            video = judged_video(tmp, {})
            self.assertEqual(run_main(str(video)), (0, "OK\n"))
            (Path(tmp) / ".scratch" / "x-shorts" / "judge").mkdir(parents=True)  # 빈 폴더도 마찬가지
            self.assertEqual(run_main(str(video)), (0, "OK\n"))

    def test_summary_line_counts_rounds_of_latest_version(self):
        with tempfile.TemporaryDirectory() as tmp:
            video = judged_video(tmp, {
                "v1-r1a": ("FAIL", rejected(2)), "v1-r1b": ("FAIL", rejected(3)),  # 지난 판은 세지 않는다
                "v2-r1a": ("FAIL", rejected(5)), "v2-r1b": ("FAIL", rejected(6, start=3)),  # 3·4번이 겹쳐 9건
                "v2-r2": ("FAIL", rejected(4)), "v2-r3a": ("PASS", [])})
            code, out = run_main(str(video))
            self.assertEqual(code, 0)
            self.assertEqual(out, "OK\n심사: v2 — r1 FAIL 9건, r2 FAIL 4건, r3 PASS\n")
            # script.json 경로로 부르면(make_tts.py의 녹음 전 검사) 심사 줄을 내지 않는다
            self.assertEqual(run_main(str(video / "narration" / "script.json")), (0, "OK\n"))

    def test_round_fails_when_one_of_two_judges_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            video = judged_video(tmp, {"v1-r1a": ("PASS", []), "v1-r1b": ("FAIL", rejected(2))})
            self.assertEqual(run_main(str(video)), (0, "OK\n심사: v1 — r1 FAIL 2건\n"))
            self.assertEqual(script_lint.judge_rounds(video), (1, [(1, "FAIL", 2)]))

    def test_same_sentence_from_two_judges_counts_once_and_flow_rejects_count(self):
        with tempfile.TemporaryDirectory() as tmp:
            video = judged_video(tmp, {"v1-r1a": ("FAIL", ["로그인했어도 관리자가 아니면, 관리자 주소"])})
            # 다른 심사는 같은 문장을 더 짧게 자르고 띄어쓰기도 다르게 옮겼다
            write_judgement(video, "v1-r1b", "FAIL", ["로그인했어도 관리자가  아니면, 관리"], flows=["짝짓기 박자가 빠짐"])
            self.assertEqual(script_lint.judge_rounds(video), (1, [(1, "FAIL", 2)]))

    def test_file_without_verdict_line(self):
        with tempfile.TemporaryDirectory() as tmp:
            video = judged_video(tmp, {"v1-r1a": ("판정을 적지 않음", rejected(1)), "v1-r2": ("```\nFAIL\n```", rejected(1))})
            self.assertEqual(run_main(str(video)), (0, "OK\n심사: v1 — r1 판정 없음 1건, r2 FAIL 1건\n"))

    def test_three_fails_without_fewer_rejects_is_flagged(self):
        with tempfile.TemporaryDirectory() as tmp:
            video = judged_video(tmp, {"v2-r1a": ("FAIL", rejected(3)), "v2-r1b": ("FAIL", rejected(2, start=3)),
                                       "v2-r2": ("FAIL", rejected(3)), "v2-r3": ("FAIL", rejected(3, start=7))})
            # 퇴짜가 줄지 않아도 r3의 셋은 모두 새 자리라 막지 않는다
            self.assertEqual(run_main(str(video)), (0, "OK\n심사: v2 — r1 FAIL 5건, r2 FAIL 3건, r3 FAIL 3건\n"))
            write_judgement(video, "v2-r3", "FAIL", rejected(2, start=7) + rejected(1, start=4))  # 4번은 r1에 걸렸던 자리
            code, out = run_main(str(video))
            self.assertEqual(code, 1)
            self.assertEqual(out.splitlines(), [
                "심사: v2 — r1 FAIL 5건, r2 FAIL 3건, r3 FAIL 3건",
                "!! 심사 FAIL 3회(v2), 퇴짜가 줄지 않고(3건 → 3건) 같은 자리가 다시 걸린다([fix] 퇴짜4번문장은설정에한줄) — "
                "한 문장씩 더 고치지 말고 뼈대(필요 장면·순서)부터 다시 짠다. 다시 짰으면 --new-skeleton"])

    def test_fewer_rejects_two_fails_or_final_pass_is_not_flagged(self):
        cases = {"줄고 있다": {"v1-r1a": 5, "v1-r2": 4, "v1-r3": 2},
                 "FAIL 두 번": {"v1-r1a": 2, "v1-r2": 4},
                 "PASS로 끝났다": {"v1-r1a": 2, "v1-r2": 4, "v1-r3": 4, "v1-r4": 0}}
        for name, counts in cases.items():
            with tempfile.TemporaryDirectory() as tmp:
                video = judged_video(tmp, {f: ("FAIL" if n else "PASS", rejected(n)) for f, n in counts.items()})
                code, out = run_main(str(video))
                self.assertEqual(code, 0, name)
                self.assertNotIn("!!", out, name)
                self.assertTrue(out.startswith("OK\n심사: v1 — r1 FAIL "), name)

    def test_new_skeleton_raises_version_and_clears_flag(self):
        with tempfile.TemporaryDirectory() as tmp:
            video = judged_video(tmp, {"v2-r1a": ("FAIL", rejected(2)), "v2-r2": ("FAIL", rejected(2)),
                                       "v2-r3": ("FAIL", rejected(4))})
            self.assertEqual(run_main(str(video))[0], 1)
            code, out = run_main(str(video), "--new-skeleton", "필요 장면을 로그인 화면으로 바꿈")
            self.assertEqual(code, 0)
            self.assertIn("v3-skeleton.md", out)
            marker = Path(tmp) / ".scratch" / "x-shorts" / "judge" / "v3-skeleton.md"
            self.assertEqual(marker.read_text(encoding="utf-8"), "필요 장면을 로그인 화면으로 바꿈\n")
            code, out = run_main(str(video))
            self.assertEqual(code, 0)
            self.assertNotIn("!!", out)
            self.assertTrue(out.startswith("OK\n심사: v3 — 회차 없음"), out)
            # 회차가 없는 판에서 다시 부르면 판 번호를 더 올리지 않는다
            self.assertEqual(run_main(str(video), "--new-skeleton")[0], 0)
            self.assertFalse(marker.with_name("v4-skeleton.md").exists())
            write_judgement(video, "v3-r1a", "FAIL", rejected(1))
            self.assertEqual(run_main(str(video)), (0, "OK\n심사: v3 — r1 FAIL 1건\n"))

    def test_new_skeleton_needs_video_folder(self):
        with tempfile.TemporaryDirectory() as tmp:
            video = judged_video(tmp, {})
            self.assertEqual(run_main(str(video / "narration" / "script.json"), "--new-skeleton")[0], 2)
            self.assertEqual(run_main("--new-skeleton")[0], 2)
            self.assertEqual(run_main(str(video), "--new-skeleton")[0], 0)  # 판정이 없으면 v1부터
            self.assertTrue((Path(tmp) / ".scratch" / "x-shorts" / "judge" / "v1-skeleton.md").is_file())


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

    def test_new_sentence_rules_do_not_flag_published(self):
        """새 `!!` 규칙(긴 조건절, 짝 셋, 설명에 붙인 이름)은 게시된 대본 어디에도 걸리지 않는다."""
        checked = 0
        for video in sorted(ROOT.glob("*-shorts")):
            if not script_lint._published(video) or not (video / "narration" / "script.json").is_file():
                continue
            checked += 1
            lines = list(script_lint.lines_of(script_lint.load(video)))
            self.assertEqual(script_lint.check_sentences(lines), [], video.name)
        self.assertGreaterEqual(checked, 9)

    def test_rejected_spring_security_versions_caught(self):
        scratch = ROOT / ".scratch" / "spring-security-1-shorts"
        cases = {"script-v15-gate.json": "짝이 3개", "script-v19-s5-judge7-fail.json": "긴 조건절"}
        for name, word in cases.items():
            if (scratch / name).is_file():
                found = reasons(script_lint.lint(script_lint.load(scratch / name)))
                self.assertTrue(any(word in why for why in found), f"{name}: {found}")


if __name__ == "__main__":
    unittest.main()
