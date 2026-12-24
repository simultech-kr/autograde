"""Offline installation report contracts including the actual zipapp entry point."""
from hashlib import sha256
import io
import json
import os
from pathlib import Path
import runpy
import subprocess
import sys
import tarfile
from types import SimpleNamespace
import zipfile

import pytest

pytestmark = pytest.mark.skipif(os.name != "posix", reason="Institution server host")
SCRIPTS = Path(__file__).resolve().parents[2] / 'scripts'
builder = runpy.run_path(str(SCRIPTS / "build_installation_review.py"))
SETUP_MODULES = {f"src/autograde/{name}.py" for name in (
    "instructor_assignment_handoff", "instructor_web", "python_lab_sharing",
    "python_web_policy", "python_web_submission", "student_portal_api",
)}
SETUP_ASSETS = {f"web/src/features/student/{name}" for name in (
    "PythonSubmission.tsx", "StudentHome.tsx", "StudentPortal.tsx", "StudentScores.tsx", "client.ts", "scoreboard.ts",
)}
FACULTY_FILES = {"src/autograde/python_faculty.py"} | {f"src/autograde/workshops/faculty/{name}" for name in (
    "editor.html", "author_archive.js", "author_assessment.js", "author_read.js",
)}
DRAFT_FILES = FACULTY_FILES | {"src/autograde/workshops/faculty/author_draft.js"}
DRAFT_MODULES = {"src/autograde/assignment_admin.py", "src/autograde/instructor_semester_web.py"}
STUDIO_MODULE = "src/autograde/python_faculty_studio.py"
STUDIO_ASSETS = {"src/autograde/workshops/faculty/" + name for name in (
    "faculty_studio.css", "faculty_studio.html", "faculty_studio.js", "faculty_student_export.js",
    "studio_runner.js", "studio_notices.json",
)}
CHECK_ASSETS = {f"src/autograde/workshops/semester/{name}" for name in (
    "check.html", "check.css", "check.js", "worker.js", "zip.js", "reconcile.js",
)}
CHECK_MODULES = {f"src/autograde/{name}.py" for name in (
    "instructor_semester_web", "instructor_download_web", "instructor_submission_downloads",
    "platform_http", "semester_results", "semester_check",
)}
RECEIPT_MODULES = {f"src/autograde/{name}.py" for name in (
    "student_portal_api", "python_web_submission", "instructor_assignment_handoff", "instructor_student_preview",
    "instructor_web", "python_lab_browser", "python_lab_export",
)}
RECEIPT_ASSETS = {f"web/src/features/student/{name}" for name in (
    "PendingReceipt.tsx", "StudentPortal.tsx", "StudentScores.tsx", "client.ts", "webSubmission.ts",
)}
NOTICE_FILE = "src/autograde/workshops/faculty/studio_notices.json"
RESUME_ASSETS = {f"web/src/features/student/{name}" for name in (
    "PracticeLaunch.tsx", "PythonSubmission.tsx", "practicePackage.ts",
)}
CAFE_BANK = "src/autograde/workshops/python_cafe.json"
CAFE_MODULES = {f"src/autograde/{name}.py" for name in (
    "python_workshop", "instructor_assignment_style", "instructor_web", "instructor_feedback",
    "platform_state", "submission_review",
)}
CONTINUITY_MODULES = {f"src/autograde/{name}.py" for name in (
    "instructor_term_import", "instructor_term_import_browser", "python_term_archive", "python_term_import",
    "instructor_check_feedback", "platform_grader", "platform_bundle_worker", "operations_readiness",
)}
CONTINUITY_ASSETS = {"web/src/features/student/SubmissionDeadline.tsx", "web/src/features/student/scoreboard.ts"}
BUDGET_MODULES = {f"src/autograde/{name}.py" for name in (
    "assignment_admin_grader", "fixed_stdio_grader", "platform_bundle_worker",
    "grading_recovery", "instructor_grading_recovery", "instructor_web",
)}
PORTAL_CHILD = "src/autograde/pilot_portal_cli.py"
STOP_SCRIPTS = {f"scripts/deploy/{name}.py" for name in (
    "deploy", "supervisor", "upgrade_compatibility", "upgrade_release", "upgrade_backup",
)}
SHARED_PC_ASSETS = {f"web/src/features/student/{name}" for name in (
    "PracticeEditor.tsx", "StudentPortal.tsx", "student.module.css",
)}


def test_installer_pins_are_version_specific_and_include_the_rollback_releases(monkeypatch):
    monkeypatch.syspath_prepend(str(SCRIPTS))
    from installation_review import kit

    assert kit.approved_archives() == (
        ("R10.10", "9921739bf5c122c980d89ecbe2c5a3d0e38c06368a0f0cc703f95a0bbc4464f4"),
        ("R10.8", "0b817534bff5c518949477f023ecf6ca88109e6e23fbdd98c49ccf7128785d44"),
        ("R10.4", "bcf704bf59d4403dbd4478fd38ea4d1ca5a557db9ac965cb21ca7e29b3e4e1b4"),
        ("R9.8", "52c7f942840ec99a52ddd26fde82bc618a91c32fa8842ab4799bddcbec6c19fc"),
    )


