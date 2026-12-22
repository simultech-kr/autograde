"""Check release selection and reproducibility without building a wheel or starting services."""
import hashlib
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


SCRIPT = Path(__file__).resolve().parents[2] / "scripts/build_python_institution.py"
FACULTY = {"src/autograde/python_faculty.py"} | {
    f"src/autograde/workshops/faculty/{name}"
    for name in ("editor.html", "author_archive.js", "author_assessment.js", "author_read.js", "author_draft.js")
}
STUDIO = {"src/autograde/python_faculty_studio.py"} | {
    f"src/autograde/workshops/faculty/{name}"
    for name in ("faculty_studio.css", "faculty_studio.js", "faculty_studio.html",
                 "faculty_student_export.js", "studio_runner.js", "studio_notices.json")
}
CHECK_ASSETS = {"src/autograde/semester_check.py"} | {
    f"src/autograde/workshops/semester/{name}"
    for name in ("check.html", "check.css", "check.js", "worker.js", "zip.js", "reconcile.js")
}
CHECK_FILES = CHECK_ASSETS | {
    "src/autograde/instructor_submission_downloads.py", "src/autograde/instructor_semester_web.py",
    "src/autograde/platform_http.py",
}
IMPORT_MODULES = {f"src/autograde/{name}.py" for name in (
    "python_term_archive", "python_term_import", "instructor_term_import", "instructor_term_import_browser",
)}
IMPORT_FILES = IMPORT_MODULES | {f"src/autograde/{name}.py" for name in (
    "instructor_web", "platform_http", "instructor_upload", "instructor_navigation", "assignment_admin",
    "student_materials", "instructor_browser", "instructor_page", "course_labels",
    "platform_auth", "platform_service", "platform_state",
)}
GUIDANCE = {f"web/src/features/student/{name}" for name in (
    "SubmissionDeadline.tsx", "PracticeEditor.tsx", "PracticeLaunch.tsx", "PythonSubmission.tsx",
    "StudentPortal.tsx", "student.module.css",
)} | {"src/autograde/instructor_browser.py", "src/autograde/instructor_check_feedback.py"}
REPORT_ASSETS = {f"src/autograde/{name}.py" for name in ("instructor_reports", "lab_reports", "report_git")} | {
    f"web/src/features/student/{name}" for name in ("LabReport.tsx", "report.ts", "report.module.css")
}
REPORT_MARKERS = {f"src/autograde/{name}.py" for name in (
    "course_admin", "course_privacy_archive", "instructor_web", "student_portal_api", "platform_http",
    "instructor_navigation", "instructor_portal",
)} | {f"web/src/features/student/{name}" for name in ("StudentPortal.tsx", "StudentScores.tsx", "model.ts", "client.ts")}
REPORT_MARKERS.add("web/src/lib/contracts/instructor.ts")
REPORTS = REPORT_ASSETS | REPORT_MARKERS | {f"src/autograde/{name}.py" for name in (
    "platform_state", "student_portal_data", "student_portal", "student_attempt_view", "published_grade",
    "instructor_web_api", "instructor_design",
)} | {"web/src/features/student/PracticeEditor.tsx", "web/src/features/student/student.module.css",
      "web/src/components/InstructorUI.tsx", "web/src/features/navigation.ts"}
REPORT_SERVER = {name for name in REPORTS if name.startswith("src/")}


@pytest.fixture
def kit(monkeypatch):
    # The CLI prepends its sibling deployment scripts to sys.path.
    monkeypatch.setattr(sys, "path", sys.path.copy())
    return SimpleNamespace(**runpy.run_path(str(SCRIPT)))


def test_staging_requires_the_reviewed_student_archive(tmp_path, kit, monkeypatch):
    from autograde import python_lab_browser
    assert kit.deploy.PYTHON_LAB_SHA256 == python_lab_browser.PACKAGE_SHA256
    assert kit.deploy.PYTHON_LAB == "release/" + python_lab_browser.PACKAGE
    example = tmp_path.resolve() / "example.zip"
    example.write_bytes(b"unverified")
    with pytest.raises(ValueError, match="reviewed"):
        kit.browser_package(tmp_path, example)
    monkeypatch.setattr(kit.deploy, "PYTHON_LAB_SHA256", hashlib.sha256(example.read_bytes()).hexdigest())
    assert kit.browser_package(tmp_path, example) == example


