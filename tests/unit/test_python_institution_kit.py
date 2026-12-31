"""Check release selection and reproducibility without building a wheel or starting services."""
import hashlib
import json
import os
from pathlib import Path
import runpy
import shutil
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
PORTAL_RECOVERY = {
    "web/src/app/error.tsx", "web/src/app/not-found.tsx",
    "web/src/components/PortalRecovery.tsx", "web/src/components/portalRecovery.module.css",
    "web/src/features/CourseNotice.tsx", "web/src/features/courseNotice.module.css",
}
RECOVERY_MODULES = {
    "src/autograde/instructor_recovery_progress.py", "src/autograde/instructor_recovery_browser.py",
}
PORTAL_TESTS = {
    f"web/tests/{name}.test.ts" for name in (
        "classroom-receipt", "portal-recovery", "practice-comparison", "practice-guidance", "student-python-picker", "publicOutput",
    )
}
BULK_CASES = {f"src/autograde/workshops/faculty/bulk_cases.{suffix}" for suffix in ("html", "js", "css")}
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
FOCUS = {"web/src/features/classroom/ClassroomDashboard.tsx", "web/src/features/classroom/receiptFocus.ts"}
SEAT = {"web/src/features/student/StudentPortal.tsx", "web/src/features/student/seat.ts"}
FEEDBACK_ASSETS = {f"src/autograde/{name}.py" for name in (
    "submission_guidance", "instructor_submission_guidance", "submission_guidance_schema",
)} | {"web/src/features/student/SubmissionGuidance.tsx"}
FEEDBACK_MARKERS = {f"src/autograde/{name}.py" for name in (
    "platform_state", "instructor_web", "instructor_web_api", "instructor_results_query", "student_workbench_api",
    "student_portal_data", "student_attempt_view", "course_reset", "restore_students",
)} | {"web/src/features/student/StudentPortal.tsx", "web/src/features/student/StudentScores.tsx",
      "web/src/features/results/ResultsView.tsx", "web/src/lib/contracts/instructor.ts"}
FEEDBACK_FILES = FEEDBACK_ASSETS | FEEDBACK_MARKERS | {"scripts/deploy/upgrade_schema.py"} | {f"src/autograde/{name}.py" for name in (
    "submission_review", "submission_presentation", "course_privacy_archive", "course_deletion",
)} | {"web/src/features/results/dashboard.module.css"} | {f"web/src/features/student/{name}" for name in (
    "StudentHome.tsx", "model.ts", "client.ts", "workbench.ts", "workbench.module.css",
)}
FEEDBACK_SERVER = {name for name in FEEDBACK_FILES if name.startswith("src/")}
BATCH_MODULES = {"src/autograde/batch_guidance.py", "src/autograde/instructor_batch_guidance.py"}
BATCH_MARKERS = {f"src/autograde/{name}.py" for name in (
    "instructor_web", "instructor_web_api", "instructor_results", "instructor_navigation",
    "platform_http", "instructor_browser", "submission_guidance",
)} | {f"web/src/features/results/{name}" for name in ("InstructorDashboard.tsx", "CaseInsights.tsx", "downloads.ts")}
BATCH_FILES = BATCH_MODULES | BATCH_MARKERS | {"src/autograde/instructor_case_insights.py"}
BATCH_SERVER = {name for name in BATCH_FILES if name.startswith("src/")}


FOLLOWUP_MODULES = {"src/autograde/guidance_followup.py", "src/autograde/instructor_guidance_followup.py"}
FOLLOWUP_SERVER = FOLLOWUP_MODULES | {f"src/autograde/{name}.py" for name in (
    "instructor_web", "instructor_web_api", "instructor_navigation", "instructor_results",
    "instructor_batch_guidance", "instructor_submission_guidance", "platform_http", "platform_service",
    "instructor_results_query",
)}
FOLLOWUP_FILES = FOLLOWUP_SERVER | {"web/src/lib/contracts/instructor.ts",
                                    "web/src/features/results/InstructorDashboard.tsx",
                                    "web/src/features/results/downloads.ts"}
DRAFT_MODULES = {"src/autograde/python_practice_draft.py", "src/autograde/python_practice_store.py"}
DRAFT_SERVER = DRAFT_MODULES | {f"src/autograde/{name}.py" for name in (
    "course_admin", "assignment_admin", "course_reset", "restore_students", "student_portal_api",
    "python_web_submission", "python_web_policy", "platform_http",
)}
DRAFT_FILES = DRAFT_SERVER | {f"web/src/features/student/{name}" for name in (
    "PracticeDraftPanel.tsx", "practiceDraft.ts", "PracticeEditor.tsx", "PracticeLaunch.tsx", "PythonSubmission.tsx",
    "StudentPortal.tsx", "practiceEditor.module.css", "client.ts", "model.ts", "webSubmission.ts",
)}
BACKUP_CHECK_FILES = {"src/autograde/backup_checkpoints.py", "src/autograde/backup_extensions.py",
                      "src/autograde/backup_ide_health.py", "src/autograde/restore_rubrics.py",
                      "src/autograde/backup_rubric_health.py", "src/autograde/backup_publication_health.py"}
ASSESSMENT_MODULES = {f"src/autograde/{name}.py" for name in (
    "rubric_authoring", "rubric_cases", "student_ide_connection", "student_records", "student_source", "submission_archive", "submission_history",
)}
ASSESSMENT_INPUTS = ASSESSMENT_MODULES | {
    "web/src/features/student/StudentIdeConnection.tsx", "web/src/features/student/ideConnection.ts",
    "scripts/deploy/installation_profile.py", "web/src/features/student/SourceDownload.tsx",
    "web/src/features/student/StudentRecords.tsx", "web/src/features/student/records.module.css",
}


def _fixture_content(kit, name, *, drafts=True):
    if name in kit.deploy.WEB_VENDOR_FILES:
        return (SCRIPT.parents[1] / name).read_bytes()
    # Supply batch, follow-up and practice draft markers. Other release groups have individual tests
    # below that intentionally remove all evidence of a later feature.
    return (name.encode() + kit.deploy._BATCH_GUIDANCE_MARKERS.get(name, b"")
            + kit.deploy._FOLLOWUP_MARKERS.get(name, b"")
            + (b" ".join(kit.deploy._PRACTICE_DRAFT_MARKERS.get(name, ())) if drafts else b""))


