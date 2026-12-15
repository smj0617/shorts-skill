"""추세 숫자 세기(review_counts.py) 테스트.

    cd .claude/skills/shorts/scripts && python -m unittest test_review_counts -v
"""
import json
import tempfile
import unittest
from pathlib import Path

import review_counts as rc

PUBLISHED = """# 게시 목록

| 날짜 | 주제 | 남길 문장 | 길이 | 곡 | 영상 주소 | 비고 |
|---|---|---|---|---|---|---|
| 2026-12-01 | 딴 영상 | x | 0:40 | y | https://www.youtube.com/shorts/OTHER000 |  |
| 2026-12-08 | 데모 | x | 1:17 | y | https://www.youtube.com/shorts/DEMO1234 |  |
"""

NEW_FORM = """Stage: 10. 게시 완료

## 기획안

### 예상 길이
나레이션 67.9초 + 엔딩 3초 = 약 71초.

## 의견 목록

- 2026-12-07 대본판 1판 의견: (1) 훅 (2) 길이
- 2026-12-07 대본 확인: 8판
- 2026-12-07 러프판 1차 의견(고르지 않음): "네모는 피해서 만들자" → 새로 그림
- 2026-12-08 러프판 2차 의견: "좀 더 손봤으면" → 답만 함
- 2026-12-08 기획안 승인: 러프 3차에서 "5a로" → 대본 8판, 러프 3차(1차 1~3, 2차 4~6), 곡 후보 1번 냄
- 2026-12-08 녹음 승인: "이대로"(대본 8판). 곡은 "보관함에서 받아"
- 2026-12-08 곡 구간 1안(이음매 WARN) 의견: "바뀐다는 느낌이 들면 안 돼" → 다시 짬
- 2026-12-08 곡 구간 2안(이음매 WARN) 의견: "바뀌는 지점이 없어야 해" → 한 덩어리로 바꿔 보임
- 2026-12-08 곡 구간 승인: "이대로 승인"
- 2026-12-08 미리보기 1차 의견: (1) 0:13 서버가 갑자기 움직임 → 자연스럽게 (2) 0:26 같은 문제 (3) 0:55 그림이 겹쳐 보여 지저분
- 2026-12-08 미리보기 1차 추가 의견: 1:06 자막이 사라짐(엔딩 종이가 덮음) → 다 보이게
- 2026-12-08 미리보기 다 봄: "다 봤어"

## Comments
- 2026-12-08 게시(공개): https://www.youtube.com/shorts/DEMO1234
"""

OLD_FORM = """Stage: 10. 게시 완료

## 기획안

**예상 길이**: 나레이션 83.0초 + 엔딩 3초 = 약 86초.

## 의견 목록

- 2026-11-21 대본판 1판 의견: (1) 필요 장면 다시 (2) 곡은 악기만 나오는 클래식으로 다시 (3) 훅
- 2026-11-23 대본판 2판 의견: (1) 곡은 (가) 바그너로 확정 (2) 대본 다시 봄
- 2026-11-24 3판 의견: 훅은 좋음
- 2026-11-24 기획안 승인("녹음하자"): 대본 18문장 그대로 녹음
- 2026-11-24 곡 3판(판 수 한도: 까닭): 후보 1 확정 — 한 구간
- 2026-11-24 러프판 1차(M1에서): 러프 3안 시트 보임

## Comments
- 2026-11-28 사용자(미리보기): "20초에 크레파스가 허공 위에 떠 있는 거 고치자" → 상자 안으로
- 2026-11-28 사용자(미리보기): "8번부터 그려지자, 왼쪽에서 오른쪽으로 가게끔" → 순서 뒤집음
- 2026-11-28 사용자(미리보기): 0:10 그림 없는 구간은 "그대로 두자" → 바꾸지 않음
- 2026-11-28 사용자(미리보기): "브금 바꾸고 이 브금은 다신 쓰지마" → 훅으로
- 2026-11-28 사용자(미리보기): 크롬 로고를 그려서 표현
"""

