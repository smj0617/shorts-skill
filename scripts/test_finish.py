"""finish.py 테스트: tmp_path 에 가짜 프로젝트 루트와 영상 폴더를 만든다. 곡 목록과 storyboard.py add 는 가짜로 넣는다."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import finish  # noqa: E402

NAME = "demo-1-shorts"
VID = "WhuJFr8x4Ds"
SONG_FILE = "Song - X.mp3"


class FakeSongs:
    def __init__(self):
        self.entries = [{"file": SONG_FILE, "title": "Song", "uses": []}]
        self.calls = []

    def load(self):
        return json.loads(json.dumps(self.entries))

    def add_use(self, title, video, start, end):
        self.calls.append((title, video, start, end))
        next(e for e in self.entries if e["title"] == title)["uses"].append(
            {"video": video, "start": float(start), "end": float(end)})


class FakeAdd:
    """storyboard.py add 대신: 모음 폴더에 dict(desc, seed=seed)를 적는다(진짜 add 와 같은 결과 파일)."""
    def __init__(self, library):
        self.library = library
        self.calls = []

    def __call__(self, root, path, seed):
        self.calls.append((Path(path).name, seed))
        desc = json.loads(Path(path).read_text(encoding="utf-8"))
        self.library.mkdir(parents=True, exist_ok=True)
        (self.library / (desc["id"] + ".json")).write_text(json.dumps(dict(desc, seed=seed)), encoding="utf-8")


def write(path, text, binary=False):
    path.parent.mkdir(parents=True, exist_ok=True)
    if binary:
        path.write_bytes(text)
    else:
        path.write_text(text, encoding="utf-8")
    return path


def doodle(video, name, seed=None):
    d = {"id": name, "strokes": []}
    if seed is not None:
        d["seed"] = seed
    write(video / "doodles" / f"{name}.json", json.dumps(d))


@pytest.fixture
def proj(tmp_path):
    root = tmp_path
    v = root / NAME
    write(v / "renders" / "final.mp4", b"\x00mp4data\x01", binary=True)
    write(v / "publish-state.json", json.dumps({"release": "now", "video_id": VID, "thumbnail_done": True,
                                                "released": "public"}))
    write(v / "video.json", json.dumps({"music": {"src": f"../music/{SONG_FILE}", "cuts": [[64.8, 141.6, 1.0]]}}))
    write(root / ".scratch" / NAME / "spec.md", "# 명세\n\n## Comments\n- 2026-12-01 예전 줄\n")
    write(root / ".scratch" / NAME / "candidates.md", "후보\n")
    write(v / "storyboard" / "storyboard.json", json.dumps({"seed": 7, "scenes": [{"doodle": "hero_card"}]}))
    write(v / "compositions" / "scene.html", '<img data-doodle="page_login">')
    write(v / "thumbnail" / "make_thumbnail.py", 'NAME = "hero_thumb"\n')
    write(v / "thumbnail" / "drafts" / "rough_a.py", 'X = "unused_rough"\n')   # drafts 안의 언급은 안 쓰인 것
    write(v / "index.html", "<div>label_cookie</div>")
    doodle(v, "hero_card")
    doodle(v, "page_login", seed=3)
    doodle(v, "hero_thumb")
    doodle(v, "label_cookie")
    doodle(v, "unused_rough")
    doodle(v, "hero")            # hero_card 의 앞부분일 뿐: 안 쓰인 것
    drafts = v / "thumbnail" / "drafts"
    for n in ("rough-1.json", "rough-1.png", "rough-12.json", "rough-12.png"):
        write(drafts / n, b"x", binary=True)
    for n in ("rough-1.py", "rough-1-faces.png", "rough-a.png", "rough-1.json.bak", "thumb_roughs.png", "x-rough-1.png"):
        write(drafts / n, b"keep", binary=True)
    write(v / "storyboard" / "thumb_roughs.png", b"keep", binary=True)
    songs = FakeSongs()
    library = root / "doodles" / "library"
    return {"root": root, "video": v, "songs": songs, "add": FakeAdd(library), "library": library}


def run(p, **kw):
    args = dict(songs_mod=p["songs"], add=p["add"], library=p["library"], today="2026-12-09")
    args.update(kw)
    return list(finish.finish(p["video"], p["root"], **args))


def spec_text(p):
    return (p["root"] / ".scratch" / NAME / "spec.md").read_text(encoding="utf-8")


def test_first_run_does_everything(proj):
    out = run(proj)
    root, v = proj["root"], proj["video"]
    assert (root / f"{NAME}.mp4").read_bytes() == b"\x00mp4data\x01"
    assert spec_text(proj) == (
        "# 명세\n\n## Comments\n"
        f"- 2026-12-09 게시(공개): https://www.youtube.com/shorts/{VID} / Studio: https://studio.youtube.com/video/{VID}/edit\n"
        "- 2026-12-01 예전 줄\n")
    assert proj["songs"].calls == [("Song", NAME, 64.8, 141.6)]
    assert sorted(proj["add"].calls) == [("hero_card.json", 7), ("hero_thumb.json", 7),
                                         ("label_cookie.json", 7), ("page_login.json", 3)]
    assert "4 낙서: 뺌(안 쓰임): unused_rough" in out
    assert "4 낙서: 뺌(안 쓰임): hero" in out
    assert not (root / ".scratch" / NAME / "candidates.md").exists()
    assert out[0].startswith("1 mp4: 복사함")


def test_cleanup_deletes_only_exact_rough_files(proj):
    run(proj)
    drafts = proj["video"] / "thumbnail" / "drafts"
    assert sorted(p.name for p in drafts.iterdir()) == sorted(
        ["rough_a.py", "rough-1.py", "rough-1-faces.png", "rough-a.png", "rough-1.json.bak", "thumb_roughs.png",
         "x-rough-1.png"])
    assert (proj["video"] / "storyboard" / "thumb_roughs.png").exists()
    assert (proj["root"] / ".scratch" / NAME / "spec.md").exists()


def test_rough_pattern():
    ok = ["rough-1.json", "rough-1.png", "rough-123.png"]
    bad = ["rough-1.py", "rough-1-faces.png", "rough-.png", "rough-a.json", "thumb_roughs.png", "rough-1.PNG",
           "rough-1.json.bak", "xrough-1.png", "rough-1.png.py"]
    assert all(finish.ROUGH.match(n) for n in ok)
    assert not any(finish.ROUGH.match(n) for n in bad)


def test_second_run_skips_everything(proj):
    run(proj)
    before = spec_text(proj)
    proj["add"].calls.clear()
    proj["songs"].calls.clear()
    out = run(proj, today="2026-12-10")
    assert spec_text(proj) == before
    assert proj["songs"].calls == []
    assert proj["add"].calls == []
    changed = [line for line in out if "건너뜀" not in line and "뺌(안 쓰임)" not in line]
    assert changed == []


def test_mp4_recopied_when_different(proj):
    write(proj["root"] / f"{NAME}.mp4", b"old", binary=True)
    out = run(proj)
    assert (proj["root"] / f"{NAME}.mp4").read_bytes() == b"\x00mp4data\x01"
    assert out[0].startswith("1 mp4: 복사함")


def test_scheduled_label(proj):
    write(proj["video"] / "publish-state.json",
          json.dumps({"release": "2026-12-10", "video_id": VID, "released": "2026-12-10T18:00:00+09:00"}))
    run(proj)
    assert f"- 2026-12-09 게시(예약 2026-12-10 18:00): https://www.youtube.com/shorts/{VID}" in spec_text(proj)


def test_missing_video_id_fails_before_changes(proj):
    write(proj["video"] / "publish-state.json", json.dumps({"release": "now"}))
    with pytest.raises(finish.FinishError, match="video_id"):
        run(proj)
    assert not (proj["root"] / f"{NAME}.mp4").exists()
    assert (proj["root"] / ".scratch" / NAME / "candidates.md").exists()


def test_not_released_fails(proj):
    write(proj["video"] / "publish-state.json", json.dumps({"video_id": VID}))
    with pytest.raises(finish.FinishError, match="released"):
        run(proj)


def test_main_exit_code_on_missing_video_id(proj, monkeypatch, capsys):
    write(proj["video"] / "publish-state.json", json.dumps({}))
    monkeypatch.setattr(finish, "ROOT", proj["root"])
    assert finish.main([str(proj["video"])]) == 1
    assert "video_id" in capsys.readouterr().err


def test_doodle_without_any_seed_fails(proj):
    write(proj["video"] / "storyboard" / "storyboard.json", json.dumps({"scenes": [{"doodle": "hero_card"}]}))
    with pytest.raises(finish.FinishError, match="씨앗"):
        run(proj)


def test_changed_doodle_is_readded(proj):
    run(proj)
    proj["add"].calls.clear()
    doodle(proj["video"], "hero_card", seed=9)
    out = run(proj)
    assert proj["add"].calls == [("hero_card.json", 9)]
    assert "4 낙서: 모음에 넣음 hero_card (씨앗 9)" in out