@pytest.fixture
def kit(monkeypatch):
    # The CLI prepends its sibling deployment scripts to sys.path.
    monkeypatch.setattr(sys, "path", sys.path.copy())
    return SimpleNamespace(**runpy.run_path(str(SCRIPT)))


@pytest.mark.parametrize("statement,target", [
    ('import {\n CourseNotice,\n} from "../CourseNotice";', "CourseNotice.tsx"),
    ('export {\n picker as choose\n} from "../picker";', "picker/index.ts"),
    ('import type { Choice } from "../types.ts";', "types.ts"),
    ('import "../global.css";', "global.css"),
    ('import s from "../courseNotice.module.css";', "courseNotice.module.css"),
    ('const x = import(/* chunk */ "../lazy")', "lazy.tsx"),
    ('const x = require("../lazy.js")', "lazy.ts"),
    ('import { watch } from "../../../../src/autograde/seat.js";', "../../../src/autograde/seat.js"),
])
def test_web_imports_only_resolve_selected_files(tmp_path, kit, statement, target):
    name = "web/src/features/dashboard/page.tsx"
    (tmp_path / name).parent.mkdir(parents=True)
    (tmp_path / name).write_text(statement)
    path = (tmp_path / "web/src/features" / target).resolve()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("// exists locally but is not in the release")
    with pytest.raises(kit.MissingWebImport, match="dashboard/page.tsx"):
        kit.check_web_imports(tmp_path, {name})
    kit.check_web_imports(tmp_path, {name, path.relative_to(tmp_path).as_posix()})


def test_web_imports_skip_comments_packages_and_computed_names(tmp_path, kit):
    name = "web/src/view.ts"
    (tmp_path / name).parent.mkdir(parents=True)
    (tmp_path / name).write_text("""
        import type { Metadata } from "next";
        import "react";
        // export * from "./not-used";
        /* import "./not-used"; */
        const example = 'import "./not-used"';
        const locale = import("./lang/" + code);
        const other = import("./known");
    """)
    (tmp_path / "web/src/known.ts").write_text("export {}")
    kit.check_web_imports(tmp_path, {name, "web/src/known.ts"})


def test_web_imports_follow_css_and_require_runtime_js_even_with_types(tmp_path, kit):
    files = {
        "web/src/theme.css": '@import "../../src/autograde/web_tokens.css";',
        "src/autograde/web_tokens.css": "",
        "web/src/app.ts": 'import "../../src/autograde/instructor_seat.js";',
        "web/src/seat.d.ts": 'declare module "*/autograde/instructor_seat.js" {}',
        "src/autograde/instructor_seat.js": "export {}",
    }
    for name, content in files.items():
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_text(content)
    kit.check_web_imports(tmp_path, files)
    for missing in ("src/autograde/web_tokens.css", "src/autograde/instructor_seat.js"):
        with pytest.raises(kit.MissingWebImport, match=missing):
            kit.check_web_imports(tmp_path, set(files) - {missing})


@pytest.mark.parametrize("statement", [
    "from . import operations_live_view",
    "from .operations_live_view import render",
    "from autograde import operations_live_view as screen",
    "import os, autograde.operations_live_view as screen",
    'import_module("autograde.operations_live_view")',
    'importlib.import_module("autograde.operations_live_view")',
])
def test_lazy_route_must_be_available_from_the_packaged_wheel_alone(tmp_path, kit, statement):
    wheel = tmp_path / "server.whl"
    with zipfile.ZipFile(wheel, "w") as z:
        z.writestr("autograde/__init__.py", '__version__ = "test"')
        z.writestr("autograde/operations_web.py", "def render():\n    " + statement)
        z.writestr("autograde/pilot.py", "from . import __version__\nfrom external import helper\nimport_module(name)")
    with pytest.raises(ValueError, match="operations_web.py:2 requires autograde.operations_live_view"):
        kit.check_wheel_imports(wheel)
    with zipfile.ZipFile(wheel, "a") as z:
        z.writestr("autograde/operations_live_view.py", 'raise RuntimeError("must not execute")')
    assert kit.check_wheel_imports(wheel) == 4


@pytest.mark.parametrize("body", ["def broken(", "from .. import invalid"])
def test_invalid_local_source_blocks_packaging(tmp_path, kit, body):
    wheel = tmp_path / "server.whl"
    with zipfile.ZipFile(wheel, "w") as z:
        z.writestr("autograde/__init__.py", body)
    with pytest.raises(ValueError):
        kit.check_wheel_imports(wheel)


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
        "src/autograde/student_portal_api.py", "web/src/features/student/publicOutput.ts", kit.deploy.CAFE_BANK,
        "src/autograde/grading_capacity.py", "src/autograde/grading_slots.py",
        "src/autograde/assignment_case_review.py", "src/autograde/assignment_delivery_review.py",
        "src/autograde/assignment_admin_operations.py", "src/autograde/assignment_import_help.py",
        "src/autograde/workshops/faculty/score_notice.js",
        "src/autograde/instructor_draft_browser.py", "src/autograde/instructor_export_cache.py", "src/autograde/workshops/faculty/case_runner.js",
        "src/autograde/instructor_web.py", "src/autograde/instructor_semester_picker.py",
        "src/autograde/instructor_course_start.py", "src/autograde/instructor_course_opening.py",
        "src/autograde/instructor_python_readiness.py",
        "src/autograde/python_semester.py", "src/autograde/workshops/python_semester.json",
        "uv.lock", "scripts/deploy/macos.sh", "scripts/deploy/windows.ps1",
    }
    inputs |= PORTAL_TESTS | PORTAL_RECOVERY | FOCUS | FEEDBACK_FILES | BATCH_FILES | FOLLOWUP_FILES | SEAT | BULK_CASES | kit.deploy.WEB_VENDOR_FILES
    inputs |= DRAFT_FILES | BACKUP_CHECK_FILES | ASSESSMENT_INPUTS | RECOVERY_MODULES
    excluded = {"web/.env.local", "web/credentials.json", "src/student_roster.csv", "scripts/deploy/site.json"}
    for name in inputs | excluded:
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(_fixture_content(kit, name))

    def git(*args):
        return subprocess.check_output(["git", *args], cwd=root, text=True).strip()

    git("init", "-q")
    git("add", ".")
    git("-c", "user.name=Test", "-c", "user.email=test@example.invalid", "commit", "-qm", "fixture")
    return root, inputs, git("rev-parse", "HEAD")