@pytest.fixture
def review(monkeypatch, tmp_path, request):
    monkeypatch.syspath_prepend(str(SCRIPTS))
    from installation_review import kit, report, cli
    base = tmp_path.resolve()
    root = base / "server"
    for name in (".venv", "source/web", "source/release", "data"):
        (root / name).mkdir(parents=True)
    contents = {"web/package.json": b"{}", "web/package-lock.json": b"{}",
                "release/kit.whl": b"wheel", "release/server-requirements.txt": b"dependencies"}
    with_lab = getattr(request, "param", False)
    if with_lab:
        page = b"<!doctype html><title>Offline Python lab</title>"
        raw_zip = io.BytesIO()
        with zipfile.ZipFile(raw_zip, "w") as lab:
            lab.writestr(kit.PAGE, page)
        contents[kit.LAB] = raw_zip.getvalue()
        monkeypatch.setattr(kit, "LAB_SHA256", sha256(contents[kit.LAB]).hexdigest())
        monkeypatch.setattr(kit, "PAGE_SHA256", sha256(page).hexdigest())
    if with_lab is True or with_lab in ("wrong-editor", "missing-editor"):
        package = io.BytesIO()
        with zipfile.ZipFile(package, "w") as wheel:
            for name in kit.CASE_MODULES:
                contents[name] = b"# test editor"
                if with_lab != "missing-editor":
                    module = b"wrong" if with_lab == "wrong-editor" else contents[name]
                    wheel.writestr(name.removeprefix("src/"), module)
        contents["release/kit.whl"] = package.getvalue()
    for name, raw in contents.items():
        (root / "source" / name).parent.mkdir(parents=True, exist_ok=True)
        (root / "source" / name).write_bytes(raw)
    manifest = {n: sha256(b).hexdigest() for n, b in contents.items()}
    data = json.dumps(manifest).encode()
    receipt = {"schema": "autograde.python-installation.v1", "manifest_sha256": sha256(data).hexdigest(),
               "source_commit": "f" * 40, "source_files": len(manifest), "trial": True,
               "production_approved": False}
    (root / "source" / kit._MANIFEST).write_text(json.dumps(manifest, sort_keys=True))
    archive = base / "kit.tar.gz"
    items = {"source/" + k: v for k, v in contents.items()}
    items.update({"source/" + kit._MANIFEST: data, "RELEASE.json": json.dumps(receipt).encode()})
    with tarfile.open(archive, "w:gz") as tar:
        for name, raw in items.items():
            info = tarfile.TarInfo(kit._PREFIX + name)
            info.size = len(raw)
            tar.addfile(info, io.BytesIO(raw))
    pin = {"R10.8": "PRECHECK_SHA256", "R10.4": "PREVIOUS_SHA256", False: "LEGACY_SHA256"}.get(with_lab, "KIT_SHA256")
    monkeypatch.setattr(kit, pin, sha256(archive.read_bytes()).hexdigest())
    row = dict(name="school-autograde", version="0.1.0", status="present", path="lib/demo",
               manifest_sha256="d" * 64, first_party=True, license="")
    python = [row, dict(row, first_party=False, name="pip", status="tool", version="24.1")]
    npm = [dict(row, name="@test/kit", version="1.0.1", dev=True, optional=False, path="node_modules/@test/kit",
                license="MIT", integrity="sha512-archive"),
           dict(row, name="optional", dev=False, optional=True, status="optional_absent", manifest_sha256=None)]
    monkeypatch.setattr(report.python_env, "inspect", lambda *args: python)
    monkeypatch.setattr(report.web, "inspect", lambda *args: npm)
    output = base / "result"

    def run(destination=output):
        return cli.main(["--kit", str(archive), "--root", str(root), "--output", str(destination)])

    return SimpleNamespace(run=run, root=root, output=output, base=base, kit=kit, report=report, pin=pin,
                           archive=archive, py=python, npm=npm)


def test_inventory_excludes_unused_packages_and_does_not_disclose_school_data(review):
    for path in ("data/student_roster.csv", "pilot.csv", "deployment.json"):
        (review.root / path).write_text("SENSITIVE")
    assert review.run() == 0
    original = {p.name: p.read_bytes() for p in review.output.iterdir()}
    result = json.loads(original["inventory.json"])
    assert result["release"] == "R9.8" and result["kit_sha256"] == review.kit.LEGACY_SHA256
    assert "practice_lab" not in result and b"Autograde-Python-Lab" not in original["index.html"]
    assert set(original) == {"SHA256SUMS", "index.html", "inventory.json", "components.cdx.json"}
    for content in original.values():
        assert b"SENSITIVE" not in content and str(review.root).encode() not in content
    assert (review.output.stat().st_mode & 0o077) == 0
    for line in original["SHA256SUMS"].decode().splitlines():
        digest, name = line.split("  ")
        assert digest == sha256(original[name]).hexdigest()
    bom = json.loads(original["components.cdx.json"])
    assert bom["metadata"]["component"]["name"] == "school-autograde"
    assert {c["purl"] for c in bom["components"]} == {"pkg:npm/%40test/kit@1.0.1", "pkg:pypi/pip@24.1"}
    assert len({c["bom-ref"] for c in bom["components"]}) == 2
    assert not any("hashes" in c for c in bom["components"])
    assert bom["compositions"] == [{"aggregate": "incomplete"}]
    assert review.run() == 2
    assert original == {p.name: p.read_bytes() for p in review.output.iterdir()}


def test_rollback_detects_a_leftover_lab_even_if_the_old_manifest_matches(review):
    path = review.root / "source" / review.kit.LAB
    path.write_bytes(b"new version")
    assert review.run() == 1
    result = json.loads((review.output / "inventory.json").read_bytes())
    assert result["changed_sources"] == [review.kit.LAB] and not (review.output / "components.cdx.json").exists()
    path.unlink()
    assert review.run(review.base / "restored") == 0


def test_current_release_cannot_silently_omit_its_lab(review, monkeypatch):
    monkeypatch.setattr(review.kit, "KIT_SHA256", review.kit.LEGACY_SHA256)
    assert review.run() == 2 and not review.output.exists()


@pytest.mark.parametrize(("review", "release"), [(True, "R10.10"), ("R10.8", "R10.8"), ("R10.4", "R10.4")],
                         indirect=["review"])
def test_offline_lab_is_pinned_separately_and_excluded_from_the_package_count(review, release):
    kit = review.kit
    digest = getattr(kit, review.pin)
    assert review.run() == 0
    result = json.loads((review.output / "inventory.json").read_bytes())
    assert result["release"] == release and result["kit_sha256"] == digest
    assert result["trial"] is True and result["production_approved"] is False
    assert result["practice_lab"] == dict(path="source/" + kit.LAB, matched=True, expected_sha256=kit.LAB_SHA256,
                                          page=kit.PAGE, expected_page_sha256=kit.PAGE_SHA256)
    page = (review.output / "index.html").read_text()
    assert "Python 실습 자료 · 배포 원본과 일치" in page and kit.PAGE_SHA256 in page
    bom = json.loads((review.output / "components.cdx.json").read_bytes())
    properties = {p["name"]: p["value"] for p in bom["metadata"]["properties"]}
    assert properties["autograde:python-lab-zip-sha256"] == kit.LAB_SHA256
    assert properties["autograde:python-lab-html-sha256"] == kit.PAGE_SHA256
    assert len(bom["components"]) == 2


@pytest.mark.parametrize("review", ["wrong-editor", "missing-editor"], indirect=True)
def test_table_editor_must_match_the_wheel_and_source_snapshot(review):
    assert review.run() == 2 and not review.output.exists()


@pytest.mark.parametrize("review", ["R10.8", "R10.4", False], indirect=True)
def test_rollback_detects_leftover_table_editor_without_following_links(review):
    private = review.root / "data" / "private"
    private.write_text("INTERNAL-CANARY")
    for name in review.kit.CASE_MODULES:
        path = review.root / "source" / name
        path.parent.mkdir(exist_ok=True, parents=True)
        path.symlink_to(private)
    assert review.run() == 1
    data = (review.output / "inventory.json").read_bytes()
    assert b"INTERNAL-CANARY" not in data
    assert json.loads(data)["changed_sources"] == list(review.kit.CASE_MODULES)
    assert not (review.output / "components.cdx.json").exists()


@pytest.mark.parametrize("review", [True], indirect=True)
@pytest.mark.parametrize("bad_pin", ["LAB_SHA256", "PAGE_SHA256"])
def test_offline_lab_requires_both_reference_digests(review, monkeypatch, bad_pin):
    monkeypatch.setattr(review.kit, bad_pin, "a" * 64)
    if bad_pin == "LAB_SHA256":
        monkeypatch.setattr(zipfile, "ZipFile", lambda *a, **kw: pytest.fail("unexpected ZIP decoder"))
    assert review.run() == 2 and not review.output.exists()


