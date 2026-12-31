"""Protect the reviewed releases and local navigation of the presenter index."""
from base64 import b64encode
from hashlib import sha256
from pathlib import Path
import re
import runpy
from types import SimpleNamespace
from unicodedata import normalize
from urllib.parse import unquote

import pytest


@pytest.fixture
def hub(tmp_path, monkeypatch):
    script = Path(__file__).resolve().parents[2] / "scripts/build_faculty_start.py"
    mod = SimpleNamespace(**runpy.run_path(str(script)))
    root = tmp_path.resolve() / "교수자 시연"
    folder = root / mod.FIRST_CLASS
    for base, files in ((root / mod.PRESENTER, mod.MAC), (folder, mod.LESSON), (folder / mod.EDITION, mod.INSTITUTION),
                        (folder / mod.COMPARE, mod.INSPECTION), (folder / mod.COHORT, mod.CURRENT),
                        (folder / mod.READINESS, mod.TOOLS), (folder / mod.RECEIVING, mod.VERIFIERS),
                        (folder / mod.STUDIO, mod.SERVER_FILES), (folder / mod.TEACHING, mod.TEACHING_FILES)):
        for name in files:
            file = base / name
            file.parent.mkdir(parents=True, exist_ok=True)
            data = (name + ' id="check" id="mac" id="p1" id="p11" id="grant" id="institution"'
                    ' id="student" id="instructor"').encode()
            file.write_bytes(data)
            monkeypatch.setitem(files, name, sha256(data).hexdigest())
    return mod, root, folder / "START.html"


def test_local_index_connects_only_the_approved_materials(hub):
    mod, root, target = hub
    assert mod.build(root) == target == mod.build(root, check=True)
    html = target.read_text(encoding="utf8")
    assert "<script" not in html and "@@" not in html and "R10.49.21" not in html
    style, = re.findall(r"<style>(.*?)</style>", html, re.S)
    key = b64encode(sha256(style.encode()).digest()).decode()
    assert f"style-src 'sha256-{key}'" in html
    urls = [unquote(value) for value in re.findall('href="([^"]+)"', html)]
    assert sorted(urls) == sorted(mod.LINKS.values())
    assert urls[0] == mod.LINKS["faculty"]
    assert urls.index(mod.LINKS["student-copy"]) < urls.index(mod.LINKS["practice"])
    assert "교수자용 통합 실습 시작 · 120점" in html and "수업 중 피드백 살펴보기 · 100점 과제" in html
    assert mod.LINKS["editor"] == "python-tests/MAKE-LESSON.html"
    assert mod.LINKS["editor-portable"] == "python-tests/Autograde-Python-Studio.zip"
    assert 'href="python-tests/MAKE-LESSON.html" target="_blank" rel="noopener"' in html
    assert 'href="python-tests/Autograde-Python-Studio.zip" download' in html
    assert "교수자 전용 편집기 ZIP" in html and "R10.49.24 이동판에는 이전 편집기" in html
    assert "3 채점 기준 → 여러 테스트 추가 → 예시 채우기" in html
    assert "정답으로 예상 출력 만들기" in html and "배점 안내 수정" in html
    assert "/student/" in mod.LINKS["sample-public"]
    assert mod.LINKS["scores"] == "bicycle-120/scores.html"
    assert "/instructor-only/" in mod.LINKS["sample-private"]
    assert 'href="' + mod.LINKS["sample-public"] + '" download>학생용 연습 ZIP' in html
    assert 'href="' + mod.LINKS["sample-private"] + '" download>교수자 전용 등록 ZIP' in html
    assert mod.LINKS["faculty"] == "faculty/START.html" and "교수자용 통합 실습" in html
    assert 'href="' + mod.FACULTY + '" download' in html
    assert mod.LINKS["faculty-copy"] == mod.TEACHING + "/VERIFY.html#instructor"
    assert mod.LINKS["student-copy"] == mod.TEACHING + "/VERIFY.html#student"
    assert [k for k in urls if k.endswith(".zip")] == [
        mod.FACULTY, mod.LINKS["sample-public"], mod.LINKS["sample-private"], mod.LINKS["editor-portable"],
        mod.LINKS["teaching-tools"], mod.PORTABLE, mod.LINKS["studio-server"], mod.LINKS["studio-comparison"],
        mod.LINKS["studio-readiness"], mod.LINKS["studio-verifiers"],
        mod.LINKS["verification-tools"], mod.LINKS["toolkit"]]
    assert 'Python 수업 서버 R10.49.25' in html and '이전 기관판 자료 · R10.49.24' in html
    for role, path in mod.LINKS.items():
        if role.startswith("studio-"):
            assert path.startswith(mod.STUDIO + "/")
    for url in urls:
        file = (target.parent / url.split("#")[0]).resolve()
        assert file.is_file() and file.is_relative_to(root)
    with pytest.raises(FileExistsError):
        mod.build(root)
    target.write_bytes(b"older")
    with pytest.raises(ValueError, match="시작 화면"):
        mod.build(root, check=True)
    assert target.read_bytes() == b"older"