@pytest.fixture
def checkout(tmp_path, monkeypatch, kit):
    # Keep even a test invoked from a Git hook confined to the disposable repository.
    for key in tuple(os.environ):
        if key.startswith("GIT_"):
            monkeypatch.delenv(key)
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", os.devnull)
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    root = tmp_path.resolve() / "checkout"
    root.mkdir()
    inputs = REPORTS | FACULTY | STUDIO | CHECK_FILES | IMPORT_FILES | GUIDANCE | kit.deploy.REQUIRED_RELEASE_FILES | kit.deploy.UPGRADE_FILES | kit.deploy.WEB_SUBMISSION_FILES | kit.deploy.BROWSER_PRACTICE_FILES | {
        "src/autograde/student_portal_api.py", kit.deploy.CAFE_BANK,
        "src/autograde/instructor_web.py", "src/autograde/instructor_semester_picker.py",
        "src/autograde/python_semester.py", "src/autograde/workshops/python_semester.json",
        "uv.lock", "scripts/deploy/macos.sh", "scripts/deploy/windows.ps1",
    }
    excluded = {"web/.env.local", "web/credentials.json", "src/student_roster.csv", "scripts/deploy/site.json"}
    for name in inputs | excluded:
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(name.encode())

    def git(*args):
        return subprocess.check_output(["git", *args], cwd=root, text=True).strip()

    git("init", "-q")
    git("add", ".")
    git("-c", "user.name=Test", "-c", "user.email=test@example.invalid", "commit", "-qm", "fixture")
    return root, inputs, git("rev-parse", "HEAD")


def test_snapshot_selects_only_release_inputs_and_marks_local_changes(kit, checkout):
    root, inputs, commit = checkout
    expected = {name: hashlib.sha256(name.encode()).hexdigest() for name in inputs}
    assert kit.snapshot(root, trial=False) == (expected, commit, False)

    (root / "web/student.txt").write_bytes(b"private")
    extra = "web/tests/student-client-retry.test.ts"
    for name in ("README.md", extra):
        (root / name).write_bytes(b"trial")
        expected[name] = hashlib.sha256(b"trial").hexdigest()
    with pytest.raises(ValueError, match="--trial"):
        kit.snapshot(root, trial=False)
    assert kit.snapshot(root, trial=True) == (expected, commit, True)


@pytest.mark.parametrize("subset", ["TERM_FILES", "WEB_SUBMISSION_FILES", "BROWSER_PRACTICE_FILES", "GUIDANCE_FILES", "REPORT_FILES",
                                     "FACULTY_FILES", "FACULTY_STUDIO_FILES", "SEMESTER_CHECK_FILES", "TERM_IMPORT_FILES"])
def test_trial_selects_only_reviewed_inputs_before_their_first_commit(kit, checkout, subset):
    root, inputs, _ = checkout
    new_files = getattr(kit.deploy, subset)
    if subset == "FACULTY_FILES":
        assert new_files == FACULTY
    if subset == "FACULTY_STUDIO_FILES":
        assert new_files == STUDIO
    if subset == "SEMESTER_CHECK_FILES":
        assert new_files == CHECK_FILES
    if subset == "TERM_IMPORT_FILES":
        assert new_files == IMPORT_FILES
    if subset == "GUIDANCE_FILES":
        assert new_files == GUIDANCE
    if subset == "REPORT_FILES":
        assert new_files == REPORTS
    subprocess.run(["git", "rm", "--cached", "--quiet", "--", *new_files], cwd=root, check=True)
    (root / "src/autograde/workshops/private.json").write_bytes(b"private")
    files, _, dirty = kit.snapshot(root, trial=True)
    assert dirty and set(files) == inputs
    for name in new_files:
        path = root / name
        path.unlink()
        with pytest.raises(ValueError, match="Missing release inputs") as caught:
            kit.snapshot(root, trial=True)
        assert name in str(caught.value)
        path.write_bytes(name.encode())


