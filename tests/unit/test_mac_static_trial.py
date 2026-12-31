"""Keep the reviewed Mac releases and their teaching materials distinct."""
from hashlib import sha256
import json
import os
from pathlib import Path
import sys
from zipfile import ZipFile

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import build_mac_professor_demo as demo
    from scripts import build_mac_static_trial as package
finally:
    sys.path.pop(0)


@pytest.fixture
def portal(tmp_path, monkeypatch):
    root = tmp_path.resolve()
    source = root / "server/source"
    (source / "web").mkdir(parents=True)
    (root / "static-portal").mkdir()
    (root / "static-portal/inventory.json").write_text("{}")
    monkeypatch.setattr(package.trial, "RESOURCES", root)
    settings = root / "settings.json"
    settings.write_text(json.dumps({"web": package.trial.STATIC_WEB}))
    return source, settings


def test_static_folder_does_not_override_an_existing_next_install(portal):
    source, settings = portal
    assert package.trial._static_profile(source)
    settings.write_text(json.dumps({"web": "a" * 64}))
    assert not package.trial._static_profile(source)
    settings.unlink()
    assert not package.trial._static_profile(source)


@pytest.mark.parametrize("fault", ["missing", "corrupt", ".next", "node_modules"])
def test_incomplete_or_mixed_static_install_is_blocked(portal, fault):
    source, settings = portal
    if fault == "missing":
        (settings.parent / "static-portal/inventory.json").unlink()
    elif fault == "corrupt":
        settings.write_text("{")
    else:
        (source / "web" / fault).mkdir()
    with pytest.raises(package.trial.TrialError):
        package.trial._static_profile(source)


def test_changed_inventory_and_inherited_resources_are_refused(portal):
    _, settings = portal
    with pytest.raises(ValueError):
        package._static(settings.parent / "static-portal")
    with pytest.raises(ValueError, match="기존 채점기"):
        package._base({str(i): ["0" * 64, False] for i in range(1641)})


def test_entry_links_new_app_to_its_own_index():
    pin = "1" * 64
    entry = package._entry(pin)
    assert pin.encode() in entry and package.install.INDEX.encode() not in entry
    assert package.VERSION.encode() in entry and package.BUILD.encode() in entry
    assert b"10.49.2" not in entry


def test_live_lesson_requires_matching_server_before_reading_an_archive(tmp_path, monkeypatch):
    bad = tmp_path / "other.tar.gz"
    bad.write_bytes(b"other edition")
    monkeypatch.setattr(package, "open_tar", lambda *args, **kw: pytest.fail("unreviewed archive"))
    with pytest.raises(ValueError, match="SHA-256"):
        package._server(bad)
    for release, archive in ((package.LIVE, None), (package.VERSION, bad)):
        with pytest.raises(ValueError, match="--server"):
            package.build(bad, tmp_path, tmp_path / "new.pyz", release=release, server=archive)
    assert not (tmp_path / "new.pyz").exists()


def test_live_inventory_has_no_fallback_to_the_original_server_or_portal():
    assert not package._server_member(package.SOURCE + "scripts/demo_python_class.py")
    assert not package._server_member(package.SOURCE + "tests/isolated/classroom_https.py")
    assert package._server_member(package.SOURCE + "src/autograde/instructor_web.py")
    assert package._server_member(package.SOURCE + "release/school_autograde-0.1.0-py3-none-any.whl")
    with pytest.raises(ValueError, match="기관 서버"):
        package._base({f"file{n}": ["d" * 64, False] for n in range(1641)}, package.LIVE)
    assert package.notices.inventory_pin(package.LIVE) != package.trial.STATIC_WEB
    assert b'"1049.7"' in package._entry("1" * 64, package.LIVE)


def _inputs(folder, monkeypatch, pages=(*demo.PAGES, "case-review.html")):
    setup, workshop = folder / demo.STATIC_SETUP, folder / demo.NEW_WORKSHOP
    results = folder / "results.png"
    setup.write_bytes(b"setup")
    results.write_bytes(b"results")
    with ZipFile(workshop, "x") as archive:
        for page in pages:
            archive.writestr(page, "<header>Workshop</header>")
    for name, path in [(setup.name, setup), (workshop.name, workshop), ("evidence/results.png", results)]:
        monkeypatch.setitem(demo.STATIC_PINS, name, sha256(path.read_bytes()).hexdigest())
    return setup, workshop, results, folder / "demo.zip"