# cookie-1 꼴: 승인 뒤 녹음 문턱에서 대본 판이 더 가고, 곡 구간은 숫자쌍, 미리보기 의견은 'M4 사용자' 머리
M4_FORM = """Stage: 10. 게시 완료

## 기획안

### 예상 길이
나레이션 88.0초 + 엔딩 3초 = 약 91초.

## 의견 목록

- 2026-12-09 대본 확인: 1판 (남길 문장 확정)
- 2026-12-09 러프판 1차 답: "러프 1인데 하얀색으로" → 러프 1 고름
- 2026-12-09 승인: 기획안 2판 (러프 1차, 곡 1번)
- 2026-12-09 S6 녹음 문턱 답: "대본은 쿠키 얘기가 너무 안 나와" → 대본 2판: 이름 붙이기를 앞으로
- 2026-12-09 대본 3판: 대역 심사 2판 FAIL → 통일. 3판 PASS, 93.6초
- 2026-12-09 녹음 문턱 답(3판): "엣지 부분은 빼자" → edge 장면 뺌 (4판)
- 2026-12-09 녹음 문턱(4판, 대역 심사 PASS, 73.1초): "녹음하자" → 곡 구간 64.8~140.8초로 옮기는 건 녹음 뒤 미리 듣기로 묻기로
- 2026-12-09 녹음 완료: 4판, 곡 구간 64.8~140.8초 미리 듣기 만들어 승인 묻는 중
- 2026-12-09 곡 구간 64.8~140.8초 미리 듣기 → "응" 승인. 영상 76.0초
- 2026-12-09 M4 사용자: 1:12에 그림과 자막이 다 끝나기 전에 화면(로고)으로 넘어감 → 고치자
- 2026-12-09 M4 사용자 결정: 1:12 로고 문제는 1번 — 곡 끝 140.8→141.6
- 2026-12-09 M4 사용자: 0:05 hook 쿠키 "눈이 아예 없는데?" → 원인: 깜빡임이 눈 획에 걸림
- 2026-12-09 M4 사용자 결정: hook 얼굴 눈 밑 물방울은 1번 — 뺌
- 2026-12-09 M4 사용자: 미리보기 다 봄 → `/shorts complete`

## Comments
- 2026-12-09 게시(공개): https://www.youtube.com/shorts/DEMO1234
"""