@pytest.mark.parametrize("marker", ["unlisted", *sorted(GUIDANCE - {
    "web/src/features/student/StudentPortal.tsx", "web/src/features/student/student.module.css",
    "web/src/features/student/SubmissionDeadline.tsx",
})])
def test_deadline_component_required_only_for_new_portals(kit, checkout, marker):
    root, _, _ = checkout
    deploy = kit.deploy
    manifest, _, _ = kit.snapshot(root, trial=False)
    manifest.pop(deploy.SUBMISSION_DEADLINE)
    if marker != "unlisted":
        (root / deploy.SUBMISSION_DEADLINE).unlink()
        (root / marker).write_bytes((SCRIPT.parents[1] / marker).read_bytes())
        manifest[marker] = kit.sha(root / marker)
    deploy.write_json(root / deploy.EXPORT_MANIFEST, manifest)
    for installed in (False, True):
        with pytest.raises(ValueError, match="SubmissionDeadline"):
            deploy.source_files(root, installed_snapshot=installed)


def test_cannot_install_browser_practice_without_the_isolated_frame(kit, checkout):
    root, _, _ = checkout
    deploy = kit.deploy
    manifest, _, _ = kit.snapshot(root, trial=False)
    manifest.pop("web/src/app/python-lab/frame/route.ts")
    deploy.write_json(root / deploy.EXPORT_MANIFEST, manifest)
    with pytest.raises(ValueError, match="release source is incomplete"):
        deploy.source_files(root)


@pytest.mark.parametrize("missing", [*sorted(FACULTY), "all"])
def test_editor_route_requires_complete_sources_even_when_absences_are_manifested(kit, checkout, missing):
    root, _, _ = checkout
    deploy = kit.deploy
    manifest, _, _ = kit.snapshot(root, trial=False)
    # A route with all its editor imports and assets stripped from the
    # manifest is still an editor release, not an earlier server snapshot.
    web = "src/autograde/instructor_web.py"
    (root / web).write_bytes(b"from . import python_faculty")
    manifest[web] = kit.sha(root / web)
    for name in FACULTY if missing == "all" else {missing}:
        manifest.pop(name)
        (root / name).unlink()
    deploy.write_json(root / deploy.EXPORT_MANIFEST, manifest)
    for installed in (False, True):
        with pytest.raises(ValueError, match="release source is incomplete"):
            deploy.source_files(root, installed_snapshot=installed)


@pytest.mark.parametrize("marker", ["route", "unlisted", *sorted(STUDIO)])
def test_studio_route_or_any_single_asset_requires_the_full_studio(kit, checkout, marker):
    root, _, _ = checkout
    deploy = kit.deploy
    manifest, _, _ = kit.snapshot(root, trial=False)
    web = "src/autograde/instructor_web.py"
    if marker == "route":
        (root / web).write_bytes(b"from . import python_faculty_studio")
        manifest[web] = kit.sha(root / web)
    for name in STUDIO - {marker}:
        manifest.pop(name)
        if marker != "unlisted":
            (root / name).unlink()
    deploy.write_json(root / deploy.EXPORT_MANIFEST, manifest)
    for installed in (False, True):
        with pytest.raises(ValueError, match="release source is incomplete") as caught:
            deploy.source_files(root, installed_snapshot=installed)
        assert all(name in str(caught.value) for name in STUDIO - {marker})