def test_standalone_and_combined_home_navigation(tmp_path, monkeypatch):
    setup, workshop, results, output = _inputs(tmp_path, monkeypatch)
    pin = demo.build(setup, workshop, results, output, static_portal=True)
    assert sha256(output.read_bytes()).hexdigest() == pin
    with ZipFile(output) as archive:
        assert archive.read(workshop.name) == workshop.read_bytes()
        assert b"../START.html" in archive.read("workshop/START.html")
        assert b"workshop/case-review.html" in archive.read("START.html")
    with ZipFile(workshop) as archive:
        assert b"../START.html" not in archive.read("START.html")
    with pytest.raises(ValueError):
        demo.build(setup, workshop, results, output, static_portal=True)
    assert sha256(output.read_bytes()).hexdigest() == pin


@pytest.mark.parametrize("fault", ["missing_page", "wrong_setup", "wrong_results", "wrong_workshop"])
def test_demo_does_not_include_unverified_material(tmp_path, monkeypatch, fault):
    pages = demo.PAGES if fault == "missing_page" else (*demo.PAGES, "case-review.html")
    setup, workshop, results, output = _inputs(tmp_path, monkeypatch, pages)
    if fault != "missing_page":
        target = {"wrong_setup": setup, "wrong_results": results, "wrong_workshop": workshop}[fault]
        target.write_bytes(b"unreviewed")
    with pytest.raises(ValueError):
        demo.build(setup, workshop, results, output, static_portal=True)
    assert not output.exists()


def test_resume_server_and_portal_are_one_reviewed_pair(tmp_path, monkeypatch):
    assert {"10.49.4", "10.49.7", "10.49.8", "10.49.14"} <= package.BUILDS.keys()
    assert len({package.notices.inventory_pin(v) for v in package.BUILDS}) == len(package.BUILDS)
    assert len({spec[0] for spec in package.SERVERS.values()}) == len(package.SERVERS)
    (tmp_path / "compact").touch()
    for release in (package.LIVE, package.RESUME, package.FACULTY):
        with pytest.raises(ValueError, match="--server"):
            package.build(tmp_path / "compact", tmp_path, tmp_path / "bad.pyz", release=release)
    old = tmp_path / "other.tar.gz"
    old.write_bytes(b"different archive")
    monkeypatch.setattr(package, "open_tar", lambda *args, **kw: pytest.fail("unexpected extraction"))
    with pytest.raises(ValueError, match="SHA-256"):
        package._server(old, package.RESUME)
    with pytest.raises(ValueError):
        package.notices.inventory_pin("10.49.9")


@pytest.mark.parametrize("release", ["10.49.4", "10.49.7", "10.49.8", "10.49.14"])
def test_only_live_faculty_requires_a_matching_instructor_archive(tmp_path, release):
    candidate = tmp_path / "compact"
    candidate.touch()
    output = tmp_path / "unused.pyz"
    teacher = None if release == "10.49.14" else candidate
    with pytest.raises(ValueError, match="--faculty"):
        package.build(candidate, tmp_path, output, release=release,
                      server=None if release == "10.49.4" else candidate, faculty=teacher)
    assert not output.exists()
    entry = package._entry("f" * 64, release)
    assert f'VERSION = "{release}"'.encode() in entry
    assert f'BUILD = "1049.{release.split(".")[-1]}"'.encode() in entry


@pytest.fixture
def faculty_files(tmp_path, monkeypatch):
    # An instructor delivery may include solutions and other private archives.
    # Only the reviewed four entries can be staged in the live application.
    path = tmp_path / "professor.zip"
    server = {}
    directory = "src/autograde/workshops/python_bicycle/instructor/"
    answers = Path(__file__).resolve().parents[2] / directory
    for name in ("partial.py", "solution.py"):
        server[package.SOURCE + directory + name] = (answers / name).read_bytes().replace(b"\r\n", b"\n")
    with ZipFile(path, "x") as archive:
        archive.writestr("instructor-only/Autograde-Instructor-Bicycle.zip", b"registration")
        archive.writestr("student/Autograde-Student-Bicycle.zip", b"public")
        archive.writestr("student/other.zip", b"unrelated")
        archive.writestr("instructor-only/1-60.py", b"incorrect source")
        archive.writestr("instructor-only/2-100.py", b"incorrect solution")
    monkeypatch.setattr(package, "FACULTY_ZIP", package.digest(path.read_bytes()))
    for key, data in (("Autograde-Instructor-Bicycle.zip", b"registration"),
                      ("student/Autograde-Student-Bicycle.zip", b"public")):
        monkeypatch.setitem(package.live_entry.SAMPLES, key, package.digest(data))
    return path, server