def test_snapshot_selects_only_release_inputs_and_marks_local_changes(kit, checkout):
    root, inputs, commit = checkout
    expected = {name: hashlib.sha256(_fixture_content(kit, name)).hexdigest() for name in inputs}
    assert kit.snapshot(root, trial=False) == (expected, commit, False)

    (root / "web/student.txt").write_bytes(b"private")
    extra = "web/tests/student-client-retry.test.ts"
    for name in ("README.md", extra):
        (root / name).write_bytes(b"trial")
        expected[name] = hashlib.sha256(b"trial").hexdigest()
    with pytest.raises(ValueError, match="--trial"):
        kit.snapshot(root, trial=False)
    assert kit.snapshot(root, trial=True) == (expected, commit, True)


def test_course_board_and_support_reasons_are_selected_before_a_wheel_build(kit, checkout):
    root, _, _ = checkout
    required = {"src/autograde/" + name + ".py" for name in (
        "operations_reasons", "operations_history", "instructor_course_board", "instructor_course_board_browser")}
    for name in required:
        (root / name).write_text("# reviewed")
    selected, _, dirty = kit.snapshot(root, trial=True)
    assert dirty and required <= selected.keys()
    kit.check_selected_modules(root, selected)
    private = root / "src/autograde/not_for_delivery.py"
    private.write_text("# local-only")
    selected, _, _ = kit.snapshot(root, trial=True)
    assert "src/autograde/not_for_delivery.py" not in selected
    with pytest.raises(ValueError, match="not_for_delivery.py"):
        kit.check_selected_modules(root, selected)


def test_trial_and_clean_checkout_select_identical_portal_tests(kit, checkout):
    root, inputs, commit = checkout
    clean, _, dirty = kit.snapshot(root, trial=False)
    assert not dirty and set(clean) == inputs
    assert PORTAL_TESTS <= clean.keys()

    # Simulate the same files just before their first commit in the disposable checkout.
    subprocess.run(["git", "rm", "--cached", "--quiet", "--", *sorted(PORTAL_TESTS)], cwd=root, check=True)
    (root / "web/tests/local-student.test.ts").write_bytes(b"private fixture")
    with pytest.raises(ValueError, match="--trial"):
        kit.snapshot(root, trial=False)
    assert kit.snapshot(root, trial=True) == (clean, commit, True)


@pytest.mark.parametrize("entry", ["scripts/deploy/deploy.py", "scripts/deploy/supervisor.py"])
def test_first_admin_required_only_for_launchers_that_reference_it(kit, checkout, entry):
    root, inputs, _ = checkout
    helper = "scripts/deploy/first_admin.py"
    assert helper not in kit.snapshot(root, trial=False)[0]
    (root / entry).write_text("from first_admin import check_admin\n")
    with pytest.raises(ValueError, match="first_admin.py"):
        kit.snapshot(root, trial=True)

    # Include the reviewed, initially untracked file without broadening the allowlist.
    (root / helper).write_text("# first setup\n")
    (root / "scripts/deploy/other_admin.py").write_text("private")
    selected, _, dirty = kit.snapshot(root, trial=True)
    assert dirty and set(selected) == inputs | {helper}
    assert helper not in kit.deploy.COURSE_FEATURE_MODULES
    for installed in (False, True):
        kit.deploy.write_json(root / kit.deploy.EXPORT_MANIFEST, selected)
        assert kit.deploy.source_files(root, installed_snapshot=installed) == selected
        # An existing local file must not mask its absence in the signed inventory.
        incomplete = {k: v for k, v in selected.items() if k != helper}
        kit.deploy.write_json(root / kit.deploy.EXPORT_MANIFEST, incomplete)
        with pytest.raises(ValueError, match="first_admin.py"):
            kit.deploy.source_files(root, installed_snapshot=installed)


def test_trial_preserves_lazy_instructor_routes_and_skip_link_without_sweeping_files(kit, checkout):
    root, inputs, _ = checkout
    modules = {f"src/autograde/{name}.py" for name in (
        "operations_portal", "operations_portal_view", "backup_health",
        "backup_reports", "restore_counts", "recovery_report", "restore_rubrics", "backup_rubric_health",
        "backup_extensions", "backup_checkpoints", "backup_ide_health", "backup_publication_health",
        "operations_live_view", "operations_live_browser",
        "python_tariff", "semester_gradebook", "instructor_semester_gradebook",
        "assignment_transfer", "instructor_assignment_transfer",
        "instructor_trial", "instructor_trial_files", "instructor_trial_pack", "submission_guard",
    )}
    modules |= ASSESSMENT_MODULES | {"src/autograde/student_deadlines.py", "src/autograde/instructor_student_deadlines.py"}
    assert modules == kit.deploy.COURSE_FEATURE_MODULES
    bootstrap = {"scripts/deploy/first_admin.py"}
    nav = set(kit.deploy._NAVIGATION_MARKERS)
    importers = {name for name, _, _ in kit.deploy._COURSE_FEATURES}
    for path in modules | nav | importers | bootstrap:
        dest = root / path
        dest.parent.mkdir(exist_ok=True, parents=True)
        markers = [m for name, m, _ in kit.deploy._COURSE_FEATURES if path == name]
        markers.append(kit.deploy._NAVIGATION_MARKERS.get(path, b""))
        assert all(marker in (SCRIPT.parents[1] / path).read_bytes() for marker in markers)
        dest.write_bytes(b"\n".join(markers))
    tracked = sorted((nav | importers) - {"web/src/components/SkipToContent.tsx"})
    subprocess.run(["git", "add", "--", *tracked], cwd=root, check=True)
    (root / "src/autograde/test_secret.py").write_text("not for export")
    manifest, _, dirty = kit.snapshot(root, trial=True)
    assert dirty and set(manifest) == inputs | modules | nav | importers | bootstrap
    for path in sorted(modules | nav | ASSESSMENT_INPUTS | bootstrap):
        with pytest.raises(ValueError, match=Path(path).name):
            kit.deploy.check_portal_source(root, set(manifest) - {path})