@pytest.mark.parametrize("marker", [
    "route", "inventory", "dispatcher", "package", "unlisted", *sorted(CHECK_ASSETS),
])
def test_semester_checker_markers_require_all_sources(kit, checkout, marker):
    root, _, _ = checkout
    deploy = kit.deploy
    manifest, _, _ = kit.snapshot(root, trial=False)
    references = {
        "route": ("src/autograde/instructor_semester_web.py", b"from . import semester_check"),
        "inventory": ("src/autograde/instructor_submission_downloads.py", b"autograde.semester-files.v1"),
        "dispatcher": ("src/autograde/platform_http.py", rb"submissions\.zip|check\.html"),
        "package": ("pyproject.toml", b"workshops/semester/check.js"),
    }
    if marker in references:
        source, content = references[marker]
        (root / source).write_bytes(content)
        manifest[source] = kit.sha(root / source)
    for name in CHECK_ASSETS - {marker}:
        manifest.pop(name)
        if marker != "unlisted":
            (root / name).unlink()
    deploy.write_json(root / deploy.EXPORT_MANIFEST, manifest)
    for installed in (False, True):
        with pytest.raises(ValueError, match="release source is incomplete") as caught:
            deploy.source_files(root, installed_snapshot=installed)
        assert all(name in str(caught.value) for name in CHECK_ASSETS - {marker})


@pytest.mark.parametrize("origin", ["pyproject.toml", "src/autograde/python_workshop.py"])
def test_cafe_marker_requires_listed_source_data(kit, checkout, origin):
    root, _, _ = checkout
    manifest, _, _ = kit.snapshot(root, trial=False)
    (root / origin).write_bytes(b'workshops/python_cafe.json')
    manifest[origin] = kit.sha(root / origin)
    manifest.pop(kit.deploy.CAFE_BANK)
    kit.deploy.write_json(root / kit.deploy.EXPORT_MANIFEST, manifest)
    for installed in (False, True):
        with pytest.raises(ValueError, match="python_cafe"):
            kit.deploy.source_files(root, installed_snapshot=installed)


@pytest.mark.parametrize("marker", [
    "unlisted", *sorted(IMPORT_MODULES), "src/autograde/instructor_web.py", "src/autograde/platform_http.py",
    "src/autograde/instructor_upload.py", "src/autograde/instructor_navigation.py", "src/autograde/assignment_admin.py",
    "config/nginx-autograde-portal.conf.example",
])
def test_import_cannot_appear_to_be_an_older_release_by_pruning_the_manifest(kit, checkout, marker):
    root, _, _ = checkout
    deploy = kit.deploy
    manifest, _, _ = kit.snapshot(root, trial=False)
    if marker not in IMPORT_MODULES and marker != "unlisted":
        # Exercise each marker independently using the actual current source.
        (root / marker).write_bytes((SCRIPT.parents[1] / marker).read_bytes())
        manifest[marker] = kit.sha(root / marker)
    for name in IMPORT_MODULES - {marker}:
        manifest.pop(name)
        if marker != "unlisted":
            (root / name).unlink()
    deploy.write_json(root / deploy.EXPORT_MANIFEST, manifest)
    for installed in (False, True):
        with pytest.raises(ValueError, match="release source is incomplete") as caught:
            deploy.source_files(root, installed_snapshot=installed)
        assert all(name in str(caught.value) for name in IMPORT_MODULES - {marker})


@pytest.mark.parametrize("marker", ["unlisted", *sorted(REPORT_ASSETS | REPORT_MARKERS)])
def test_partial_report_release_cannot_pass_as_an_earlier_portal(kit, checkout, marker):
    root, _, _ = checkout
    deploy = kit.deploy
    manifest, _, _ = kit.snapshot(root, trial=False)
    if marker in REPORT_MARKERS:
        (root / marker).write_bytes((SCRIPT.parents[1] / marker).read_bytes())
        manifest[marker] = kit.sha(root / marker)
    for name in REPORT_ASSETS - {marker}:
        manifest.pop(name)
        if marker != "unlisted":
            (root / name).unlink()
    deploy.write_json(root / deploy.EXPORT_MANIFEST, manifest)
    for installed in (False, True):
        with pytest.raises(ValueError, match="release source is incomplete") as caught:
            deploy.source_files(root, installed_snapshot=installed)
        assert all(name in str(caught.value) for name in REPORT_ASSETS - {marker})


