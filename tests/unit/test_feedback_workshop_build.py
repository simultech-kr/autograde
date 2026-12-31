"""Offline builder tests. No private teaching kit, browser, network or interpreter needed."""
from hashlib import sha256
import json
import os
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import build_feedback_workshop as kit
finally:
    sys.path.pop(0)


@pytest.fixture
def source(tmp_path, monkeypatch):
    # Stand in for the pre-approved release. Keep real runner/score snippets,
    # replace only the release pin and the heavyweight Pyodide asset audit.
    runtime = dict(worker="worker", bridge="<script>bridge</script>", version="3.12.7",
                   assets={"test": "test"}, pyodide="test", decimal="unrelated archive",
                   notices=[dict(title=str(i), url="notice", text="</script><b>text</b>") for i in range(14)],
                   lessons=[dict(key="bicycle", initial="raise RuntimeError()", tests=[]),
                            dict(key="another exercise")])
    raw = ('<script type="application/json" id="runtime">' +
           json.dumps(runtime).replace("<", r"\u003c") + '</script><script>' +
           kit.rehearsal._script() + '\nthrow new Error("do not import");</script>').encode()

    def audit(page, marker):
        data = kit.rehearsal.teaching.portal.block(page, marker)
        return {k: data[k] for k in ("notices", "assets", "worker", "bridge", "version", "pyodide")}

    monkeypatch.setattr(kit, "SOURCE_SIZE", len(raw))
    monkeypatch.setattr(kit, "SOURCE_SHA256", sha256(raw).hexdigest())
    monkeypatch.setattr(kit.rehearsal.teaching, "_page", audit)
    path = tmp_path / "원본 수업" / "faculty" / "instructor-only" / "START.html"
    path.parent.mkdir(parents=True)
    path.write_bytes(raw)
    return path


def test_only_reviewed_runner_calculator_bicycle_and_notices(source):
    raw = kit.render(source.read_bytes())
    page = raw.decode()
    assert page.count("<script") == 2 and page.count("</script>") == 2
    assert all(part not in page for part in ("do not import", "another exercise", "unrelated archive",
                                            "unsafe-inline", "<b>text</b>", "@@"))
    data = kit.rehearsal.teaching.portal.block(raw, "runtime")
    assert list(item["key"] for item in data["lessons"]) == ["bicycle"]
    assert len(data["notices"]) == 14 and data["notices"][-1]["text"] == "</script><b>text</b>"
    assert set(data) == {"worker", "bridge", "version", "assets", "pyodide", "lessons", "notices"}
    script = page.split("<script>", 1)[1].split("</script>", 1)[0]
    assert (kit.rehearsal.FOLDER / "rehearsal_score.js").read_text(encoding="utf-8") in script
    assert (kit.rehearsal.FACULTY / "case_runner.js").read_text(encoding="utf-8") in script
    assert 'frame.setAttribute("sandbox","allow-scripts")' in script
    assert 'document.getElementById("notices")' in script and "panel.showModal()" in script
    style = page.split("<style>", 1)[1].split("</style>", 1)[0]
    assert all(kit.rehearsal._pin(value) in page for value in (script, style, "bridge"))
    assert "connect-src 'none'" in page and "default-src 'none'" in page and "form-action 'none'" in page


def test_source_pin_checked_before_parsing(source, monkeypatch):
    raw = source.read_bytes()
    monkeypatch.setattr(kit.rehearsal.teaching, "_page", lambda *_: pytest.fail("unverified source parsed"))
    for invalid in (b"", raw + b"more", b"x" + raw[1:]):
        with pytest.raises(ValueError, match="START"):
            kit.render(invalid)


def test_reject_local_calculator_drift(source, monkeypatch):
    raw = source.read_bytes().replace(b"function rehearsalBest(", b"function rehearsalRest(")
    monkeypatch.setattr(kit, "SOURCE_SHA256", sha256(raw).hexdigest())
    with pytest.raises(ValueError, match="실행기"):
        kit.render(raw)


def test_new_file_is_private_repeatable_and_checked_byte_for_byte(source, tmp_path, monkeypatch):
    target = tmp_path / "교수자 시연 1.html"
    monkeypatch.chdir(source.parent)
    result = kit.build(Path("START.html"), Path("../../../") / target.name)
    assert result["instructor_only"] and not result["official_grades"]
    assert result["sha256"] == sha256(target.read_bytes()).hexdigest()
    assert result["sha256"] == kit.build(source, target, check=True)["sha256"]
    if os.name != "nt":
        assert not target.stat().st_mode & 0o077
    with pytest.raises(ValueError, match="이미"):
        kit.build(source, target)
    changed = b"!" + target.read_bytes()[1:]
    target.write_bytes(changed)
    with pytest.raises(ValueError, match="다른"):
        kit.build(source, target, check=True)
    assert target.read_bytes() == changed and sha256(source.read_bytes()).hexdigest() == kit.SOURCE_SHA256


def test_protect_existing_kit_and_race_with_another_writer(source, tmp_path, monkeypatch):
    with pytest.raises(ValueError, match="외부"):
        kit.build(source, source.parents[2] / "new.html")
    target = tmp_path / "another.html"
    link = os.link

    def contender(temporary, destination):
        destination.write_bytes(b"owned by another writer")
        link(temporary, destination)

    monkeypatch.setattr(os, "link", contender)
    with pytest.raises(FileExistsError):
        kit.build(source, target)
    assert target.read_bytes() == b"owned by another writer"


@pytest.mark.skipif(os.name == "nt", reason="symlink creation requires special privileges")
def test_symlink_aliases_and_hard_links_rejected(source, tmp_path):
    alias = tmp_path / "alias.html"
    alias.symlink_to(source)
    target = tmp_path / "target.html"
    with pytest.raises(ValueError, match="링크"):
        kit.build(alias, target)
    alias.unlink()
    alias.symlink_to(target)
    with pytest.raises(ValueError, match="이미"):
        kit.build(source, alias)
    os.link(source, tmp_path / "duplicate.html")
    with pytest.raises(ValueError, match="링크"):
        kit.build(source, target)
    assert not target.exists()