def test_hub_accepts_decomposed_review_filename_and_still_verifies_its_contents(hub):
    mod, root, target = hub
    review = target.parent / mod.TEACHING / "구성 검토.md"
    renamed = review.rename(review.with_name("tmp")).rename(review.with_name(normalize("NFD", review.name)))
    assert mod.build(root) == target
    renamed.write_bytes(b"wrong content")
    with pytest.raises(ValueError):
        mod.build(root, check=True)


@pytest.mark.parametrize("case", ["portable", "editor", "editor-portable", "sample-public", "sample-private",
                                  "mac-editor", "server", "missing", "anchor", "alias", "feedback", "launcher",
                                  "intake", "current", "probe", "toolkit", "restore", "verify", "notices",
                                  "faculty", "faculty-zip", "faculty-lab", "scores", "studio-server",
                                  "studio-verifiers", "studio-check", "studio-ready", "studio-results",
                                  "student-copy", "teaching-tools", "teaching-review"])
def test_broken_release_or_missing_photo_fails_before_writing(hub, case, monkeypatch):
    mod, root, target = hub
    photo = root / mod.PRESENTER / "walkthrough.html"
    if case in {"student-copy", "teaching-tools"}:
        (target.parent / mod.LINKS[case].split("#")[0]).write_bytes(b"wrong tool")
    elif case == "teaching-review":
        (target.parent / mod.TEACHING / "구성 검토.md").write_bytes(b"unsupported statement")
    elif case == "faculty-lab":
        (target.parent / "faculty/practice.html").write_bytes(b"unreviewed external lab")
    elif case.startswith("studio-") or case in ("scores", "faculty", "faculty-zip"):
        (target.parent / mod.LINKS[case]).write_bytes(b"previous release")
    elif case == "portable":
        (target.parent / mod.PORTABLE).write_bytes(b"old")
    elif case in ("editor", "editor-portable", "sample-public", "sample-private"):
        (target.parent / mod.LINKS[case]).write_bytes(b"unverified editor")
    elif case == "mac-editor":
        (root / mod.PRESENTER / "MAKE-LESSON.html").write_bytes(b"modified original")
    elif case == "feedback":
        (target.parent / mod.LINKS["feedback"]).write_bytes(b"unverified lesson")
    elif case == "launcher":
        (root / mod.PRESENTER / "Python 수업 시작.command").write_bytes(b"wrong version")
    elif case == "server":
        (target.parent / mod.EDITION / "README.md").write_bytes(b"older edition")
    elif case == "intake":
        (target.parent / mod.COHORT / "compare/review-targets.json").write_bytes(b"old list")
    elif case == "current":
        (target.parent / mod.COHORT / "README.md").write_bytes(b"wrong instructions")
    elif case == "probe":
        (target.parent / mod.READINESS / "check_classroom_readiness.py").write_bytes(b"stale")
    elif case == "toolkit":
        (target.parent / mod.READINESS / mod.TOOLKIT).write_bytes(b"stale")
    elif case in ("restore", "verify", "notices"):
        name = {"restore": "check_cohort_restore.py", "verify": "VERIFY.html", "notices": "portable-notices.json"}[case]
        (target.parent / mod.RECEIVING / name).write_bytes(b"stale")
    elif case == "missing":
        photo.unlink()
    elif case == "anchor":
        photo.write_bytes(b'id="p1"')
        monkeypatch.setitem(mod.MAC, photo.name, sha256(photo.read_bytes()).hexdigest())
    else:
        original = photo.rename(root / "other.html")
        try:
            photo.symlink_to(original)
        except OSError:
            pytest.skip("This account cannot create filesystem links")
    with pytest.raises(ValueError):
        mod.build(root)
    assert not target.exists()