@pytest.mark.parametrize("missing", sorted(CHECK_FILES | IMPORT_FILES | REPORTS))
def test_semester_rejects_manifest_missing_any_single_file(kit, checkout, missing):
    root, _, _ = checkout
    manifest, _, _ = kit.snapshot(root, trial=False)
    manifest.pop(missing)
    (root / missing).unlink()
    kit.deploy.write_json(root / kit.deploy.EXPORT_MANIFEST, manifest)
    for installed in (False, True):
        with pytest.raises(ValueError, match="release source is incomplete") as caught:
            kit.deploy.source_files(root, installed_snapshot=installed)
        assert missing in str(caught.value)


@pytest.mark.parametrize("fault", [
    None, "before_editor", "before_studio", "missing", "duplicate", "wrong_base", "mismatch", "invalid", "web",
    "missing_js", "changed_js", "changed_js_source", "duplicate_js",
    "missing_studio", "duplicate_studio", "unlisted_studio", *sorted(STUDIO),
    "before_checker", "unlisted_checker", "missing_checker", "duplicate_checker", *sorted(CHECK_FILES | IMPORT_FILES | REPORT_SERVER),
    "before_cafe", "unlisted_cafe", "missing_cafe", "changed_cafe", "changed_workshop",
    "before_import", "unlisted_import", "missing_import", "duplicate_import",
    "before_guidance", "changed_feedback", "before_reports", "unlisted_report", "missing_report", "duplicate_report",
])
def test_export_checks_the_wheel_against_both_lesson_files_and_the_picker(kit, checkout, monkeypatch, fault):
    root, _, _ = checkout
    deploy = kit.deploy
    manifest, _, _ = kit.snapshot(root, trial=False)
    if fault in ("before_reports", "unlisted_report"):
        for name in REPORT_ASSETS:
            manifest.pop(name)
            (root / name).unlink()
    if fault == "before_guidance":
        manifest.pop(deploy.SUBMISSION_DEADLINE)
        (root / deploy.SUBMISSION_DEADLINE).unlink()
    if fault in ("before_import", "unlisted_import"):
        for name in IMPORT_MODULES:
            manifest.pop(name)
            (root / name).unlink()
    if fault in ("before_editor", "before_studio", "before_checker", "unlisted_studio", "unlisted_checker"):
        # Current kits require these inputs, but a prior installation must
        # remain readable for backup, upgrade and rollback.
        for name in CHECK_ASSETS:
            manifest.pop(name)
            (root / name).unlink()
    if fault in ("before_editor", "before_studio", "unlisted_studio"):
        for name in STUDIO | (FACULTY if fault == "before_editor" else set()):
            manifest.pop(name)
            (root / name).unlink()
    if fault in ("before_cafe", "unlisted_cafe"):
        manifest.pop(deploy.CAFE_BANK)
        (root / deploy.CAFE_BANK).unlink()
    editor_js = "src/autograde/workshops/faculty/author_archive.js"
    runner = "src/autograde/workshops/faculty/studio_runner.js"
    checker = "src/autograde/workshops/semester/worker.js"
    importer = "src/autograde/instructor_term_import_browser.py"
    report = "src/autograde/report_git.py"
    (root / "release").mkdir()
    wheel = "release/school_autograde-1.2.3-py3-none-any.whl"
    for name in (deploy.SERVER_REQUIREMENTS, deploy.PYTHON_LAB):
        (root / name).write_bytes(b"fixture")
        manifest[name] = hashlib.sha256(b"fixture").hexdigest()
    monkeypatch.setattr(deploy, "PYTHON_LAB_SHA256", manifest[deploy.PYTHON_LAB])
    with zipfile.ZipFile(root / wheel, "x") as package:
        if fault == "unlisted_report":
            package.writestr(report.removeprefix("src/"), b"unlisted")
        if fault == "unlisted_import":
            package.writestr(importer.removeprefix("src/"), b"unlisted")
        if fault == "unlisted_studio":
            package.writestr(runner.removeprefix("src/"), b"unlisted")
        if fault == "unlisted_checker":
            package.writestr(checker.removeprefix("src/"), b"unlisted")
        if fault == "unlisted_cafe":
            package.writestr(deploy.CAFE_BANK.removeprefix("src/"), b"unlisted")
        for name in sorted(manifest):
            if not name.startswith("src/"):
                continue
            data = (root / name).read_bytes()
            member = name.removeprefix("src/")
            if (fault == "missing" and name.endswith("python_semester.json")
                    or fault == "missing_report" and name == report
                    or fault == "missing_import" and name == importer
                    or fault == "missing_cafe" and name == deploy.CAFE_BANK
                    or fault == "missing_studio" and name == runner
                    or fault == "missing_checker" and name == checker
                    or fault == "missing_js" and name == editor_js):
                continue
            if (fault == "mismatch" and name.endswith("python_semester.py")
                    or fault == "changed_cafe" and name == deploy.CAFE_BANK
                    or fault == "changed_workshop" and name.endswith("python_workshop.py")
                    or fault == "changed_feedback" and name.endswith("instructor_check_feedback.py")
                    or fault == "web" and name.endswith("python_web_submission.py")
                    or fault == "changed_js" and name == editor_js
                    or fault == name and name in STUDIO | CHECK_FILES | IMPORT_FILES | REPORT_SERVER
                    or fault == "wrong_base" and name.endswith("python_lessons.json")):
                data = b"x" * len(data)
            package.writestr(member, data)
            if (fault == "duplicate" and name.endswith("instructor_semester_picker.py")
                    or fault == "duplicate_report" and name == report
                    or fault == "duplicate_import" and name == importer
                    or fault == "duplicate_studio" and name == runner
                    or fault == "duplicate_checker" and name == checker
                    or fault == "duplicate_js" and name == editor_js):
                with pytest.warns(UserWarning, match="Duplicate"):
                    package.writestr(member, data)
    if fault == "invalid":
        (root / wheel).write_bytes(b"bad wheel")
    if fault == "changed_js_source":
        (root / editor_js).write_bytes(b"x" * len(editor_js))
        manifest[editor_js] = kit.sha(root / editor_js)
    manifest[wheel] = kit.sha(root / wheel)
    deploy.write_json(root / deploy.EXPORT_MANIFEST, manifest)
    for installed in (False, True):
        if fault in (None, "before_editor", "before_studio", "before_checker", "before_cafe", "before_import", "before_guidance", "before_reports"):
            assert deploy.source_files(root, installed_snapshot=installed) == manifest
        else:
            with pytest.raises(ValueError, match="semester wheel"):
                deploy.source_files(root, installed_snapshot=installed)