@pytest.mark.parametrize("review", [True], indirect=True)
@pytest.mark.parametrize("drift", ["missing", "changed", "linked"])
def test_installed_lab_failure_blocks_inventory_without_reading_school_data(review, drift):
    path = review.root / "source" / review.kit.LAB
    private = review.root / "data" / "private.zip"
    private.write_bytes(b"INTERNAL-CANARY")
    path.unlink()
    if drift == "linked":
        path.symlink_to(private)
    elif drift == "changed":
        path.write_bytes(b"invalid ZIP")
    assert review.run() == 1
    result = json.loads((review.output / "inventory.json").read_bytes())
    assert result["changed_sources"] == [review.kit.LAB] and result["practice_lab"]["matched"] is False
    assert "Python 실습 자료 · 파일 확인 필요" in (review.output / "index.html").read_text()
    assert not (review.output / "components.cdx.json").exists()
    assert all(b"INTERNAL-CANARY" not in path.read_bytes() for path in review.output.iterdir())


@pytest.mark.parametrize("drift", ["missing", "mismatch", "unexpected", "optional_absent"])
def test_no_inventory_certificate_for_drift_or_missing_required_components(review, drift):
    review.npm[0]["status"] = drift
    assert review.run() == 1
    raw = json.loads((review.output / "inventory.json").read_bytes())
    assert not raw["passed"] and not (review.output / "components.cdx.json").exists()
    with pytest.raises(ValueError):
        review.report.cyclonedx(raw)


@pytest.mark.parametrize("cause", ["symlink", "hardlink", "missing", "manifest", "changed", "directory"])
def test_source_paths_are_never_taken_from_the_live_manifest(review, cause):
    source = review.root / "source"
    path = source / "release/kit.whl"
    outside = review.root / "data/student-name"
    path.rename(outside)
    if cause == "symlink":
        path.symlink_to(outside)
    if cause == "hardlink":
        os.link(outside, path)
    if cause == "changed":
        path.write_bytes(b"changes")
    if cause == "directory":
        (source / "release").rename(source / "elsewhere")
        (source / "release").symlink_to(source / "elsewhere")
    if cause == "manifest":
        (source / review.kit._MANIFEST).write_text('{"../data/student-name":"x","../data/student-name":"x"}')
    assert review.run() == 1
    data = (review.output / "inventory.json").read_bytes()
    assert "release/kit.whl" in json.loads(data)["changed_sources"]
    assert b"student-name" not in data
    assert not (review.output / "components.cdx.json").exists()


def test_unpinned_file_rejected_before_decoder_and_report(review, monkeypatch, capsys):
    review.archive.write_bytes(review.archive.read_bytes()+b"trailing")
    monkeypatch.setattr(tarfile, "open", lambda *a, **kwargs: pytest.fail("unexpected decoder"))
    assert review.run() == 2
    assert not review.output.exists()
    errors = capsys.readouterr().err
    assert str(review.archive) not in errors
    for label, digest in review.kit.approved_archives():
        assert f"{label}  {digest}" in errors


def test_output_cannot_be_under_install_or_over_existing_directory(review):
    path = review.root / "data"
    alias = review.base / "alias"
    alias.symlink_to(path)
    for candidate in (path, alias / "result", path / "result", review.root / "result", review.base):
        assert review.run(candidate) == 2
    assert list(path.iterdir()) == []


def test_directory_change_during_scan_cancels_publication(review, monkeypatch):
    def replace(*args):
        old = review.root / ".venv"
        old.rename(old.with_name("backup"))
        old.mkdir()
        return review.npm
    monkeypatch.setattr(review.report.web, "inspect", replace)
    assert review.run() == 2 and not review.output.exists()


def test_build_is_closed_reproducible_and_runs_outside_checkout_without_site_packages(tmp_path):
    tmp_path = tmp_path.resolve()
    app = tmp_path / "check.pyz"
    assert builder["build"](app) == builder["build"](tmp_path / "repeat.pyz")
    with pytest.raises(ValueError):
        builder["build"](app)
    with zipfile.ZipFile(app) as source:
        assert len(source.infolist()) == 8
        assert set(source.namelist()) == {"__main__.py", *("installation_review/" + n for n in builder["SOURCES"])}
    (tmp_path / "installation_review.py").write_text("raise Exception('do not import')")
    cmd = [sys.executable, "-ISB", str(app)]
    status = subprocess.run([*cmd, "--help"], cwd=tmp_path, capture_output=True, timeout=20)
    assert status.returncode == 0 and b"--root" in status.stdout
    assert all(label in status.stdout for label in (b"R10.10", b"R10.8", b"R10.4", b"R9.8"))
    failure = subprocess.run([*cmd, "--kit", "secret-school", "--root", str(app),
                              "--output", "new"], cwd=tmp_path, capture_output=True, timeout=20)
    assert failure.returncode == 2 and b"secret-school" not in failure.stderr
    assert not (tmp_path / "new").exists()


def test_recovery_inspector_is_opt_in_reproducible_and_only_accepts_the_recovery_pin(tmp_path):
    base = tmp_path.resolve()
    default, app = base / "normal.pyz", base / "recovery.pyz"
    assert builder["build"](default)["sha256"] == "809e30d44d21cfff511b7c56d33c36f4444ebaa9f7b7e2c7c44382c29ab14f96"
    command = [sys.executable, "-ISB", SCRIPTS / "build_installation_review.py", "--recovery"]
    built = subprocess.run([*command, "--output", app], cwd=base, capture_output=True, timeout=20, check=True)
    assert json.loads(built.stdout) == builder["build"](base / "repeat.pyz", recovery=True)
    assert sha256(app.read_bytes()).hexdigest() == "b2f8e40654510203ea6f394ce7e62b445198c091117b3a7d370df3b1ec63fda9"
    with zipfile.ZipFile(default) as original, zipfile.ZipFile(app) as special:
        assert original.namelist() == special.namelist()
        assert [p for p in original.namelist() if original.read(p) != special.read(p)] == ["installation_review/kit.py"]
    cmd = [sys.executable, "-ISB", app]
    usage = subprocess.run([*cmd, "--help"], cwd=base, capture_output=True, timeout=20, check=True)
    assert b"R10.11" in usage.stdout and b"R10.10" not in usage.stdout
    (base / "server").mkdir()
    failure = subprocess.run([*cmd, "--kit", default, "--root", "server", "--output", "report"],
                             cwd=base, capture_output=True, timeout=20)
    assert failure.returncode == 2 and not (base / "report").exists()
    assert b"R10.11  b0a1243eb175ec4c4946b9949a3a802105a6cb2c436f7fd1e1cd742325b8fea1" in failure.stderr
    assert all(name not in failure.stderr for name in (b"R10.10", b"R10.8", b"R10.4", b"R9.8"))
    mixed = subprocess.run([*command, "--output", "mixed.zip", "--kit", default, "--reports", base],
                           cwd=base, capture_output=True, timeout=20)
    assert mixed.returncode == 2 and b"--recovery builds only" in mixed.stderr and not (base / "mixed.zip").exists()