@pytest.mark.parametrize("importer,marker", [
    ("platform_state.py", b"_STUDENT_DEADLINE_SCHEMA"),
    ("instructor_web.py", b"instructor_student_deadlines"),
])
def test_student_deadlines_ship_with_both_entry_points(kit, tmp_path, importer, marker):
    modules = {"src/autograde/student_deadlines.py", "src/autograde/instructor_student_deadlines.py"}
    name = f"src/autograde/{importer}"
    source = tmp_path / name
    source.parent.mkdir(parents=True)
    assert marker in (SCRIPT.parents[1] / name).read_bytes()
    source.write_bytes(b"previous")
    kit.deploy.check_portal_source(tmp_path, {name})
    source.write_bytes(marker)
    with pytest.raises(ValueError, match="Incomplete course features"):
        kit.deploy.check_portal_source(tmp_path, {name})
    for path in modules:
        with pytest.raises(ValueError, match=Path(path).name):
            kit.deploy.check_portal_source(tmp_path, {name} | (modules - {path}))
    kit.deploy.check_portal_source(tmp_path, {name} | modules)


@pytest.mark.parametrize("missing", ["backup_report_health", "backup_health", "deployment_backup"])
@pytest.mark.parametrize("trial", [False, True])
def test_report_backup_snapshot_needs_both_directions(kit, checkout, missing, trial):
    root, inputs, _ = checkout
    # Historical release snapshots do not use report stamps.
    assert set(kit.snapshot(root, trial=False)[0]) == inputs
    files = {
        "src/autograde/backup_report_health.py": "def changes(): pass\ndef report_stamp(): pass\n",
        "src/autograde/backup_health.py": "from .backup_report_health import changes as report_changes\n",
        "src/autograde/deployment_backup.py": "from .backup_report_health import report_stamp\n",
    }

    def commit():
        if not trial:
            subprocess.run(["git", "add", "."], cwd=root, check=True)
            subprocess.run(["git", "-c", "user.name=Test", "-c", "user.email=test@example.invalid",
                            "commit", "-qm", "report backup"], cwd=root, check=True)

    for name, data in files.items():
        (root / name).write_text(data)
    commit()
    selected, _, dirty = kit.snapshot(root, trial=trial)
    assert dirty == trial and set(selected) == inputs | files.keys()
    target = root / f"src/autograde/{missing}.py"
    target.unlink()
    commit()
    with pytest.raises(ValueError, match=target.name):
        kit.snapshot(root, trial=trial)


@pytest.mark.parametrize("missing", ["backup_report_health", "backup_health", "deployment_backup"])
def test_report_backup_components_cannot_be_replaced_with_a_comment(kit, tmp_path, missing):
    inputs = {kit.REPORT_HEALTH, *kit.REPORT_HEALTH_IMPORTS}
    paths = {p: SCRIPT.parents[1] / p for p in inputs}
    kit.check_report_health(SCRIPT.parents[1], paths)
    for name in inputs:
        path = tmp_path / name
        path.parent.mkdir(exist_ok=True, parents=True)
        body = paths[name].read_bytes()
        if path.stem == missing:
            body = b"# from .backup_report_health import changes, report_stamp\n"
        path.write_bytes(body)
    with pytest.raises(ValueError, match=missing + ".py"):
        kit.check_report_health(tmp_path, paths)


@pytest.mark.parametrize("group,error", [
    ("_NAVIGATION_MARKERS", "Mixed portal navigation versions"),
    ("_FACULTY_SESSION_MARKERS", "Mixed faculty session versions"),
])
def test_mixed_portal_rejected_without_blocking_pre_navigation_archives(kit, tmp_path, group, error):
    nav = getattr(kit.deploy, group)
    for name in nav:
        (tmp_path / name).parent.mkdir(exist_ok=True, parents=True)
        (tmp_path / name).write_bytes(b"previous")
    kit.deploy.check_portal_source(tmp_path, set(nav))
    for name, marker in nav.items():
        assert marker in (SCRIPT.parents[1] / name).read_bytes()
        (tmp_path / name).write_bytes(marker)
    kit.deploy.check_portal_source(tmp_path, set(nav))
    for name, marker in nav.items():
        with pytest.raises(ValueError, match=error):
            kit.deploy.check_portal_source(tmp_path, set(nav) - {name})
        (tmp_path / name).write_bytes(b"previous")
        with pytest.raises(ValueError, match=error) as failure:
            kit.deploy.check_portal_source(tmp_path, set(nav))
        assert name in str(failure.value)
        (tmp_path / name).write_bytes(marker)


@pytest.mark.parametrize("fault", [None, "missing", "stale", "extra", "missing-report", "stale-report"])
def test_paired_portal_compares_wheel_and_shared_styles(kit, tmp_path, fault):
    deploy = kit.deploy
    names = deploy.TERM_FILES | deploy.COURSE_FEATURE_MODULES | {
        "src/autograde/web_tokens.css", "src/autograde/workshops/python_lessons.json",
        "src/autograde/instructor_web.py", "src/autograde/instructor_portal.py", kit.REPORT_HEALTH,
    }
    wheel = "server.whl"
    selected = {}
    with zipfile.ZipFile(tmp_path / wheel, "x") as package:
        for name in names:
            src = tmp_path / name
            src.parent.mkdir(exist_ok=True, parents=True)
            data = b"/* instructor-navigation */" if name.endswith(".css") else name.encode()
            src.write_bytes(data)
            selected[name] = hashlib.sha256(data).hexdigest()
            if fault == "missing" and name.endswith("/assignment_transfer.py"):
                continue
            if fault == "missing-report" and name == kit.REPORT_HEALTH:
                continue
            if fault == "stale-report" and name == kit.REPORT_HEALTH:
                data = b"x" * len(data)
            if fault == "stale" and name.endswith(".css"):
                data = b"x" * len(data)
            package.writestr(name.removeprefix("src/"), data)
        if fault == "extra":
            package.writestr("autograde/unlisted.py", b"unexpected")
    if fault:
        with pytest.raises(ValueError, match="wheel"):
            deploy._check_term_wheel(tmp_path, wheel, selected)
    else:
        deploy._check_term_wheel(tmp_path, wheel, selected)