def test_runtime_preflight_exercises_all_ten_labs_and_rejects_empty_or_incomplete_catalogs(kit, monkeypatch):
    from autograde import python_semester
    original = python_semester.public_lab
    seen = []

    def exercise(name):
        seen.append(name)
        return original(name)

    monkeypatch.setattr(python_semester, "public_lab", exercise)
    exec(kit.deploy.TERM_CHECK, {})
    assert len(seen) == 10 and seen == list(python_semester.STEPS)
    monkeypatch.setattr(python_semester, "public_lab", lambda name: dict(original(name), cases=[]))
    with pytest.raises(SystemExit, match="예제"):
        exec(kit.deploy.TERM_CHECK, {})
    monkeypatch.setattr(python_semester, "STEPS", {})
    with pytest.raises(SystemExit, match="10개"):
        exec(kit.deploy.TERM_CHECK, {})


def symlink(link, target):
    try:
        link.symlink_to(target)
    except PermissionError:
        if os.name == "nt":
            pytest.skip("Windows test host cannot create symbolic links")
        raise


def test_trial_rejects_replaced_release_source(kit, checkout):
    root, _, _ = checkout
    private = root.parent / "private.txt"
    private.write_bytes(b"outside")
    (root / "README.md").unlink()
    symlink(root / "README.md", private)
    with pytest.raises(ValueError, match="regular release source"):
        kit.snapshot(root, trial=True)