@pytest.mark.parametrize(("mode", "release", "pin"), [
    ("semester", "R10.22", "055765eddf4a018a333935c69ad1800c1c7f5fda344482dfbbf9dba200dca07f"),
    ("opening", "R10.23", "ff54cec407c7e35fee77fc91ef3b0ae0b8c67d95ec8fc2977be01aef4fb24a3c"),
    ("browser", "R10.32", "6bde39cbe2f90ba76e6d947ea40112ebef9baa64a900d4bdb0c3708bfebb89c8"),
    ("renewal", "R10.33", "ba82ff9f9700d01047f7e98935f8af6b85041045a9b5ca3e8ec84c539c8a3794"),
])
def test_semester_inspector_is_a_dedicated_offline_tool(tmp_path, mode, release, pin):
    base = tmp_path.resolve()
    app = base / "autograde-inspect.pyz"
    command = [sys.executable, "-ISB", SCRIPTS / "build_installation_review.py", "--" + mode]
    built = subprocess.run([*command, "--output", app], cwd=base, capture_output=True, timeout=20, check=True)
    assert json.loads(built.stdout) == builder["build"](base / "repeat.pyz", **{mode: True})
    assert sha256(app.read_bytes()).hexdigest() == pin
    usage = subprocess.run([sys.executable, "-ISB", app, "--help"], cwd=base,
                           capture_output=True, timeout=20, check=True)
    assert release.encode() in usage.stdout and b"R10.11" not in usage.stdout
    default = base / "normal.pyz"
    builder["build"](default)
    with zipfile.ZipFile(default) as legacy, zipfile.ZipFile(app) as semester:
        assert legacy.namelist() == semester.namelist()
        assert [p for p in legacy.namelist() if legacy.read(p) != semester.read(p)] == ["installation_review/kit.py"]
    others = [["--" + other] for other in ("semester", "opening", "browser", "renewal", "browser-setup", "faculty-editor")
              if other != mode]
    for conflict in (["--recovery"], *others, ["--kit", default, "--reports", base]):
        result = subprocess.run([*command, "--output", "mixed.pyz", *conflict], cwd=base,
                                capture_output=True, timeout=20)
        assert result.returncode == 2 and not (base / "mixed.pyz").exists()
    with pytest.raises(ValueError, match="only one"):
        builder["build"](base / "mixed.pyz", **{mode: True}, recovery=True)
    with pytest.raises(ValueError, match="only one"):
        builder["build"](base / "mixed.pyz", semester=True, opening=True)


def test_browser_setup_cli_only_builds_the_dedicated_reproducible_inspector(tmp_path):
    base = tmp_path.resolve()
    app = base / "inspect.pyz"
    command = [sys.executable, "-ISB", SCRIPTS / "build_installation_review.py", "--browser-setup"]
    built = subprocess.run([*command, "--output", app], cwd=base, capture_output=True, timeout=20, check=True)
    assert json.loads(built.stdout) == builder["build"](base / "repeat.pyz", browser_setup=True)
    assert app.read_bytes() == (base / "repeat.pyz").read_bytes()
    assert sha256(app.read_bytes()).hexdigest() == "a13a07cfb5864b83ddbd447fb80b8a20785625ff0196b93de3372c04acf3d84f"
    previous = base / "renewal.pyz"
    builder["build"](previous, renewal=True)
    with zipfile.ZipFile(previous) as old, zipfile.ZipFile(app) as new:
        assert old.namelist() == new.namelist()
        assert [p for p in old.namelist() if old.read(p) != new.read(p)] == ["installation_review/kit.py"]
    (base / "server").mkdir()
    wrong = subprocess.run([sys.executable, "-ISB", app, "--kit", previous, "--root", "server",
                            "--output", "unexpected"],
                           cwd=base, capture_output=True, timeout=20)
    assert wrong.returncode == 2 and b"R10.33" not in wrong.stderr
    assert b"R10.34  " + builder["BROWSER_SETUP_KIT"].encode() in wrong.stderr
    assert not (base / "unexpected").exists()
    mixed = subprocess.run([*command, "--output", "mixed.zip", "--kit", previous, "--reports", base],
                           cwd=base, capture_output=True, timeout=20)
    assert mixed.returncode == 2 and b"--browser-setup builds only" in mixed.stderr
    assert not (base / "mixed.zip").exists()
    with pytest.raises(ValueError, match="only one"):
        builder["build"](base / "mixed.pyz", browser_setup=True, renewal=True)


def test_faculty_editor_is_a_separate_inspector_and_accepts_no_historical_release(tmp_path):
    base = tmp_path.resolve()
    app, previous = base / "inspect.pyz", base / "previous.pyz"
    command = [sys.executable, "-ISB", SCRIPTS / "build_installation_review.py", "--faculty-editor"]
    built = subprocess.run([*command, "--output", app], cwd=base, capture_output=True, timeout=20, check=True)
    assert json.loads(built.stdout) == builder["build"](base / "repeat.pyz", faculty_editor=True)
    assert app.read_bytes() == (base / "repeat.pyz").read_bytes()
    assert sha256(app.read_bytes()).hexdigest() == "73950c2ec21b0ad14c05ae4bf691204797cb12115ccf5c94de0812a93c2a833e"
    builder["build"](previous, browser_setup=True)
    with zipfile.ZipFile(previous) as old, zipfile.ZipFile(app) as new:
        assert old.namelist() == new.namelist()
        assert [p for p in old.namelist() if old.read(p) != new.read(p)] == ["installation_review/kit.py"]
        assert b"FACULTY_FILES" not in old.read("installation_review/kit.py")
    (base / "server").mkdir()
    wrong = subprocess.run([sys.executable, "-ISB", app, "--kit", previous, "--root", "server",
                            "--output", "unexpected"], cwd=base, capture_output=True, timeout=20)
    assert wrong.returncode == 2 and b"R10.34" not in wrong.stderr
    assert b"R10.35  " + builder["FACULTY_EDITOR_KIT"].encode() in wrong.stderr
    assert not (base / "unexpected").exists()
    for other in (["--browser-setup"], ["--kit", previous, "--reports", base]):
        mixed = subprocess.run([*command, "--output", "mixed.pyz", *other], cwd=base, capture_output=True, timeout=20)
        assert mixed.returncode == 2 and not (base / "mixed.pyz").exists()
        if "--kit" in other:
            assert b"--faculty-editor builds only" in mixed.stderr
    with pytest.raises(ValueError, match="only one"):
        builder["build"](base / "mixed.pyz", browser_setup=True, faculty_editor=True)


