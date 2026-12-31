"""Check the handoff with a tiny substitute for the separately verified Python runtime."""
from base64 import b64encode
from hashlib import sha256
from pathlib import Path
import re
import runpy
import shutil
import sys
from zipfile import ZipFile

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts/build_python_5min.py"


@pytest.fixture
def kit(monkeypatch, tmp_path):
    monkeypatch.setattr(sys, "path", sys.path.copy())
    build = runpy.run_path(str(SCRIPT))["build"]
    ns = build.__globals__
    tour = ns["tour"]
    screens = tmp_path / "screens"
    shutil.copytree(ns["SCREENS"], screens)
    monkeypatch.setitem(ns, "SCREENS", screens)
    monkeypatch.setattr(tour, "runtime", lambda _: {"bridge": "<script>void 0</script>"})
    digest = tour.build(None, screens, tmp_path / "fixture.html", isolated=True)
    monkeypatch.setitem(ns, "PRACTICE_SHA256", digest)
    return build, screens


def test_fixed_assets_and_reproducible_private_zip(kit, tmp_path):
    build, screens = kit
    (screens / "student-record.png").write_bytes(b"unreviewed student work")
    result = tmp_path / "first.zip"
    pin = build(None, result)
    assert build(None, tmp_path / "second.zip") == pin == sha256(result.read_bytes()).hexdigest()
    with ZipFile(result) as z:
        assert z.namelist() == ["START.html", "practice.html", "scores.html"]
        assert not z.testzip()
        for entry in z.infolist():
            assert entry.date_time == (1980, 1, 1, 0, 0, 0)
            assert entry.external_attr >> 16 == 0o100600
            html = z.read(entry).decode()
            assert "default-src 'none'" in html and "form-action 'none'" in html
            assert "unreviewed student work" not in html
            assert b64encode(b"unreviewed student work").decode() not in html
            for script in re.findall("<(?:style|script)>(.*?)</(?:style|script)>", html, re.S):
                assert "'sha256-" + b64encode(sha256(script.encode()).digest()).decode() + "'" in html
        start = z.read("START.html").decode()
        assert re.findall('href="(.*?)"', start) == ["practice.html", "scores.html"]
        assert "<noscript>" in start and "압축" in start and "(extra_minutes + 9)" in start
        assert b"runOneInput(" in z.read("practice.html")
        scores = z.read("scores.html").decode()
        assert scores.count("data:image/png;base64,") == 6
        assert "blocks += 1" in scores and "버전 3" in scores
        assert "solution.py" not in scores and "instructor/" not in scores
    with pytest.raises(ValueError):
        build(None, result)
    assert sha256(result.read_bytes()).hexdigest() == pin


@pytest.mark.parametrize("capture", ("latest-editor", "first-grade", "best-dark-360-after"))
def test_changed_or_missing_screens_never_published(tmp_path, kit, capture):
    build, screens = kit
    changed = screens / f"{capture}.png"
    output = tmp_path / "new.zip"
    changed.write_bytes(b"different student")
    with pytest.raises(ValueError, match=capture):
        build(None, output)
    changed.unlink()
    with pytest.raises(ValueError, match=capture):
        build(None, output)
    assert not output.exists()


def test_generated_practice_page_requires_review(tmp_path, kit, monkeypatch):
    build, _ = kit
    monkeypatch.setitem(build.__globals__, "PRACTICE_SHA256", "0" * 64)
    output = tmp_path / "new.zip"
    with pytest.raises(ValueError, match="Python"):
        build(None, output)
    assert not output.exists()


def test_private_extras_require_explicit_destination_and_verified_files(tmp_path, kit, monkeypatch):
    build, _ = kit
    root = tmp_path / "teacher"
    root.mkdir()
    assets = {"MAKE-LESSON.html": b"studio", "Autograde-Instructor-Python.zip": b"private"}
    for name, content in assets.items():
        (root / name).write_bytes(content)
    (root / "roster.csv").write_bytes(b"not for export")
    monkeypatch.setitem(build.__globals__, "PRIVATE", {k: sha256(v).hexdigest() for k, v in assets.items()})
    with pytest.raises(ValueError, match="Instructor-Only"):
        build(None, tmp_path / "demo.zip", instructor_dir=root)
    target = tmp_path / "Python-Instructor-Only.zip"
    build(None, target, instructor_dir=root)
    with ZipFile(target) as z:
        assert z.namelist() == ["START.html", "practice.html", "scores.html", *assets]
        for name, content in assets.items():
            assert z.read(name) == content
        entry = z.read("START.html").decode()
        assert 'href="MAKE-LESSON.html"' in entry and '학생에게 전달하지 마세요' in entry
        assert 'Autograde-Instructor-Python.zip' in entry
    for name in assets:
        (root / name).write_bytes(b"changed")
        other = tmp_path / "Changed-Instructor-Only.zip"
        with pytest.raises(ValueError, match="교수자"):
            build(None, other, instructor_dir=root)
        assert not other.exists()
        (root / name).write_bytes(assets[name])


@pytest.mark.parametrize("replacement", ("elsewhere.html", "https://example.invalid", "../private.html", "scores.html"))
def test_changed_page_links_never_published(tmp_path, kit, monkeypatch, replacement):
    build, _ = kit
    ns = build.__globals__
    read = ns["tour"].field._text
    monkeypatch.setattr(ns["tour"].field, "_text", lambda path: read(path).replace('href="practice.html"', f'href="{replacement}"'))
    output = tmp_path / "new.zip"
    with pytest.raises(ValueError, match="링크"):
        build(None, output)
    assert not output.exists()
