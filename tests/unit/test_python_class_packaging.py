"""Regression for the actual classroom release boundary, with only synthetic payloads."""
from hashlib import sha256
import io
import json
from pathlib import Path
import tarfile
from types import SimpleNamespace
from zipfile import ZipFile

import pytest


SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"


@pytest.fixture
def app(monkeypatch):
    monkeypatch.syspath_prepend(str(SCRIPTS))
    import build_python_class_review as builder
    import python_class_native as native
    import python_class_review as core
    return SimpleNamespace(builder=builder, native=native, core=core)


def pack(items, comment=b""):
    stream = io.BytesIO()
    with ZipFile(stream, "w") as archive:
        for name, raw in items:
            archive.writestr(name, raw)
        archive.comment = comment
    return stream.getvalue()


def tar(entries):
    stream = io.BytesIO()
    with tarfile.open(fileobj=stream, mode="w:gz") as archive:
        for name, content in entries:
            item = tarfile.TarInfo(name)
            if content is None:
                item.type = tarfile.SYMTYPE
                item.linkname = "outside"
                archive.addfile(item)
            else:
                item.size = len(content)
                archive.addfile(item, io.BytesIO(content))
    return stream.getvalue()


def test_sources_are_offline_by_default_and_do_not_overwrite_wrong_files(tmp_path, monkeypatch, app):
    native = app.native
    row = dict(ecosystem="cargo", source_url="https://static.crates.io/crates/pkg/pkg-1.crate",
               source_sha256=sha256(b"data").hexdigest())
    monkeypatch.setattr(native, "build_opener", lambda *_: pytest.fail("Unexpected network access"))
    with pytest.raises(ValueError, match="캐시"):
        native._source(row, tmp_path, False)
    target = tmp_path / "pkg-1.crate"
    target.write_bytes(b"data")
    assert native._source(row, tmp_path, False) == b"data"
    target.write_bytes(b"Data")
    with pytest.raises(ValueError, match="해시"):
        native._source(row, tmp_path, True)
    assert target.read_bytes() == b"Data"


@pytest.mark.parametrize("url", ["https://example.org/", "http://release-assets.githubusercontent.com/a",
                                 "https://release-assets.githubusercontent.com@other.example/"])
def test_unexpected_source_redirect_rejected(app, url):
    with pytest.raises(ValueError, match="경로"):
        app.native._SourceRedirect().redirect_request(
            SimpleNamespace(full_url="https://github.com/x"), None, 302, "", {}, url)


def test_evidence_never_contains_the_source_tree_or_other_files(app):
    row = {"name": "data", "version": "1"}
    archive = tar([("data-1/LICENSE-MIT", b"license"), ("data-1/NOTICE", b"notice"),
                   ("data-1/secret.py", b"no"), ("data-1/../COPYRIGHT", b"no"),
                   ("nested/data-1/NOTICE", b"no"), ("data-1/lib/LICENSE", b"no")])
    assert app.native._notices(row, archive) == {
        "notices/native/data-1/LICENSE-MIT.txt": b"license", "notices/native/data-1/NOTICE.txt": b"notice"}


@pytest.mark.parametrize("contents", [[b"ok", b"second"], [b""], [None], [b"foo\0"], [b"   "], [b"\xff"]])
def test_broken_or_ambiguous_notice_rejected(app, contents):
    with pytest.raises(ValueError):
        app.native._notices({"name": "demo", "version": "2"}, tar([("demo-2/LICENSE", c) for c in contents]))


def test_pinned_wheel_and_artifact_cannot_be_replaced(app, tmp_path, monkeypatch):
    with pytest.raises(ValueError, match="암호화"):
        app.native.components(pack([("dummy/sboms/sbom.json", b"{}")]))
    with pytest.raises(ValueError, match="해시"):
        path = tmp_path / app.builder.TEACHER
        path.write_bytes(b"arbitrary teaching archive")
        (tmp_path / "SHA256SUMS").write_text(sha256(path.read_bytes()).hexdigest() + "  " + path.name)
        app.builder._pinned(path, app.builder.TEACHER)
    monkeypatch.setitem(app.builder.PINS, path.name, sha256(path.read_bytes()).hexdigest())
    assert app.builder._pinned(path, path.name) == path.read_bytes()


@pytest.mark.parametrize("release, other", [("R10.7", "R10.9"), ("R10.9", "R10.7"),
                                            ("R10.9", "R10.12"), ("R10.12", "R10.9")])
def test_review_requires_selected_teacher_digest_before_reading_zip(app, tmp_path, monkeypatch, release, other):
    builder = app.builder
    assert builder.RELEASE == "R10.12"
    assert builder.REVIEWED_INPUTS["R10.7"][builder.TEACHER] == (
        "300f82294630ae692958e89935fc1627abefc02516a7e296d145feaf66428cd1")
    assert builder.REVIEWED_INPUTS["R10.9"][builder.TEACHER] == (
        "d717f9775dc08106ee97f0b98679d145422751f1db3256f45557b639e90644d7")
    assert builder.REVIEWED_INPUTS["R10.12"][builder.TEACHER] == (
        "0327931ecc0fc81c2e00888dbfcb5c139667905496a0bbdc505df4c71b809990")
    teacher = tmp_path / builder.TEACHER
    teacher.write_bytes(b"synthetic teacher source")
    pins = builder.REVIEWED_INPUTS[release]
    assert pins.keys() == {builder.TEACHER, builder.LAB, *builder.TOPICS}
    assert pins[builder.TEACHER] != builder.REVIEWED_INPUTS[other][builder.TEACHER]
    assert all(pins[key] == builder.REVIEWED_INPUTS[other][key] for key in pins if key != builder.TEACHER)
    monkeypatch.setitem(pins, builder.TEACHER, sha256(teacher.read_bytes()).hexdigest())
    assert builder._pinned(teacher, teacher.name, release=release) == teacher.read_bytes()
    for bad in (other, "R10.8", "../test"):
        output = tmp_path / "new"
        with pytest.raises(ValueError, match="해시|버전"):
            builder.assemble(tmp_path, tmp_path, tmp_path, tmp_path, output, release=bad)
        assert not output.exists()