@pytest.fixture
def examples(tmp_path, kit):
    root = tmp_path.resolve() / "examples"
    for os_name in kit.PROFILE_HASHES:
        profile = Path(f"config/deployment/institution-{os_name}.example.json")
        (root / profile).parent.mkdir(parents=True, exist_ok=True)
        # Whitespace and key order can change without changing the reviewed values.
        data = json.loads((SCRIPT.parents[1] / profile).read_bytes())
        (root / profile).write_text(json.dumps(data, sort_keys=True))
    docs = root / "docs/operations"
    docs.mkdir(parents=True)
    for guide in kit.GUIDES:
        (docs / f"{guide}.md").write_text("guide")
    (root / "scripts/deploy").mkdir(parents=True)
    (root / "scripts/deploy/INSTITUTION-PYTHON.md").write_text(
        "[guide](source/docs/operations/deployment-installers.md)"
    )
    return root


def test_only_reviewed_profiles_can_enter_installer(kit, examples):
    output = examples.parent / "installer"
    relative = Path("config/deployment/institution-ubuntu.example.json")
    kit.instructions(examples, output)
    profile = json.loads((output / "source" / relative).read_bytes())
    assert profile["http_server"] == "uvicorn-asgi"
    assert profile["instructor_assignment_languages"] == "python"

    local = json.loads((examples / relative).read_bytes())
    local["install_dir"] = "/srv/private-campus"
    (examples / relative).write_text(json.dumps(local))
    with pytest.raises(ValueError, match="unconfigured example"):
        kit.instructions(examples, examples.parent / "local")


def test_linked_operations_guide_is_rejected(kit, examples):
    private = examples.parent / "internal.md"
    private.write_text("local notes")
    guide = examples / "docs/operations/deployment-installers.md"
    guide.unlink()
    symlink(guide, private)
    with pytest.raises(ValueError, match="regular release source"):
        kit.instructions(examples, examples.parent / "installer")


def test_archive_has_stable_bytes_private_modes_and_correct_checksums(tmp_path, kit):
    members = {"START-HERE.md": b"guide", "source/scripts/deploy/ubuntu.sh": b"#!/bin/sh\n"}
    archives = []
    for index, names in enumerate((members, reversed(members))):
        root = tmp_path.resolve() / f"stage-{index}"
        for name in names:
            path = root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(members[name])
            path.chmod(0o755 if index else 0o644)
            os.utime(path, (100 + index, 100 + index))
        out = tmp_path / f"release-{index}.tar.gz"
        kit.archive(root, out)
        archives.append(out.read_bytes())
    assert archives[0] == archives[1]
    members["SHA256SUMS"] = "".join(
        f"{hashlib.sha256(data).hexdigest()}  {name}\n" for name, data in sorted(members.items())
    ).encode()
    with tarfile.open(out, "r:gz") as tar:
        assert tar.getnames() == [f"{kit.NAME}/{name}" for name in sorted(members)]
        for entry in tar:
            assert entry.isfile() and entry.mtime == entry.uid == entry.gid == 0
            assert entry.mode == (0o700 if entry.name.endswith(".sh") else 0o600)
            assert tar.extractfile(entry).read() == members[entry.name.split("/", 1)[1]]


def test_archive_refuses_external_link_before_hashing(tmp_path, kit, monkeypatch):
    root = tmp_path.resolve() / "stage"
    root.mkdir()
    private = root.parent / "private.txt"
    private.write_bytes(b"outside")
    symlink(root / "alias", private)

    def guarded_read(path):
        assert path.resolve() != private, "an external file was read during packaging"
        return read(path)

    read = Path.read_bytes
    monkeypatch.setattr(Path, "read_bytes", guarded_read)
    with pytest.raises(ValueError, match="Unsafe archive member"):
        kit.archive(root, tmp_path / "release.tar.gz")