class ReviewCountsTest(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.TemporaryDirectory()
        self.root = Path(self.d.name)
        (self.root / "published.md").write_text(PUBLISHED, encoding="utf-8")

    def tearDown(self):
        self.d.cleanup()

    def spec(self, text, name="demo-shorts", ledger=None):
        p = self.root / ".scratch" / name / "spec.md"
        p.parent.mkdir(parents=True)
        p.write_text(text, encoding="utf-8")
        if ledger is not None:
            (p.parent / "pace.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in ledger),
                                                encoding="utf-8")

    def test_name_with_or_without_shorts_suffix(self):
        self.assertEqual(rc.video_dir("restapi-1"), "restapi-1-shorts")
        self.assertEqual(rc.video_dir("restapi-1-shorts"), "restapi-1-shorts")
        self.assertEqual(rc.short("restapi-1-shorts"), "restapi-1")

    def test_new_form_counts_every_column(self):
        self.spec(NEW_FORM, ledger=[
            {"t": 0, "ev": "start", "step": "대본", "kind": "기획", "stage": 1},
            {"t": 600, "ev": "end", "step": "대본", "note": ""},
            {"t": 700, "ev": "start", "step": "렌더", "kind": "렌더", "stage": 7},
            {"t": 1246, "ev": "end", "step": "렌더", "note": ""}])
        res = rc.count("demo", self.root)
        self.assertEqual(res["row"], "| demo | 대본 8판, 러프판 3차 | 3차 | 1곡, 구간 3안 | 4개 | 4 | 1:11 → 1:17 | 장부 19.1분 |")
        self.assertEqual(res["uncounted"], [])
        ev = "\n".join(res["evidence"])
        self.assertIn("대본 확인 8판(L", ev)
        self.assertIn("의견 줄 + 뒤 구간 승인", ev)
        self.assertIn("요청('피해서')", ev)          # 러프 의견은 요청이라 문제로 안 셈

    def test_old_form_marks_guesses_and_reads_comments(self):
        self.spec(OLD_FORM, ledger=[])
        (self.root / "demo-shorts").mkdir()
        (self.root / "demo-shorts" / "publish-state.json").write_text(json.dumps({"video_id": "DEMO1234"}), encoding="utf-8")
        res = rc.count("demo-shorts", self.root)
        c = res["cells"]
        self.assertEqual(c["기획안"], "대본 3판(어림)")        # 러프판은 승인 뒤라 안 붙음
        self.assertEqual(c["러프"], "1차(어림)")
        self.assertEqual(c["곡"], "3곡, 구간 3안")             # 클래식으로 다시 + 브금 바꾸고, 곡 3판
        self.assertEqual(c["미리보기 의견"], "5개")
        self.assertEqual(c["사용자가 먼저 잡은 문제"], "2")    # 떠 있 + 쓰지마
        self.assertEqual(c["예상 → 실제 길이"], "1:26 → 1:17")
        unk = "\n".join(res["uncounted"])
        self.assertIn("8번부터 그려지자", unk)                # 문제인지 요청인지 낱말이 없다
        self.assertNotIn("그대로 두자", unk)
        self.assertIn("요청('그려서 표현')", "\n".join(res["evidence"]))

    def test_missing_things_become_uncounted_lines_not_guesses(self):
        self.spec("Stage: 9\n\n## 의견 목록\n\n- 2026-12-01 사용자: 아무 말\n")
        res = rc.count("demo", self.root)
        self.assertEqual(res["row"], "| demo | ? | ? | 1곡(구간 안 ?) | 0개 | 0 | ? → ? | ? |")
        unk = "\n".join(res["uncounted"])
        for word in ("기획안:", "러프:", "곡 구간:", "미리보기 의견:", "예상 길이:", "실제 길이:", "장부가 없다"):
            self.assertIn(word, unk)

    def test_disagreeing_approval_lines_are_flagged(self):
        self.spec("## 의견 목록\n\n- 2026-12-01 대본 확인: 3판\n- 2026-12-02 기획안 승인: 대본 4판, 러프 1차\n")
        res = rc.count("demo", self.root)
        self.assertEqual(res["cells"]["기획안"], "대본 4판, 러프판 1차")
        self.assertTrue(any("판 수가 다르다" in u for u in res["uncounted"]))

    def test_m4_form_counts_later_drafts_span_pairs_and_m4_opinions(self):
        self.spec(M4_FORM, ledger=[])
        res = rc.count("demo", self.root)
        c = res["cells"]
        self.assertEqual(c["기획안"], "대본 4판, 러프판 1차")       # 확인 1·승인 2보다 녹음 문턱의 4판
        self.assertEqual(c["곡"], "1곡, 구간 1안")                  # 같은 64.8~140.8초 반복은 하나
        self.assertEqual(c["미리보기 의견"], "2개(결정 2)")         # '다 봄' 줄은 의견 아님
        self.assertEqual(c["사용자가 먼저 잡은 문제"], "2")        # 결정 줄은 안 셈
        self.assertEqual(res["uncounted"], [])
        ev = "\n".join(res["evidence"])
        self.assertIn("64.8~140.8초", ev)
        self.assertIn("미리보기 의견에서 뺀 줄", ev)

    def test_two_span_pairs_count_as_two(self):
        self.spec("## 의견 목록\n\n- 2026-12-01 곡 구간 10.0~80.0초 미리 듣기 → 다시\n"
                  "- 2026-12-01 곡 구간 20.5~90.5초 미리 듣기 → \"응\" 승인\n"
                  "- 2026-12-01 곡 구간 20.5~90.5초 승인 다시 적음\n")
        self.assertEqual(rc.count("demo", self.root)["cells"]["곡"], "1곡, 구간 2안")

    def test_open_ledger_step_is_flagged(self):
        self.spec(NEW_FORM, ledger=[{"t": 0, "ev": "start", "step": "끝 안 적은 일", "kind": "기획", "stage": 1}])
        self.assertTrue(any("끝 표시 없는 일" in u for u in rc.count("demo", self.root)["uncounted"]))

    def test_head_ignores_colon_inside_parentheses_and_items_split_in_order(self):
        self.assertEqual(rc.head_of("곡 3판(판 수 한도: 까닭): 후보 1")[0], "곡 3판(판 수 한도: 까닭)")
        self.assertEqual(rc.items_of("(1) 가 (2) 나 (9) 다"), ["가", "나 (9) 다"])
        self.assertEqual(rc.items_of("항목 없음"), ["항목 없음"])

    def test_no_spec_or_no_opinion_section_raises(self):
        with self.assertRaises(rc.CountError):
            rc.count("nothing", self.root)
        self.spec("## 기획안\n")
        with self.assertRaises(rc.CountError):
            rc.count("demo", self.root)

    def test_cli_prints_row_evidence_and_uncounted(self):
        import contextlib
        import io
        self.spec(NEW_FORM)
        old = rc.ROOT
        rc.ROOT = self.root
        buf = io.StringIO()
        try:
            with contextlib.redirect_stdout(buf):
                rc.main(["demo"])
        finally:
            rc.ROOT = old
        out = buf.getvalue()
        self.assertTrue(out.startswith("| demo | 대본 8판"))
        self.assertIn("센 근거:", out)
        self.assertIn("세지 못한 줄:", out)
        with self.assertRaises(SystemExit):
            rc.main([])


if __name__ == "__main__":
    unittest.main()