@pytest.mark.parametrize(("mode", "prior", "release", "old_release", "digest", "new_path"), [
    ("draft_editor", "faculty_editor", "R10.36", "R10.35",
     "60c3fa68b529301b9cec80a418a6660ba6f1d0149c41dad841fba1b87af5b7b6", b"author_draft.js"),
    ("verified_stop", "draft_editor", "R10.37", "R10.36",
     "eb183fc87e1e7d5ff5412f9b615e9b160467b865e629bc1ff48f1b538a381bc8", b"scripts/deploy/supervisor.py"),
    ("faculty_studio", "verified_stop", "R10.38", "R10.37",
     "ec63265bbdddeeb6c44a741920bdc11af7ea91966fc3c73bb37c118b2071231c", b"python_faculty_studio.py"),
    ("semester_check", "faculty_studio", "R10.39", "R10.38",
     "599763e339849da83f14c989170c22ae1c996460aa89fddc33ecdd2994613642", b"workshops/semester/check.html"),
    ("receipt_recovery", "semester_check", "R10.40", "R10.39",
     "ec0a3f7c229f7e5766ad69c1b0a230a5093feca04d6ce43137622a4ff01d2404", b"PendingReceipt.tsx"),
    ("resume_practice", "receipt_recovery", "R10.41", "R10.40",
     "96b7d4a219f348d84af4b232c44ec7553a88965db1ae73778d4781f6b5513a92", b"practice-file-replace"),
    ("cafe_review", "resume_practice", "R10.42", "R10.41",
     "6e07fb042fe98d928fbfcfde069c5dacf00647777e7c4dbebd141804a3e8194b", b"workshops/python_cafe.json"),
    ("grade_continuity", "cafe_review", "R10.47", "R10.42",
     "59a2666841d2beb0fc6c8d042d98069ed7edecb10cc5d533401802f1b8af04f6", b"grade-continuity-r10.46-r10.47"),
    ("grading_budget", "grade_continuity", "R10.48", "R10.47",
     "58316b0e624998698dc9f380ab6c219909515d5fa82ca6712c17264782955dac", b"grading-budget-r10.47-r10.48"),
    ("student_continuity", "grading_budget", "R10.48.1", "R10.48",
     "22c7cf465bbcd8f8dc5145665425966f0b7353ff70e8b02a8e2dca29db3f0f9b", b"draft?.pendingRequest === requestId"),
])
def test_cli_builds_a_separate_single_release_inspector(tmp_path, mode, prior, release, old_release, digest, new_path):
    base = tmp_path.resolve()
    app = base / "inspect.pyz"
    flag = "--" + mode.replace("_", "-")
    command = [sys.executable, "-ISB", SCRIPTS / "build_installation_review.py", flag]
    built = subprocess.run([*command, "--output", app], cwd=base, capture_output=True, timeout=20, check=True)
    assert json.loads(built.stdout) == builder["build"](base / "repeat.pyz", **{mode: True})
    assert app.read_bytes() == (base / "repeat.pyz").read_bytes()
    assert sha256(app.read_bytes()).hexdigest() == digest
    previous = base / "previous.pyz"
    builder["build"](previous, **{prior: True})
    with zipfile.ZipFile(previous) as old, zipfile.ZipFile(app) as new:
        assert old.namelist() == new.namelist()
        assert [p for p in old.namelist() if old.read(p) != new.read(p)] == ["installation_review/kit.py"]
        assert new_path not in old.read("installation_review/kit.py")
        assert new_path in new.read("installation_review/kit.py")
    (base / "server").mkdir()
    wrong = subprocess.run([sys.executable, "-ISB", app, "--kit", previous, "--root", "server",
                            "--output", "unexpected"], cwd=base, capture_output=True, timeout=20)
    assert wrong.returncode == 2 and old_release.encode() not in wrong.stderr.split()
    kit = "STUDIO_KIT" if mode == "faculty_studio" else mode.upper() + "_KIT"
    assert release.encode() + b"  " + builder[kit].encode() in wrong.stderr
    assert not (base / "unexpected").exists()
    for conflict in (["--" + prior.replace("_", "-")], ["--kit", previous, "--reports", base]):
        result = subprocess.run([*command, "--output", "mixed.pyz", *conflict], cwd=base,
                                capture_output=True, timeout=20)
        assert result.returncode == 2 and not (base / "mixed.pyz").exists()
        if "--kit" in conflict:
            assert flag.encode() + b" builds only" in result.stderr
    with pytest.raises(ValueError, match="only one"):
        builder["build"](base / "mixed.pyz", **{mode: True, prior: True})


@pytest.mark.parametrize(("mode", "required"), [
    ("faculty_editor", FACULTY_FILES), ("draft_editor", DRAFT_FILES | DRAFT_MODULES),
    ("verified_stop", DRAFT_FILES | DRAFT_MODULES | {PORTAL_CHILD}),
    ("faculty_studio", DRAFT_FILES | DRAFT_MODULES | STUDIO_ASSETS | {PORTAL_CHILD, STUDIO_MODULE}),
    ("semester_check", CHECK_MODULES | CHECK_ASSETS),
    ("receipt_recovery", RECEIPT_MODULES),
    ("resume_practice", {"src/autograde/python_lab_browser.py", NOTICE_FILE}),
    ("cafe_review", CAFE_MODULES | {CAFE_BANK}),
    ("grade_continuity", CONTINUITY_MODULES),
    ("grading_budget", BUDGET_MODULES),
    ("student_continuity", BUDGET_MODULES),
])
def test_faculty_runtime_drift_is_detected_even_if_pip_record_also_changed(tmp_path, mode, required):
    # The application wheel, not an installed RECORD, authenticates every editor asset.
    base = tmp_path.resolve()
    app = base / "inspect.pyz"
    builder["build"](app, **{mode: True})
    checker = base / "python_env.py"
    with zipfile.ZipFile(app) as tool:
        checker.write_bytes(tool.read("installation_review/python_env.py"))
    inspect = runpy.run_path(str(checker))["inspect"]
    fixtures = runpy.run_path(str(Path(__file__).with_name("test_installation_review_python.py")))
    venv = base / ".venv"
    site = venv / "lib/python3.12/site-packages"
    fixtures["_install"](site, "demo-lib", "2.0", {"demo_lib/__init__.py": b""})
    files = {name.removeprefix("src/"): (SCRIPTS.parent / name).read_bytes() for name in required}
    files["autograde/__init__.py"] = b"raise RuntimeError('never import')"

    def install(payload):
        return fixtures["_install"](site, "school-autograde", "0.1.0", payload)

    wheel = fixtures["_build"](install(files))

    def status():
        return next(item["status"] for item in inspect(venv, fixtures["PINS"], wheel) if item["first_party"])

    assert status() == "present"
    for name in sorted(required):
        path = name.removeprefix("src/")
        (site / path).unlink()
        assert status() == "mismatch"
        install({**files, path: b"changed editor"})
        assert status() == "mismatch"
        install(files)
        assert status() == "present"