def test_faculty_stages_only_selected_archives_and_server_answers(faculty_files, tmp_path):
    path, server = faculty_files
    result = package._faculty_samples(path, server)
    samples = {name.removeprefix(package.RES + "Samples/"): data for name, data in result.items()}
    assert samples == {
        "1-60.py": next(data for name, data in server.items() if name.endswith("/partial.py")),
        "2-100.py": next(data for name, data in server.items() if name.endswith("/solution.py")),
        "Autograde-Instructor-Bicycle.zip": b"registration",
        "student/Autograde-Student-Bicycle.zip": b"public",
    }
    root = tmp_path / "Samples"
    for name, data in samples.items():
        target = root / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
    package.live_entry.check_samples(root)
    (root / "student/extra.zip").write_bytes(b"unexpected")
    with pytest.raises(ValueError):
        package.live_entry.check_samples(root)


@pytest.mark.parametrize("changed", ["1-60.py", "2-100.py", "Autograde-Instructor-Bicycle.zip",
                                      "student/Autograde-Student-Bicycle.zip"])
def test_faculty_rechecks_each_sample_after_outer_verification(faculty_files, changed, monkeypatch):
    path, server = faculty_files
    monkeypatch.setitem(package.live_entry.SAMPLES, changed, "0" * 64)
    with pytest.raises(ValueError, match="교수자 과제"):
        package._faculty_samples(path, server)


def test_faculty_rejects_changed_originals_before_extraction(faculty_files, monkeypatch):
    path, server = faculty_files
    path.write_bytes(b"wrong release")
    monkeypatch.setattr(package, "ZipFile", lambda *args, **kw: pytest.fail("unexpected ZIP access"))
    monkeypatch.setattr(package, "open_tar", lambda *args, **kw: pytest.fail("unexpected tar access"))
    with pytest.raises(ValueError, match="SHA-256"):
        package._faculty_samples(path, server)
    with pytest.raises(ValueError, match="SHA-256"):
        package._server(path, package.FACULTY)


@pytest.mark.skipif(os.name == "nt", reason="Mac installation expects POSIX links")
def test_faculty_rejects_symlink_aliases_even_with_expected_digest(faculty_files, monkeypatch):
    path, server = faculty_files
    linked = path.with_name("alias.zip")
    linked.symlink_to(path)
    monkeypatch.setattr(package, "ZipFile", lambda *args, **kw: pytest.fail("aliased ZIP access"))
    monkeypatch.setattr(package, "open_tar", lambda *args, **kw: pytest.fail("aliased tar access"))
    with pytest.raises(ValueError, match="--faculty"):
        package._faculty_samples(linked, server)
    with pytest.raises(ValueError, match="표준판"):
        package._server(linked, package.FACULTY)


@pytest.mark.parametrize("release,count", [("10.49.7", 391), ("10.49.8", 391), ("10.49.14", 400)])
def test_release_server_inventory_binds_paths_modes_and_manifest(monkeypatch, release, count):
    archive, _, manifest = package.SERVERS[release]
    table = {package.SOURCE + str(n): ["0" * 64, False] for n in range(count - 1)}
    table[package.SOURCE + ".autograde-source-manifest.json"] = [manifest, False]
    pin = package.digest(package.encoded(table))
    monkeypatch.setitem(package.SERVERS, release, (archive, pin, manifest))
    package._server_index(table, release)
    table[package.SOURCE + "0"][1] = True
    with pytest.raises(ValueError, match="기관 서버"):
        package._server_index(table, release)
    table[package.SOURCE + "relocated"] = [table.pop(package.SOURCE + "0")[0], False]
    with pytest.raises(ValueError, match="기관 서버"):
        package._server_index(table, release)
    # A complete inventory cannot override the independent manifest pin.
    monkeypatch.setitem(package.SERVERS, release, (archive, package.digest(package.encoded(table)), "1" * 64))
    with pytest.raises(ValueError):
        package._server_index(table, release)
