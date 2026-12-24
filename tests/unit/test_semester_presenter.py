"""Offline professor demo uses a narrow projection and a closed archive inventory."""
from base64 import b64encode
from hashlib import sha256
import json
from pathlib import Path
import re
from zipfile import ZipFile

import pytest


@pytest.fixture
def sample(monkeypatch, tmp_path):
    return _sample(monkeypatch, tmp_path)


def _sample(monkeypatch, tmp_path, release="R10.19"):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2] / "scripts"))
    import build_semester_presenter as presenter

    folder = tmp_path.resolve() / "delivery"
    for role in ("student", "instructor", "institution", "verification"):
        (folder / role).mkdir(parents=True)
    examples, scores, entries = [], [], []
    for key, name, first in zip(presenter.STEPS, presenter.STUDENTS, presenter.FIRST, strict=True):
        title = key + " </script><b>한글</b>"
        examples.append(dict(key=key, title=title, topic="실습", solution="faculty-answer", tests=["private-case"]))
        scores.append(dict(title=title, filename=name, first=first, revised=100))
        raw = name.encode()
        (folder / "student" / name).write_bytes(raw)
        entries.append(dict(name=name, audience="student", size=len(raw), sha256=sha256(raw).hexdigest()))
    html = b'<script type="application/json" id="data">' + json.dumps({"lessons": examples}).replace(
        "<", r"\u003c").encode() + b"</script>"
    trusted = {presenter.PREVIEW: html + release.encode(), "START.html": b"guide" + release.encode()}
    pins = {}
    for name, raw in trusted.items():
        (folder / "instructor" / name).write_bytes(raw)
        pins[name] = sha256(raw).hexdigest()
        if release == presenter.NEXT:
            monkeypatch.setitem(presenter.PINS, name, pins[name])
    monkeypatch.setattr(presenter, "instructor_pins", lambda selected: pins if selected == release else {})
    (folder / "instructor/private.zip").write_bytes(b"never ship")
    review = folder / "institution" / f"Autograde-Class-Mac-Review-{release}.zip"
    with ZipFile(review, "x") as packed:
        packed.writestr(review.stem + "/report.json",
                        json.dumps(dict(release=release, scores=scores, production_approved=False)))
    entries.append(dict(name=review.name, audience="institution", sha256=sha256(review.read_bytes()).hexdigest()))
    manifest = json.dumps(dict(artifacts=entries)).encode()
    (folder / "verification/delivery.json").write_bytes(manifest)
    monkeypatch.setattr(presenter.handoff, "PINS" + release[-2:], {"delivery.json": sha256(manifest).hexdigest()},
                        raising=False)
    monkeypatch.setattr(presenter.handoff, "check", lambda folder, release: None)
    return presenter, folder


def test_presenter_and_portable_have_exact_files_and_no_executable_lesson_data(sample):
    p, folder = sample
    page, pin = p.build(folder)
    raw = page.read_bytes()
    assert sha256(raw).hexdigest() == pin
    assert b"faculty-answer" not in raw and b"private-case" not in raw
    assert b"</script><b>" not in raw and b"@SCRIPT@" not in raw and b"@STYLE@" not in raw
    assert b"\\u003c/script\\u003e" in raw
    path, pin = p.build(folder, portable=True)
    assert sha256(path.read_bytes()).hexdigest() == pin
    with ZipFile(path) as archive:
        prefix = p.PORTABLE + "/"
        assert archive.read(prefix + p.PAGE) == raw
        expected = ["instructor/" + p.PREVIEW, "instructor/START.html", *("student/" + f for f in p.STUDENTS)]
        assert len(archive.namelist()) == 13
        for member in expected:
            assert archive.read(prefix + "delivery/" + member) == (folder / member).read_bytes()
    for portable in (True, False):
        with pytest.raises(FileExistsError):
            p.build(folder, portable=portable)
    assert sha256(path.read_bytes()).hexdigest() == pin


@pytest.mark.parametrize("name", ["student/Autograde-Python-02-signal.zip", "instructor/START.html",
                                  "instructor/Autograde-Python-Faculty.html", "verification/delivery.json"])
def test_changed_input_after_preflight_aborts_without_publishing(sample, name):
    p, folder = sample
    (folder / name).write_bytes(b"unexpected")
    with pytest.raises(ValueError):
        p.build(folder, portable=True)
    assert list(folder.parent.iterdir()) == [folder]


def test_presenter_rejects_substitute_output_folder(sample):
    p, folder = sample
    with pytest.raises(ValueError):
        p.build(folder.parent / "untrusted")


@pytest.mark.parametrize("release", ["R10.19", "R10.20"])
def test_selected_lesson_link_is_versioned_and_csp_covers_final_script(monkeypatch, tmp_path, release):
    p, folder = _sample(monkeypatch, tmp_path, release)
    page, _ = p.build(folder, release=release)
    body = page.read_text("utf-8")
    assert "교수자 전용 · " + release in body
    assert "faculty-answer" not in body and "private-case" not in body and "</script><b>" not in body
    script, = re.findall(r"<script>(.*?)</script>", body, re.S)
    assert "'sha256-" + b64encode(sha256(script.encode()).digest()).decode() + "'" in body
    if release == p.LOCAL:
        assert 'Autograde-Python-Faculty.html#" + encodeURIComponent(lesson.key)' in script
        assert "바로 시작" in script and "상단 ‘실습 선택’" not in script
        assert p.PINS[p.PREVIEW] != p.instructor_pins(release)[p.PREVIEW]
    else:
        assert "Autograde-Python-Faculty.html#" not in script and "상단 ‘실습 선택’" in script
        assert body.encode() == p.render(p.catalog(folder))
    path, _ = p.build(folder, release=release, portable=True)
    assert path.name == f"Autograde-Python-Faculty-Only-{release}.zip"
    with ZipFile(path) as archive:
        assert len(archive.infolist()) == 13
        assert archive.read(path.stem + "/" + p.PAGE) == page.read_bytes()
        for name in (p.PREVIEW, "START.html"):
            assert archive.read(path.stem + "/delivery/instructor/" + name) == (folder / "instructor" / name).read_bytes()


def test_local_presenter_refuses_wrong_version_and_changed_faculty_page(monkeypatch, tmp_path):
    p, folder = _sample(monkeypatch, tmp_path, "R10.20")
    with pytest.raises(ValueError):
        p.build(folder, release="../R10.20", portable=True)
    with pytest.raises(ValueError):
        p.build(folder)
    (folder / "instructor" / p.PREVIEW).write_bytes(b"another release")
    for portable in (False, True):
        with pytest.raises(ValueError):
            p.build(folder, release=p.LOCAL, portable=portable)
    assert list(folder.parent.iterdir()) == [folder]