@pytest.mark.parametrize("release", ("R10.7", "R10.9", "R10.12"))
def test_review_zip_and_recipient_layout_keep_release_together(app, tmp_path, monkeypatch, release):
    builder = app.builder
    report = {"release": release, "production_approved": False, "license_review_complete": False}
    evidence = {"notices/test.txt": b"synthetic source"}
    monkeypatch.setattr(builder, "cyclonedx", lambda report, evidence: {"version": report["release"]})
    monkeypatch.setattr(builder, "render", lambda report, evidence: b"synthetic offline review")
    data = builder._review_archive(report, evidence)
    name = "Autograde-Python-Class-Review-" + release
    with ZipFile(io.BytesIO(data)) as archive:
        assert all(path.startswith(name + "/") for path in archive.namelist())
        assert json.loads(archive.read(name + "/report.json")) == report
    artifacts = {name + ".zip": ("institution", data)}
    output = tmp_path / "new"
    with pytest.raises(ValueError, match="수령 대상"):
        builder._publish(output, artifacts, {}, release="R10.7" if release == "R10.9" else "R10.9")
    assert not output.exists()
    builder._publish(output, artifacts, {}, release=release)
    assert (output / "institution" / (name + ".zip")).read_bytes() == data
    with pytest.raises(ValueError, match="버전"):
        builder._review_archive({"release": "../other"}, evidence)


@pytest.mark.parametrize("extra", ["../answer.py", "tests.json", "autograde-python-lab.HTML", "server.whl"])
def test_no_stowaway_in_student_zip(app, extra):
    data = pack([(app.builder.PAGE, b"approved"), (extra, b"private")])
    with pytest.raises(ValueError):
        app.builder._student(data, b"approved")


def test_no_hidden_zip_comments_or_changed_student_executable(app):
    data = [(app.builder.PAGE, b"approved")]
    app.builder._student(pack(data), b"approved")
    with pytest.raises(ValueError):
        app.builder._student(pack(data, b"unexpected"), b"approved")
    with pytest.raises(ValueError):
        app.builder._student(pack(data), b"other")


@pytest.mark.parametrize("invalid", ["../LICENSE.txt", "notices/../answer.txt", "notices/auth.py",
                                     "notices/test.cmd", "notices/./NAME.txt"])
def test_unsafe_review_evidence_refused(app, invalid):
    with pytest.raises(ValueError, match="경로"):
        app.builder._review_archive({}, {invalid: b"not a notice"})


def test_staging_does_not_mix_recipients_or_merge_existing_folders(app, tmp_path):
    out = tmp_path / "release"
    with pytest.raises(ValueError):
        app.builder._publish(out, {app.builder.TEACHER: ("student", b"wrong recipient")}, {})
    assert not out.exists()
    out.mkdir()
    marker = out / "original"
    marker.write_text("existing")
    with pytest.raises(FileExistsError):
        app.builder.assemble(tmp_path, tmp_path, tmp_path, tmp_path, out)
    assert list(out.iterdir()) == [marker] and marker.read_text() == "existing"


def test_top_level_instructor_zip_allowlist_applies_before_reading_payloads(app, tmp_path):
    data = pack([(app.core.HOME + "START.html", b"abc"), ("PRIVATE", b"secret")])
    with ZipFile(io.BytesIO(data)) as z, pytest.raises(ValueError, match="경로"):
        app.core.check_teacher(z, tmp_path)


@pytest.mark.parametrize("release, other", [("R10.7", "R10.9"), ("R10.9", "R10.7"),
                                            ("R10.9", "R10.12"), ("R10.12", "R10.9")])
def test_teacher_start_page_must_match_selected_release(app, tmp_path, release, other):
    from python_class_browser_review import exercises

    scripts = app.core.CLASSROOM
    guide = scripts["_guide"](exercises(), release=release)
    if release == "R10.7":
        assert sha256(guide).hexdigest() == "3c16ba09451b693d2fb2041ab22b913e39ea2df048fd83a5ebd90039e0a58ff6"
    elif release == "R10.9":
        assert sha256(guide).hexdigest() == "fe7b6a29b6168f6f0a41b290dfa5a16274ec4484306ae0eb64640ce0c33cb5cb"
    else:
        assert guide == scripts["_guide"](exercises())
        assert b'id="quick-start"' in guide
    launcher = (scripts["HERE"] / "Grade.command.in").read_text("utf-8")
    data = io.BytesIO()
    with ZipFile(data, "w") as archive:
        scripts["_entry"]("START.html", guide, archive)
        scripts["_entry"]("student/" + app.core.PAGE, b"synthetic invalid student lab", archive)
        for key in app.core.TOPICS:
            script = launcher.replace("@@TOPIC@@", key.split("-")[1]).replace("@@TITLE@@", key)
            scripts["_entry"](f"teacher/{key}.command", script.encode(), archive)
    with ZipFile(data) as archive:
        with pytest.raises(ValueError, match="교수자 안내 페이지"):
            app.core.check_teacher(archive, tmp_path, release=other)
        # The correct page reaches the independent public-lab check.
        with pytest.raises(ValueError, match="학생 실습실"):
            app.core.check_teacher(archive, tmp_path, release=release)
