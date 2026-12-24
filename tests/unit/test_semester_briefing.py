"""Exercise the offline handoff using synthetic files, never real class material."""
import base64
from hashlib import sha256
import importlib.util
from pathlib import Path
import re
from zipfile import ZipFile

import pytest


source = Path(__file__).resolve().parents[2] / "scripts/build_semester_briefing.py"
spec = importlib.util.spec_from_file_location("briefing", source)
brief = importlib.util.module_from_spec(spec)
spec.loader.exec_module(brief)


@pytest.fixture(params=[False, True], ids=["R10.21", "R10.22"])
def semester(request):
    return request.param


@pytest.fixture
def example(tmp_path, monkeypatch, semester):
    paths = {}
    files = brief.SEMESTER_FILES if semester else brief.FILES
    for name in files:
        folder = ("instructor" if name == brief.PREVIEW else
                  "student" if name == brief.STUDENT else
                  "ide" if name.startswith("score") else "server")
        path = tmp_path / folder / name
        path.parent.mkdir(exist_ok=True)
        data = ("synthetic " + name).encode()
        path.write_bytes(data)
        monkeypatch.setitem(files, name, sha256(data).hexdigest())
        paths[name] = path
    (tmp_path / "server/private.zip").write_bytes(b"must never be copied")
    return paths


def test_offline_briefing_is_reproducible_and_includes_only_intended_materials(tmp_path, example, semester):
    def build(output):
        return brief.build(tmp_path, tmp_path / "server", tmp_path / "ide", output, semester=semester)

    first, second = tmp_path / "one", tmp_path / "two"
    checksum = build(first)
    assert checksum == build(second)
    bundle = first / (brief.SEMESTER_BUNDLE if semester else brief.BUNDLE)
    assert checksum == sha256(bundle.read_bytes()).hexdigest()
    assert (first / "SHA256SUMS").read_text() == f"{checksum}  {bundle.name}\n"
    with ZipFile(bundle) as archive:
        assert archive.namelist() == [brief.START, brief.PREVIEW, brief.STUDENT]
        assert all(archive.read(name) == (first / name).read_bytes() for name in archive.namelist())
        html = archive.read(brief.START).decode()
        assert "must never be copied" not in html and "<script" not in html
        assert re.findall('href="([^"]+)"', html) == [brief.PREVIEW + "#02-signal", brief.STUDENT, "#top"]
        assert "교수자 전용" in html and "학생에게는 예제 ZIP만" in html
        assert ("R10.22" if semester else "R10.21") in html
        assert not re.search(r"@[A-Z]+@", html)
        if semester:
            assert html.index("기본 실습 일괄 검증") < html.index("학생에게 과제 공개")
        style, = re.findall(r"<style>(.*?)</style>", html, re.S)
        assert base64.b64encode(sha256(style.encode()).digest()).decode() in html
        for name, path in example.items():
            if name.endswith(".png"):
                assert base64.b64encode(path.read_bytes()).decode() in html
    with pytest.raises(ValueError, match="new output"):
        build(first)
    assert sha256(bundle.read_bytes()).hexdigest() == checksum


@pytest.mark.parametrize("name", brief.FILES)
def test_unreviewed_files_do_not_leave_a_partial_briefing(tmp_path, example, name, semester):
    example[name].write_bytes(b"other class")
    target = tmp_path / "handoff"
    with pytest.raises(ValueError, match="Unreviewed input"):
        brief.build(tmp_path, tmp_path / "server", tmp_path / "ide", target, semester=semester)
    assert not target.exists()


def test_private_validation_review_is_never_used_as_a_result(tmp_path, example, semester):
    completed = tmp_path / "server/validation-complete.png"
    completed.write_bytes(b"unapproved private code view")
    target = tmp_path / "handoff"
    if semester:
        with pytest.raises(ValueError, match="Unreviewed input"):
            brief.build(tmp_path, tmp_path / "server", tmp_path / "ide", target, semester=True)
        assert not target.exists()
    else:
        brief.build(tmp_path, tmp_path / "server", tmp_path / "ide", target)
        assert base64.b64encode(completed.read_bytes()) not in (target / brief.START).read_bytes()