@pytest.mark.parametrize("assets", [
    ASSESSMENT_INPUTS,
    BACKUP_CHECK_FILES,
    RECOVERY_MODULES,
    PORTAL_RECOVERY | BULK_CASES | {
        "src/autograde/assignment_import_help.py", "src/autograde/workshops/faculty/score_notice.js",
    },
], ids=["rubric-and-records", "backup-checks", "recovery-progress", "portal-recovery-and-bulk-assets"])
def test_trial_requires_each_new_kit_input(kit, checkout, assets):
    root, inputs, _ = checkout
    subprocess.run(["git", "rm", "--cached", "--quiet", "--", *sorted(assets)], cwd=root, check=True)
    files, _, dirty = kit.snapshot(root, trial=True)
    assert dirty and set(files) == inputs
    for name in sorted(assets):
        path = root / name
        content = path.read_bytes()
        path.unlink()
        with pytest.raises(ValueError, match="Missing release inputs") as caught:
            kit.snapshot(root, trial=True)
        assert name in str(caught.value)
        path.write_bytes(content)


@pytest.mark.parametrize("subset", ["GRADING_SLOT_FILES", "WEB_VENDOR_FILES", "TERM_FILES", "WEB_SUBMISSION_FILES", "BROWSER_PRACTICE_FILES", "GUIDANCE_FILES", "REPORT_FILES",
                                     "SUBMISSION_FEEDBACK_FILES", "BATCH_GUIDANCE_FILES", "FOLLOWUP_FILES", "PRACTICE_DRAFT_FILES", "CLASSROOM_FOCUS_FILES", "SEAT_FILES",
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
    if subset == "SUBMISSION_FEEDBACK_FILES":
        assert new_files == FEEDBACK_FILES
    if subset == "BATCH_GUIDANCE_FILES":
        assert new_files == BATCH_FILES
    if subset == "FOLLOWUP_FILES":
        assert new_files == FOLLOWUP_FILES
    if subset == "PRACTICE_DRAFT_FILES":
        assert new_files == DRAFT_FILES
    if subset == "CLASSROOM_FOCUS_FILES":
        assert new_files == FOCUS
    if subset == "SEAT_FILES":
        assert new_files == SEAT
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
        path.write_bytes(_fixture_content(kit, name))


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


@pytest.mark.parametrize("marker", ["unlisted", *sorted(FEEDBACK_ASSETS | FEEDBACK_MARKERS)])
def test_feedback_sources_cannot_be_pruned_from_a_v28_manifest(kit, checkout, marker):
    root, _, _ = checkout
    deploy = kit.deploy
    manifest, _, _ = kit.snapshot(root, trial=False)
    if marker in FEEDBACK_MARKERS:
        (root / marker).write_bytes((SCRIPT.parents[1] / marker).read_bytes())
        manifest[marker] = kit.sha(root / marker)
    for name in FEEDBACK_ASSETS - {marker}:
        manifest.pop(name)
        if marker != "unlisted":
            (root / name).unlink()
    deploy.write_json(root / deploy.EXPORT_MANIFEST, manifest)
    for installed in (False, True):
        with pytest.raises(ValueError, match="release source is incomplete") as caught:
            deploy.source_files(root, installed_snapshot=installed)
        assert all(name in str(caught.value) for name in FEEDBACK_ASSETS - {marker})


@pytest.mark.parametrize("marker", ["unlisted", *sorted(BATCH_MODULES | BATCH_MARKERS)])
def test_each_batch_entry_point_requires_both_server_modules(kit, checkout, marker):
    root, _, _ = checkout
    deploy = kit.deploy
    manifest, _, _ = kit.snapshot(root, trial=False)
    for name in BATCH_MARKERS:
        # Exercise one real route/capability at a time, with both modules
        # removed even from disk, as in a pruned export.
        (root / name).write_bytes((SCRIPT.parents[1] / name).read_bytes() if marker == name else name.encode())
        manifest[name] = kit.sha(root / name)
    for name in BATCH_MODULES - {marker}:
        manifest.pop(name)
        if marker != "unlisted":
            (root / name).unlink()
    deploy.write_json(root / deploy.EXPORT_MANIFEST, manifest)
    for installed in (False, True):
        with pytest.raises(ValueError, match="release source is incomplete") as caught:
            deploy.source_files(root, installed_snapshot=installed)
        assert all(name in str(caught.value) for name in BATCH_MODULES - {marker})


@pytest.mark.parametrize("outdated", sorted(BATCH_MARKERS))
def test_batch_release_rejects_old_handler_or_portal_even_with_updated_checksum(kit, checkout, outdated):
    root, _, _ = checkout
    manifest, _, _ = kit.snapshot(root, trial=False)
    (root / outdated).write_bytes(b"prior release without batch feedback")
    manifest[outdated] = kit.sha(root / outdated)
    kit.deploy.write_json(root / kit.deploy.EXPORT_MANIFEST, manifest)
    for installed in (False, True):
        with pytest.raises(ValueError, match="release source is incomplete") as caught:
            kit.deploy.source_files(root, installed_snapshot=installed)
        assert outdated in str(caught.value)


@pytest.mark.parametrize(("view", "helper"), [
    ("web/src/features/classroom/ClassroomDashboard.tsx", "web/src/features/classroom/receiptFocus.ts"),
    ("web/src/features/student/StudentPortal.tsx", "web/src/features/student/seat.ts"),
])
def test_portal_requires_its_helper_only_when_imported(kit, checkout, view, helper):
    root, _, _ = checkout
    deploy = kit.deploy
    manifest, _, _ = kit.snapshot(root, trial=False)
    manifest.pop(helper)
    (root / helper).unlink()
    deploy.write_json(root / deploy.EXPORT_MANIFEST, manifest)
    assert deploy.source_files(root, installed_snapshot=True) == manifest
    (root / view).write_bytes((SCRIPT.parents[1] / view).read_bytes())
    manifest[view] = kit.sha(root / view)
    deploy.write_json(root / deploy.EXPORT_MANIFEST, manifest)
    for installed in (False, True):
        with pytest.raises(ValueError, match=Path(helper).stem):
            deploy.source_files(root, installed_snapshot=installed)


@pytest.mark.parametrize("missing", sorted(CHECK_FILES | IMPORT_FILES | REPORTS | FEEDBACK_FILES | BATCH_FILES | FOLLOWUP_FILES | DRAFT_FILES | BULK_CASES))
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
    "missing_studio", "duplicate_studio", "unlisted_studio", *sorted(STUDIO | BULK_CASES),
    "before_bulk", "unlisted_bulk", "src/autograde/workshops/faculty/case_runner.js",
    "before_checker", "unlisted_checker", "missing_checker", "duplicate_checker",
    *sorted(CHECK_FILES | IMPORT_FILES | REPORT_SERVER | FEEDBACK_SERVER | BATCH_SERVER | FOLLOWUP_SERVER | DRAFT_SERVER),
    "before_cafe", "unlisted_cafe", "missing_cafe", "changed_cafe", "changed_workshop",
    "before_import", "unlisted_import", "missing_import", "duplicate_import",
    "before_guidance", "changed_feedback", "before_reports", "unlisted_report", "missing_report", "duplicate_report",
    "before_feedback", "unlisted_feedback", "missing_feedback", "duplicate_feedback",
    "before_batch", "unlisted_batch", "missing_batch", "duplicate_batch",
    "before_followup", "unlisted_followup", "missing_followup", "duplicate_followup", "missing_slots",
    "before_draft", "unlisted_draft", "missing_draft", "duplicate_draft",
])
def test_export_checks_the_wheel_against_both_lesson_files_and_the_picker(kit, checkout, monkeypatch, fault):
    root, _, _ = checkout
    deploy = kit.deploy
    manifest, _, _ = kit.snapshot(root, trial=False)
    followup = 'src/autograde/guidance_followup.py'
    draft = 'src/autograde/python_practice_store.py'
    if fault and fault.startswith(("before_", "unlisted_")):
        # Older coherent snapshots have neither the new modules nor their
        # UI, schema and API integration markers.
        for name in deploy.PRACTICE_DRAFT_ASSETS:
            manifest.pop(name)
            (root / name).unlink()
        for name in DRAFT_FILES - deploy.PRACTICE_DRAFT_ASSETS:
            (root / name).write_bytes(_fixture_content(kit, name, drafts=False))
            manifest[name] = kit.sha(root / name)
    if fault in ("before_followup", "unlisted_followup", "before_batch", "unlisted_batch",
                 "before_feedback", "unlisted_feedback"):
        # R10.49.15 had batch feedback but no post-feedback comparisons.
        for name in FOLLOWUP_MODULES:
            manifest.pop(name)
            (root / name).unlink()
        for name in deploy._FOLLOWUP_MARKERS:
            (root / name).write_bytes(name.encode() + deploy._BATCH_GUIDANCE_MARKERS.get(name, b""))
            manifest[name] = kit.sha(root / name)
    if fault in ("before_batch", "unlisted_batch", "before_feedback", "unlisted_feedback"):
        # R10.49.14 has the individual feedback modules but no batch routes.
        for name in BATCH_MODULES:
            manifest.pop(name)
            (root / name).unlink()
        for name in BATCH_MARKERS:
            (root / name).write_bytes(name.encode())
            manifest[name] = kit.sha(root / name)
    if fault in ("before_feedback", "unlisted_feedback"):
        for name in FEEDBACK_ASSETS:
            manifest.pop(name)
            (root / name).unlink()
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
        for name in STUDIO | BULK_CASES | (FACULTY if fault == "before_editor" else set()):
            manifest.pop(name)
            (root / name).unlink()
    if fault in ("before_bulk", "unlisted_bulk"):
        for name in BULK_CASES:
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
    feedback = "src/autograde/submission_guidance_schema.py"
    batch = "src/autograde/instructor_batch_guidance.py"
    (root / "release").mkdir()
    wheel = "release/school_autograde-1.2.3-py3-none-any.whl"
    for name in (deploy.SERVER_REQUIREMENTS, deploy.PYTHON_LAB):
        (root / name).write_bytes(b"fixture")
        manifest[name] = hashlib.sha256(b"fixture").hexdigest()
    monkeypatch.setattr(deploy, "PYTHON_LAB_SHA256", manifest[deploy.PYTHON_LAB])
    with zipfile.ZipFile(root / wheel, "x") as package:
        if fault == "unlisted_draft":
            package.writestr(draft.removeprefix("src/"), b"unlisted")
        if fault == "unlisted_bulk":
            package.writestr("autograde/workshops/faculty/bulk_cases.js", b"unlisted")
        if fault == "unlisted_followup":
            package.writestr(followup.removeprefix("src/"), b"unlisted")
        if fault == "unlisted_batch":
            package.writestr(batch.removeprefix("src/"), b"unlisted")
        if fault == "unlisted_feedback":
            package.writestr(feedback.removeprefix("src/"), b"unlisted")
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
                    or fault == "missing_draft" and name == draft
                    or fault == "missing_slots" and name.endswith("grading_slots.py")
                    or fault == "missing_followup" and name == followup
                    or fault == "missing_batch" and name == batch
                    or fault == "missing_feedback" and name == feedback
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
                    or fault == name and name in BULK_CASES | STUDIO | CHECK_FILES | IMPORT_FILES | REPORT_SERVER | FEEDBACK_SERVER | BATCH_SERVER | FOLLOWUP_SERVER | DRAFT_SERVER | {deploy.FACULTY_CASE_RUNNER}
                    or fault == "wrong_base" and name.endswith("python_lessons.json")):
                data = b"x" * len(data)
            package.writestr(member, data)
            if (fault == "duplicate" and name.endswith("instructor_semester_picker.py")
                    or fault == "duplicate_draft" and name == draft
                    or fault == "duplicate_followup" and name == followup
                    or fault == "duplicate_batch" and name == batch
                    or fault == "duplicate_feedback" and name == feedback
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
        if fault in (None, "before_editor", "before_studio", "before_bulk", "before_checker", "before_cafe", "before_import",
                     "before_guidance", "before_reports", "before_feedback", "before_batch", "before_followup", "before_draft"):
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
    for guide in kit.CURRENT_GUIDES:
        path = docs / f"{guide}.md"
        if guide in {"python-batch-guidance", "instructor-personal-auth", "rubric-workflow", "institution-operations"}:
            path.write_bytes((kit.ROOT / "docs/operations" / path.name).read_bytes())
        else:
            path.write_text("guide")
    (root / "scripts/deploy").mkdir(parents=True)
    (root / "scripts/deploy/INSTITUTION-PYTHON.md").write_bytes(
        (SCRIPT.parent / "deploy/INSTITUTION-PYTHON.md").read_bytes())
    # The kit has already staged these linked, synthetic lesson files when instructions() runs.
    lesson = Path("src/autograde/workshops/python_bicycle/instructor")
    staged = root.parent / "installer/source" / lesson
    staged.mkdir(parents=True)
    for name in ("partial.py", "solution.py"):
        (staged / name).write_bytes((kit.ROOT / lesson / name).read_bytes())
    return root


@pytest.mark.parametrize("google", [False, True])
def test_operator_guide_matches_edition_and_keeps_old_transitions_out_of_the_archive(kit, examples, google):
    output = examples.parent / "installer"
    kit.instructions(examples, output, with_google=google)
    accounts = (output / "source/docs/operations/instructor-personal-auth.md").read_text(encoding="utf-8")
    assert "## 계정 변경 이력 확인" in accounts and "## 여러 탭에서 로그인하기" in accounts
    assert not any(word in accounts for word in ("pilot/", "../testing/", "개발 저장소", "pytest"))
    guide = (output / "START-HERE.md").read_text(encoding="utf-8")
    assert "기관 평가용 신규 설치" in guide.splitlines()[0]
    assert "서버 제출본으로 이어서 실습" in guide
    assert all(stale not in guide for stale in ("R10.49.3-u1", "R10.49.2", "## 기존 평가판 갱신과 복귀",
                                                 "upgrade-plan", "rollback-plan"))
    assert "기존 설치에서 신규 설치나 관리자 생성을 반복하지 마세요" in guide
    assert ("**Google 선택판**" in guide) is google
    assert ("**표준판**" in guide) is not google
    assert ('"google_client_enabled": true' in guide) is google
    assert ("check-google --profile" in guide) is google
    assert (output / "source/docs/operations/google-classroom.md").is_file() is google
    assert "## 오류가 발생하면" in guide and "## 7. 중지와 백업" in guide
    assert not any(item in guide for item in ("<!-- kit:", "## 8.", "## 9.", "R10.48", "9단계"))
    original = (examples / "scripts/deploy/INSTITUTION-PYTHON.md").read_text(encoding="utf-8")
    maintenance = original.split("<!-- kit:archive -->")[1].split("## 이전 설치본 담당자용 기록")[0]
    assert "## 기존 평가판 갱신과 복귀" in maintenance
    assert "python-case-review-r10.49.2-r10.49.3" in maintenance
    assert "data_restored=false" in maintenance
    commands = ['"$tool" ' + cmd + ' --profile' for cmd in
                ("upgrade-plan", "stop", "backup", "upgrade", "start", "rollback-plan", "rollback")]
    assert [maintenance.index(cmd) for cmd in commands] == sorted(maintenance.index(cmd) for cmd in commands)
    assert "upgrade-plan" in (examples / "scripts/deploy/INSTITUTION-PYTHON.md").read_text(encoding="utf-8")
    actions = ['"$grader" --install', 'image=$(python3', "ubuntu.sh preflight", "--web-class-size 20",
               "ubuntu.sh install", "ubuntu.sh start", "## 5.", "## 6."]
    offsets = [guide.index(action) for action in actions]
    assert offsets == sorted(offsets)
    # A web-only operator skipped the optional terminal block defining py and csv.
    lesson = guide.split("## 6.", 1)[1].split("## 7.", 1)[0]
    assert '"$root/.venv/bin/python" -I -m autograde.operations_cli python-check --config "$root/pilot.csv"' in lesson
    assert '"$py"' not in lesson and '"$csv"' not in lesson
    path = "source/docs/operations/python-batch-guidance.md"
    assert lesson.index("partial.py") < lesson.index(f"]({path})") < lesson.index("solution.py")
    feedback = (output / path).read_text(encoding="utf-8")
    assert "공통 피드백 작성" in feedback and "수정하거나 철회" in feedback
    assert "개발 저장소 참고" not in feedback and "python-feedback-rehearsal.md" not in feedback
    for link in kit.LINK.finditer(feedback):
        target, _, anchor = link[2].partition("#")
        dest = ((output / path).parent / target).resolve()
        assert dest.is_relative_to(output) and dest.is_file()
        if anchor:
            assert dest == output / "START-HERE.md"
            assert f"### {anchor.replace('-', ' ')}" in guide


@pytest.mark.parametrize("google", [False, True])
def test_optional_rubrics_are_usable_without_repository_manuals(kit, examples, google):
    output = examples.parent / "installer"
    kit.instructions(examples, output, with_google=google)
    guide = (output / "START-HERE.md").read_text(encoding="utf-8")
    manual = output / "source/docs/operations/rubric-workflow.md"
    assert '"instructor_rubric_web_enabled": true' in guide.split("## 3.")[0]
    assert "](source/docs/operations/rubric-workflow.md)" in guide.split("## 6.")[1]
    assert "루브릭 50점, 자동채점 60점" in guide
    assert "rubric_history_mismatch" in guide and "rubric_catalog_missing" in guide
    assert '--compare-data-root "$root/data" --report "$backup_dir/restore.html"' in guide
    for platform in kit.PROFILE_HASHES:
        profile = json.loads((output / f"source/config/deployment/institution-{platform}.example.json").read_bytes())
        profile["runner_image"] = "registry.example.edu/runner@sha256:" + "1" * 64
        assert "instructor_rubric_web_enabled" not in kit.validate_profile(profile)
        profile["instructor_rubric_web_enabled"] = True
        assert kit.validate_profile(profile)["instructor_rubric_web_enabled"] is True
    text = manual.read_text(encoding="utf-8")
    for marker in ("교수자만", "평가 사용 승인", "평가 기록 저장", "이 제출의 평가 이력", "총점 미확정",
                   "개인별 평가와 근거가 파기", "루브릭-이력-확인", "교수자-비공개-평가-선택"):
        assert marker in text
    assert not any(token in text for token in (
        "개발판", "개발 저장소", "../testing", "rubric-connected-assessment", "assignment-choices.md", "공유 계정"))
    for link in kit.LINK.finditer(text):
        target, _, anchor = link[2].partition("#")
        dest = (manual.parent / target).resolve()
        assert dest.is_relative_to(output) and dest.is_file()
        if anchor:
            assert f"### {anchor.replace('-', ' ')}" in dest.read_text(encoding="utf-8")


def test_missing_rubric_guide_link_stops_packaging(kit, examples):
    path = examples / "docs/operations/rubric-workflow.md"
    content = path.read_text(encoding="utf-8")
    path.write_text(content.replace("## 실수와 복구", "## 실수와 복구\n\n[오류 해결](missing-guide.md)"), encoding="utf-8")
    with pytest.raises(ValueError, match="missing-guide.md"):
        kit.instructions(examples, examples.parent / "installer")


def test_missing_batch_guide_link_stops_packaging(kit, examples):
    guide = examples / "docs/operations/python-batch-guidance.md"
    guide.write_text("[수업 진행](missing-class-guide.md)", encoding="utf-8")
    with pytest.raises(ValueError, match="missing-class-guide.md"):
        kit.instructions(examples, examples.parent / "installer")


def test_google_build_requires_its_server_plugins_before_staging(kit, checkout, monkeypatch):
    root, _, _ = checkout
    monkeypatch.setitem(kit.build.__globals__, "ROOT", root)
    output = root.parent / "unused" / "google.tar.gz"
    with pytest.raises(ValueError, match="Google 플러그인"):
        kit.build(output, with_google=True)
    assert not output.parent.exists()


def test_incomplete_edition_markers_stop_packaging(kit, examples):
    path = examples / "scripts/deploy/INSTITUTION-PYTHON.md"
    path.write_text(path.read_text(encoding="utf-8").replace("<!-- kit:archive -->", ""), encoding="utf-8")
    with pytest.raises(ValueError, match="guide sections"):
        kit.instructions(examples, examples.parent / "installer")


@pytest.mark.skipif(not (shutil.which("bash") and shutil.which("sha256sum")), reason="Ubuntu shell tools")
def test_rehearsal_snippet_checks_both_files_and_retries_in_a_new_directory(kit, examples):
    home = examples.parent / "test home"
    home.mkdir()
    payload = home / "kit archive.tar.gz"
    payload.write_bytes(b"test server")
    runner = home / "test runner.pyz"
    runner.write_bytes(b"test check")
    output = examples.parent / "installer"
    kit.instructions(examples, output)
    guide = (output / "START-HERE.md").read_text(encoding="utf-8")
    snippet = guide.split("### 웹 20명", 1)[1].split("```bash\n", 1)[1].split("```", 1)[0]
    # Replace the interpreter only. No package, Docker engine or server runs here.
    stub = '''python3.12() {
      [[ "$1" == "-ISB" && "$2" == "$HOME/test runner.pyz" && "$3" == "--kit" && "$4" == "$HOME/kit archive.tar.gz" ]]
      [[ "$7" == "--image" && "$8" == "$image" && "$9" == "--web-class-size" && "${10}" == "20" ]]
      [[ "${11}" == "--workers" && "${12}" == "8" && "${13}" == "--phases" && "${14}" == "--report" ]]
      set -C
      printf 'stub' > "${15}"
    }
    '''

    def run(server_hash, checker_hash):
        return subprocess.run(["bash", "--noprofile", "--norc", "-c", stub + snippet], cwd=home,
                              env={"HOME": str(home), "PATH": os.environ["PATH"], "image": "fixture"},
                              input=f"{payload}\n{server_hash}\n{runner}\n{checker_hash}\n", text=True,
                              capture_output=True)

    assert run("0" * 64, kit.sha(runner)).returncode != 0
    assert run(kit.sha(payload), "0" * 64).returncode != 0
    assert not list(home.glob("autograde-qa.*"))
    for _ in range(2):
        result = run(kit.sha(payload), kit.sha(runner))
        assert result.returncode == 0, result.stderr
    assert len(list(home.glob("autograde-qa.*/classroom-20.json"))) == 2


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


@pytest.mark.parametrize("driver", ["pilot_portal_cli", "platform_bundle_worker"])
def test_grading_capacity_import_fails_closed_for_incomplete_exports(kit, checkout, driver):
    root, _, _ = checkout
    deploy = kit.deploy
    manifest, _, _ = kit.snapshot(root, trial=False)
    for name in deploy.GRADING_SLOT_FILES:
        manifest.pop(name)
        (root / name).unlink()
    path = f"src/autograde/{driver}.py"
    (root / path).write_bytes((SCRIPT.parents[1] / path).read_bytes())
    manifest[path] = kit.sha(root / path)
    deploy.write_json(root / deploy.EXPORT_MANIFEST, manifest)
    for installed in (True, False):
        with pytest.raises(ValueError, match="grading_slots.py"):
            deploy.source_files(root, installed_snapshot=installed)