@pytest.mark.parametrize(("mode", "release", "pin"), [
    ("semester", "R10.22", "23f6801483cf242c9c9b06d29d9c11912bea3129174ee2d6ca828fb84c4fec70"),
    ("opening", "R10.23", "f7edc8796c2a6e48c7d2157b5abbe3e0cd86b288dd45f557399a795d6a604c99"),
    ("browser", "R10.32", "7d2c12db8f0af030da37e2b9d77adc82e7ecd1b98a8f7051f7b25d20886106e5"),
    ("browser_setup", "R10.34", "eb33d4385a05abd1831bcbed01c1a385857abedb263d504c2fdd2101d76227a9"),
    ("faculty_editor", "R10.35", builder["FACULTY_EDITOR_KIT"]),
    ("draft_editor", "R10.36", builder["DRAFT_EDITOR_KIT"]),
    ("verified_stop", "R10.37", builder["VERIFIED_STOP_KIT"]),
    ("faculty_studio", "R10.38", builder["STUDIO_KIT"]),
    ("semester_check", "R10.39", builder["SEMESTER_CHECK_KIT"]),
    ("receipt_recovery", "R10.40", "de1d7cd37e43acb28ffb517458fa2f16b9617b2b275ad06172ce23340dad7e54"),
    ("resume_practice", "R10.41", "b366d72ac9eeeec0a0398a2a471b9802202832b58af788bf35089c7497932844"),
    ("cafe_review", "R10.42", "1d089cfe8f484e0608f8362d008e795b9a0929de846954757d7a1ca9943eb2f5"),
    ("grade_continuity", "R10.47", "40173da9e1d9fa5b4f6327c9431aeb7dff69e3a7f1911bb1321bad63f4b44b9d"),
    ("grading_budget", "R10.48", "2aaa94aa7a026416c1c536a8cfa6365533830664dbe52ed04eb11571ec7ee895"),
    ("student_continuity", "R10.48.1", "e7b921160a03e1a2ced11b39f750ae249bb72a4edf711aed16cf850988775d30"),
])
def test_semester_inspector_requires_the_pinned_archive_and_complete_wheel(tmp_path, monkeypatch, mode, release, pin):
    base = tmp_path.resolve()
    app = base / "inspect.pyz"
    builder["build"](app, **{mode: True})
    # Import only the reviewed tool, never a file from the reference being checked.
    tool = base / "inspector.py"
    with zipfile.ZipFile(app) as package:
        tool.write_bytes(package.read("installation_review/kit.py"))
    inspector = runpy.run_path(str(tool))
    read = inspector["read_kit"]
    assert inspector["approved_archives"]() == ((release, pin),)
    with pytest.raises(ValueError, match="wrong release archive"):
        read(app)
    modules = set(inspector["CASE_MODULES"])
    assert {"src/autograde/instructor_semester_picker.py", "src/autograde/python_semester.py",
            "src/autograde/workshops/python_semester.json"} <= modules
    # Exercise the post-pin comparison with a synthetic lab and synthetic archives.
    monkeypatch.setitem(read.__globals__, "_check_lab", lambda data: None)
    cases = ["none", "missing-module", "missing-lesson", "changed-lesson", "changed-shared"]
    budget = mode in ("grading_budget", "student_continuity")
    continuity = mode == "grade_continuity" or budget
    cafe = mode == "cafe_review" or continuity
    resume = mode == "resume_practice" or cafe
    semester_check = mode in ("semester_check", "receipt_recovery") or resume
    studio = mode == "faculty_studio" or semester_check
    stop = mode == "verified_stop" or studio
    draft = mode == "draft_editor" or stop
    editor = mode == "faculty_editor" or draft
    browser_setup = mode == "browser_setup" or editor
    browser = mode == "browser" or browser_setup
    if mode == "opening" or browser:
        assert {"src/autograde/instructor_draft_browser.py", "src/autograde/instructor_results_query.py",
                "src/autograde/instructor_assignment_catalog.py", "src/autograde/classroom_state.py",
                "src/autograde/classroom_commands.py"} <= modules
        cases.append("missing-results")
    if browser:
        assert {"src/autograde/python_web_submission.py", "src/autograde/python_web_policy.py",
                "src/autograde/student_portal_api.py", "src/autograde/python_lab_sharing.py"} <= modules
        assets = set(inspector["BROWSER_ASSETS"])
        assert {"web/src/app/python-lab/frame/route.ts", "web/src/proxy.ts",
                "web/src/features/student/PracticeEditor.tsx", "web/src/features/student/pythonRunner.ts",
                "web/src/features/student/PythonSubmission.tsx", "web/src/features/student/webSubmission.ts"} <= assets
        cases += ["missing-web", "changed-web", "extra-module", "changed-frame", *sorted(assets)]
    if browser_setup:
        assert SETUP_MODULES <= modules and SETUP_ASSETS <= assets
        cases += sorted(SETUP_MODULES)
    required = set()
    web_changes = SETUP_ASSETS
    if editor:
        faculty = DRAFT_FILES if draft else FACULTY_FILES
        if studio:
            faculty = faculty | STUDIO_ASSETS
            assert STUDIO_MODULE in modules
            required.add(STUDIO_MODULE)
        if semester_check:
            assert set(inspector["SEMESTER_CHECK_ASSETS"]) == CHECK_ASSETS
            assert CHECK_MODULES | CHECK_ASSETS <= modules
            required |= CHECK_MODULES | CHECK_ASSETS
            cases.append("unexpected-checker")
            cases.extend("corrupt:" + name for name in sorted(CHECK_MODULES | CHECK_ASSETS))
        assert set(inspector["FACULTY_FILES"]) == faculty <= modules
        required |= faculty
        if draft:
            assert DRAFT_MODULES <= modules and SHARED_PC_ASSETS <= assets
            required |= DRAFT_MODULES
            web_changes = SETUP_ASSETS | SHARED_PC_ASSETS
        if stop:
            assert PORTAL_CHILD in modules and set(inspector["STOP_SCRIPTS"]) == STOP_SCRIPTS
            required.add(PORTAL_CHILD)
            cases.extend(sorted(STOP_SCRIPTS))
            cases.extend("corrupt:" + name for name in sorted(STOP_SCRIPTS))
        if mode == "receipt_recovery" or resume:
            assert RECEIPT_MODULES <= modules and RECEIPT_ASSETS <= assets
            markers = inspector["RECEIPT_MARKERS"]
            expected = RECEIPT_MODULES | RECEIPT_ASSETS | {"scripts/deploy/upgrade_compatibility.py"}
            if resume:
                assert RESUME_ASSETS <= assets and inspector["NOTICE_FILE"] == NOTICE_FILE
                expected |= RESUME_ASSETS
                web_changes |= RESUME_ASSETS
                cases.append("substituted-notices")
            if cafe:
                assert CAFE_MODULES | {CAFE_BANK} <= modules
                assert inspector["CAFE_BANK"] == CAFE_BANK
                assert inspector["CAFE_DIGEST"] == "fc37fa27ad3f11b4b349cf77bfbf4a6c832154feb968599ad38d89cf4ddbfd3b"
                assert b"cafe-review-r10.41-r10.42" in markers["scripts/deploy/upgrade_compatibility.py"]
                expected |= CAFE_MODULES | {"scripts/deploy/deploy.py"}
                required |= CAFE_MODULES | {CAFE_BANK}
                cases.append("substituted-bank")
                cases.extend("corrupt:" + name for name in sorted(CAFE_MODULES | {CAFE_BANK}))
            if continuity:
                if budget:
                    if mode == "student_continuity":
                        assert inspector["MANIFEST_SHA256"] == "cd66b111eb592e7f0d7fe431841d0886ae05be31b42ae519b907bd8b85a724fa"
                        student = "web/src/features/student/"
                        expected.add(student + "student.module.css")
                        assert b"props.onDraft(selected.preview, next.lesson.starter)" in markers[student + "PracticeLaunch.tsx"]
                        assert b"draft?.pendingRequest === requestId" in markers[student + "StudentPortal.tsx"]
                        assert b"props.onAccepted(receipt, id)" in markers[student + "PythonSubmission.tsx"]
                        assert b".draftShelf" in markers[student + "student.module.css"]
                    else:
                        assert inspector["MANIFEST_SHA256"] == "7d520ee30984f75cd1078081cbef7fcf937f6d3a90fa1085c88ed91d3811e039"
                    assert inspector["WHEEL_SHA256"] == "9aa4d555ab1edd3c6d29592785ddd554aebe3c98740a1ac5361f064ea44c4431"
                    assert BUDGET_MODULES <= modules
                    assert b"grading-budget-r10.47-r10.48" in markers["scripts/deploy/upgrade_compatibility.py"]
                    assert b"requires_r1047_recipe_check" in markers["scripts/deploy/upgrade_release.py"]
                    assert b"require_full_budget=True" in markers["src/autograde/fixed_stdio_grader.py"]
                    assert b"latest_only=True" in markers["src/autograde/grading_recovery.py"]
                    required |= BUDGET_MODULES
                    expected |= BUDGET_MODULES | {"scripts/deploy/upgrade_release.py"}
                    cases.extend("corrupt:" + name for name in sorted(BUDGET_MODULES))
                else:
                    assert inspector["MANIFEST_SHA256"] == "c62814367e16d3d30500fa40f7f90abdaf9f3b458c4ca37679ea565ab32a0204"
                    assert inspector["WHEEL_SHA256"] == "10b5b4c58aa141866351297269fd052ce4e7cd2258438d728520a02e17cc3e2f"
                assert CONTINUITY_MODULES <= modules and CONTINUITY_ASSETS <= assets
                assert b"grade-continuity-r10.46-r10.47" in markers["scripts/deploy/upgrade_compatibility.py"]
                expected |= CONTINUITY_MODULES | CONTINUITY_ASSETS
                required |= CONTINUITY_MODULES
                web_changes |= CONTINUITY_ASSETS
                cases.extend(["wrong-manifest-pin", "wrong-wheel-pin", "wrong-wheel-receipt"])
                cases.extend("corrupt:" + name for name in sorted(CONTINUITY_MODULES | CONTINUITY_ASSETS))
            assert set(markers) == expected
            required |= RECEIPT_MODULES
            web_changes |= RECEIPT_ASSETS
            cases.extend("corrupt:" + name for name in sorted(RECEIPT_MODULES | RECEIPT_ASSETS))
            cases.extend(f"unmarked:{name}:{index}" for name, tokens in markers.items() for index in range(len(tokens)))
        # A matched source and wheel that both omitted a required asset must also fail.
        cases += [*sorted(required), "unexpected-faculty"]
        cases += [f"{change}:{name}" for name in sorted(required) for change in ("omit", "replace")]
    for damage in dict.fromkeys(cases):
        def fixture(name, original):
            # Keep hashes and the wheel consistent when a required recovery marker is missing.
            if cafe and name == CAFE_BANK:
                if damage == "substituted-bank":
                    return b"{}"
                return (SCRIPTS.parent / name).read_bytes()
            if resume and name == NOTICE_FILE:
                if damage == "substituted-notices":
                    return b"[]"
                return (SCRIPTS.parent / name).read_bytes()
            tokens = inspector.get("RECEIPT_MARKERS", {}).get(name, ())
            return b"\n".join([original] + [token for index, token in enumerate(tokens)
                                            if damage != f"unmarked:{name}:{index}"])

        contents = {name: fixture(name, b"original") for name in modules | {"src/autograde/assignment_admin.py"}}
        if damage in SETUP_MODULES | required:
            del contents[damage]
        if damage == "unexpected-faculty":
            contents["src/autograde/workshops/faculty/unapproved.js"] = b"unexpected"
        if damage == "unexpected-checker":
            contents["src/autograde/workshops/semester/unapproved.js"] = b"unexpected"
        if damage == "missing-module":
            del contents["src/autograde/instructor_semester_picker.py"]
        if damage == "missing-results":
            del contents["src/autograde/instructor_results_query.py"]
        if damage == "missing-web":
            del contents["src/autograde/python_web_submission.py"]
        packed = io.BytesIO()
        with zipfile.ZipFile(packed, "w") as wheel:
            for name, data in contents.items():
                if damage == "omit:" + name or (damage == "missing-lesson" and name.endswith("python_semester.json")):
                    continue
                if (damage == "replace:" + name
                        or (damage == "changed-web" and name.endswith("python_web_submission.py"))
                        or (damage == "changed-lesson" and name.endswith("python_semester.json"))
                        or (damage == "changed-shared" and name.endswith("assignment_admin.py"))):
                    data = b"other"
                wheel.writestr(name.removeprefix("src/"), data)
            if damage == "extra-module":
                wheel.writestr("autograde/unexpected.py", b"unexpected")
        if browser:
            contents.update({name: fixture(name, b"browser source") for name in assets if name != damage})
        if stop:
            contents.update({name: fixture(name, b"deployment source") for name in STOP_SCRIPTS if name != damage})
        contents.update({inspector["LAB"]: b"lab", "release/kit.whl": packed.getvalue(),
                         "release/server-requirements.txt": b"", "web/package.json": b"{}",
                         "web/package-lock.json": b"{}"})
        manifest = json.dumps({name: sha256(data).hexdigest() for name, data in contents.items()}).encode()
        receipt = dict(schema="autograde.python-installation.v1", manifest_sha256=sha256(manifest).hexdigest(),
                       source_commit="f" * 40, source_files=len(contents), trial=True, production_approved=False)
        if continuity:
            # Supply independent test pins so the synthetic archive reaches the
            # post-pin checks. A self-consistent but unapproved pair must fail.
            wheel_pin = sha256(packed.getvalue()).hexdigest()
            receipt["wheel_sha256"] = "0" * 64 if damage == "wrong-wheel-receipt" else wheel_pin
            monkeypatch.setitem(read.__globals__, "MANIFEST_SHA256",
                                "0" * 64 if damage == "wrong-manifest-pin" else receipt["manifest_sha256"])
            monkeypatch.setitem(read.__globals__, "WHEEL_SHA256",
                                "0" * 64 if damage == "wrong-wheel-pin" else wheel_pin)
        entries = {"source/" + name: data for name, data in contents.items()}
        if damage == "changed-frame":
            entries["source/web/src/app/python-lab/frame/route.ts"] = b"changed after manifest"
        if damage.startswith("corrupt:"):
            entries["source/" + damage.removeprefix("corrupt:")] = b"changed after manifest"
        entries["source/" + inspector["_MANIFEST"]] = manifest
        entries["RELEASE.json"] = json.dumps(receipt).encode()
        archive = base / "fixture.tar.gz"
        with tarfile.open(archive, "w:gz") as output:
            for name, raw in entries.items():
                entry = tarfile.TarInfo(inspector["_PREFIX"] + name)
                entry.size = len(raw)
                output.addfile(entry, io.BytesIO(raw))
        monkeypatch.setitem(read.__globals__, "KIT_SHA256", sha256(archive.read_bytes()).hexdigest())
        if damage == "none":
            reference = read(archive)
            assert reference.release == release
            if browser_setup:
                # The inspector checks the installed source against the approved
                # archive even when the installed manifest still looks correct.
                source = base / "installed" / "source"
                for name, data in entries.items():
                    if name.startswith("source/"):
                        path = source.parent / name
                        path.parent.mkdir(parents=True, exist_ok=True)
                        path.write_bytes(data)
                assert inspector["changes"](source, reference) == []
                changed = SETUP_MODULES | required
                if stop:
                    changed |= STOP_SCRIPTS
                for name in changed:
                    (source / name).write_bytes(b"changed server")
                for name in web_changes:
                    (source / name).unlink()
                assert inspector["changes"](source, reference) == sorted(changed | web_changes)
                for name in changed | web_changes:
                    (source / name).write_bytes(contents[name])
                assert inspector["changes"](source, reference) == []
        else:
            with pytest.raises(ValueError):
                read(archive)


@pytest.mark.parametrize("mode", ["recovery", "semester", "opening", "browser", "renewal",
                                  "browser_setup", "faculty_editor", "draft_editor", "verified_stop", "faculty_studio",
                                  "semester_check", "receipt_recovery", "resume_practice", "cafe_review",
                                  "grade_continuity", "grading_budget", "student_continuity"])
def test_recovery_build_refuses_unreviewed_base_even_when_syntactically_valid(tmp_path, mode):
    base = tmp_path.resolve()
    for name in builder["SOURCES"]:
        (base / name).write_bytes((SCRIPTS / "installation_review" / name).read_bytes())
    with (base / "cli.py").open("ab") as code:
        code.write(b"\n# changed\n")
    with pytest.raises(ValueError, match="reviewed base inspector"):
        builder["build"](base / "inspect.pyz", source=base, **{mode: True})
    assert not (base / "inspect.pyz").exists()


@pytest.mark.parametrize(("mode", "release"), [
    ("", "R10.10"), ("semester", "R10.22"), ("opening", "R10.23"), ("browser", "R10.32"),
])
def test_review_zip_excludes_unrelated_files_and_only_accepts_the_checked_trial(review, monkeypatch, mode, release):
    package = builder["build_review"]
    options = {mode: True} if mode else {}
    pin_prefix = mode.upper() + "_" if mode else ""

    def create(output, archive, reports):
        return package(output, archive, reports, **options)

    base = review.base
    files = {"inventory.json": b"{}", "index.html": b"synthetic"}
    for section in ("installed", "differences", "restored"):
        folder = base / section
        folder.mkdir()
        entries = dict(files)
        if mode == "browser":
            clean = section != "differences"
            entries["inventory.json"] = json.dumps({
                "passed": clean, "source_count": 343, "changed_sources": [] if clean else ["a", "b", "c", "d"],
                "components": [{"status": "present" if clean else "mismatch"}, {"status": "optional_absent"}],
            }).encode()
        if section != "differences":
            entries["components.cdx.json"] = b"{}"
        for name, content in entries.items():
            (folder / name).write_bytes(content)
        checks = "".join(f"{sha256(data).hexdigest()}  {name}\n" for name, data in entries.items()).encode()
        (folder / "SHA256SUMS").write_bytes(checks)
        pin = "DIFFERENCES" if section == "differences" else "INSTALLED"
        monkeypatch.setitem(package.__globals__, pin_prefix + pin, sha256(checks).hexdigest())
        (folder / "private.csv").write_text("NOT-FOR-EXPORT")
    reference = vars(review.kit) | {"KIT_SHA256": sha256(review.archive.read_bytes()).hexdigest()}
    monkeypatch.setitem(package.__globals__, "runpy", SimpleNamespace(run_path=lambda path: reference))
    if mode:
        with pytest.raises(ValueError, match="only one"):
            package(base / "rejected.zip", review.archive, base, semester=True, opening=True)
        with pytest.raises(ValueError, match="matching trial installer"):
            create(base / f"Autograde-Installation-Review-{release}.zip", review.archive, base)
        monkeypatch.setitem(package.__globals__, pin_prefix + "KIT", reference["KIT_SHA256"])
    filename = f"Autograde-Installation-Review-{release}.zip"
    output = base / filename
    verify = base / "repeat" / filename
    verify.parent.mkdir()
    first = create(output, review.archive, base)
    assert first == create(verify, review.archive, base) and output.read_bytes() == verify.read_bytes()
    assert first["files"] == 11 and first["size"] == output.stat().st_size
    assert first["sha256"] == sha256(output.read_bytes()).hexdigest()
    with zipfile.ZipFile(output) as archive:
        prefix = output.stem + "/"
        entries = {name.removeprefix(prefix): archive.read(name) for name in archive.namelist()}
        assert release.encode() in entries["START.html"]
        if mode:
            assert b"R10.10" not in entries["START.html"]
            assert b"@OPENING@" not in entries["START.html"] and b"@RELEASE@" not in entries["START.html"]
            assert ("제출 1명, 미제출 0명".encode() in entries["START.html"]) == (mode == "opening")
            # The inspector must refer to the synthetic installer used by this fixture.
            assert reference["KIT_SHA256"].encode() in entries["Autograde-Inspect.pyz"]
        if mode == "browser":
            page = entries["START.html"].decode()
            assert "원본 343개" in page and "원본 4개와 패키지 1개 차이" in page
            assert "브라우저에서 실습" in page and "322개" not in page
            assert 'href="installed/components.cdx.json"' in page
            assert 'href="differences/index.html"' in page and "--output my-review" in page
        assert "installed/components.cdx.json" in entries and "differences/components.cdx.json" not in entries
        assert not any("private.csv" in name or "restored/" in name for name in entries)
        assert b"NOT-FOR-EXPORT" not in b"".join(entries.values())
        sums = entries.pop("SHA256SUMS").decode().splitlines()
        assert {name: digest for row in sums for digest, name in [row.split("  ")]} == {
            name: sha256(data).hexdigest() for name, data in entries.items()}
    with pytest.raises(ValueError):
        create(output, review.archive, base)
    verify.unlink()
    for target in ("differences/index.html", "restored/SHA256SUMS", "installed/inventory.json", "kit.tar.gz"):
        path = base / target
        original = path.read_bytes()
        path.write_bytes(original + b"changed")
        with pytest.raises(ValueError):
            create(verify, review.archive, base)
        assert not verify.exists()
        path.write_bytes(original)
