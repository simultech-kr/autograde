"""Build the independent offline installation inspection tool without reading installation data."""
from __future__ import annotations

import argparse
from hashlib import sha256
import io
import json
import os
from pathlib import Path
import runpy
import stat
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parent
SOURCES = ("__init__.py", "cli.py", "kit.py", "python_env.py", "report.py", "view.py", "web.py")
ENTRY = b"from installation_review.cli import main\nraise SystemExit(main())\n"
# Only reports from the reviewed synthetic install may be redistributed.
# Pin the report checksums themselves before reading any of their contents.
INSTALLED = "0eae28524e8fdad840f4b4284614d19c40dd0abe7677edd3be6574ec1d6915d8"
DIFFERENCES = "f1e1f71c0dc07e8a97d35219d73a536a531eba324811c12c9e1d2f6be9a56efe"
RECOVERY_KIT = "b0a1243eb175ec4c4946b9949a3a802105a6cb2c436f7fd1e1cd742325b8fea1"
SEMESTER_KIT = "23f6801483cf242c9c9b06d29d9c11912bea3129174ee2d6ca828fb84c4fec70"
SEMESTER_INSTALLED = "3a3c6ea2ba46fc18e3538ce57f6a6db0731a8cf6921a2c51f69dc3f2680c9722"
SEMESTER_DIFFERENCES = "9409bba860f169f34b0f83a6b5d6cdaf9ca7356a22afb7607fa0b73933713951"
OPENING_KIT = "f7edc8796c2a6e48c7d2157b5abbe3e0cd86b288dd45f557399a795d6a604c99"
OPENING_INSTALLED = "4998aba37537f5ae0eb3ab232eacfc1e4a9cbded4d94acb198c781bb6c6b1ffd"
OPENING_DIFFERENCES = "1de91d5cafcd9ed5616d85b124c8c7b885e09930842bdcaf93871ed04091698d"
BROWSER_KIT = "7d2c12db8f0af030da37e2b9d77adc82e7ecd1b98a8f7051f7b25d20886106e5"
RENEWAL_KIT = "fc83b6f71e2f02a74695dba2d2e2e3472f7a5f31f279ad86402ad849d66f7fd6"
BROWSER_SETUP_KIT = "eb33d4385a05abd1831bcbed01c1a385857abedb263d504c2fdd2101d76227a9"
FACULTY_EDITOR_KIT = "cef5def4adee5cd9b5d2c7044144f8666de25ab6f17fd2f0299919781a5f7493"
DRAFT_EDITOR_KIT = "1a2da37fb68813e0bf3aca106abd97f89368747287b4a96f9c98094e83a0330e"
VERIFIED_STOP_KIT = "39c34287dd8ad88161106f0cde92162e1e6559a6078dffe1eab47c97629e8948"
STUDIO_KIT = "0a1dbed2e923d268f9ef8adba9c71b2365a0b52f468279689aa6599c7bbdfd24"
SEMESTER_CHECK_KIT = "bf0879a828adf9ece0623f41b50c0f17f3027dedf2e1368e0a622100e033ab3a"
RECEIPT_RECOVERY_KIT = "de1d7cd37e43acb28ffb517458fa2f16b9617b2b275ad06172ce23340dad7e54"
RESUME_PRACTICE_KIT = "b366d72ac9eeeec0a0398a2a471b9802202832b58af788bf35089c7497932844"
CAFE_REVIEW_KIT = "1d089cfe8f484e0608f8362d008e795b9a0929de846954757d7a1ca9943eb2f5"
GRADE_CONTINUITY_KIT = "40173da9e1d9fa5b4f6327c9431aeb7dff69e3a7f1911bb1321bad63f4b44b9d"
GRADING_BUDGET_KIT = "2aaa94aa7a026416c1c536a8cfa6365533830664dbe52ed04eb11571ec7ee895"
STUDENT_CONTINUITY_KIT = "e7b921160a03e1a2ced11b39f750ae249bb72a4edf711aed16cf850988775d30"
GRADE_PINS = {
    STUDENT_CONTINUITY_KIT: ("cd66b111eb592e7f0d7fe431841d0886ae05be31b42ae519b907bd8b85a724fa",
                             "9aa4d555ab1edd3c6d29592785ddd554aebe3c98740a1ac5361f064ea44c4431"),
    GRADE_CONTINUITY_KIT: ("c62814367e16d3d30500fa40f7f90abdaf9f3b458c4ca37679ea565ab32a0204",
                           "10b5b4c58aa141866351297269fd052ce4e7cd2258438d728520a02e17cc3e2f"),
    GRADING_BUDGET_KIT: ("7d520ee30984f75cd1078081cbef7fcf937f6d3a90fa1085c88ed91d3811e039",
                         "9aa4d555ab1edd3c6d29592785ddd554aebe3c98740a1ac5361f064ea44c4431"),
}
BROWSER_INSTALLED = "ee576acb3600b6564f9af157dd5099143e4c6846c6ceccaed9d14be55c433184"
BROWSER_DIFFERENCES = "23cb7a04645a2548ba5a773313d0deff2e77d51cae62fabcd337276f07f79ac4"
BASE_INSPECTOR = "809e30d44d21cfff511b7c56d33c36f4444ebaa9f7b7e2c7c44382c29ab14f96"


def _dedicated_reference(files, *, semester, opening, browser, renewal=False, browser_setup=False,
                         faculty_editor=False, draft_editor=False, verified_stop=False, faculty_studio=False,
                         semester_check=False, receipt_recovery=False, resume_practice=False, cafe_review=False,
                         grade_continuity=False, grading_budget=False, student_continuity=False):
    """Specialize only the in-memory reference of the reviewed R10.10 inspector."""
    if sha256(_archive(files)).hexdigest() != BASE_INSPECTOR:
        raise ValueError("Specialized inspection requires the reviewed base inspector")
    path = "installation_review/kit.py"
    source = files[path]
    # Preserve the legacy marker used by the lab check. All dedicated
    # inspectors accept one archive only, before opening any archive member.
    header = source[:source.index(b"PREVIOUS_RELEASE =")]
    editor = source[source.index(b"CASE_MODULES ="):source.index(b"def approved_archives():")]
    checks = source[source.index(b"@dataclass(frozen=True)"):]
    grading_budget = grading_budget or student_continuity
    grade_continuity = grade_continuity or grading_budget
    cafe_review = cafe_review or grade_continuity
    resume_practice = resume_practice or cafe_review
    receipt_recovery = receipt_recovery or resume_practice
    semester_check = semester_check or receipt_recovery
    faculty_studio = faculty_studio or semester_check
    verified_stop = verified_stop or faculty_studio
    draft_editor = draft_editor or verified_stop
    release, pin = ("R10.22", SEMESTER_KIT) if semester else ("R10.11", RECOVERY_KIT)
    if opening or browser:
        release, pin = "R10.23", OPENING_KIT
        editor += (b'CASE_MODULES += ("src/autograde/instructor_draft_browser.py", '
                   b'"src/autograde/instructor_assignment_catalog.py", "src/autograde/instructor_results_query.py", '
                   b'"src/autograde/classroom_state.py", "src/autograde/classroom_commands.py")\n')
    if browser:
        release, pin = ("R10.33", RENEWAL_KIT) if renewal else ("R10.32", BROWSER_KIT)
        editor += b"""\
CASE_MODULES += (
    "src/autograde/python_web_submission.py", "src/autograde/python_web_policy.py",
    "src/autograde/python_lab_browser.py", "src/autograde/python_lab_sharing.py",
    "src/autograde/python_lab_export.py", "src/autograde/student_portal_api.py",
)
BROWSER_ASSETS = (
    "web/src/app/python-lab/frame/route.ts", "web/src/proxy.ts", "web/src/app/student/page.tsx",
    "web/src/features/student/PracticeLaunch.tsx", "web/src/features/student/PracticeEditor.tsx",
    "web/src/features/student/practiceEditor.module.css", "web/src/features/student/practicePackage.ts",
    "web/src/features/student/pythonRunner.ts", "web/src/features/student/PracticeDownload.tsx",
    "web/src/features/student/PythonSubmission.tsx", "web/src/features/student/webSubmission.ts",
    "web/src/features/student/StudentPortal.tsx", "web/src/features/student/StudentScores.tsx",
    "web/src/features/student/student.module.css",
)
"""
        if browser_setup or faculty_editor or draft_editor:
            release, pin = "R10.34", BROWSER_SETUP_KIT
            editor += b"""\
CASE_MODULES += ("src/autograde/instructor_assignment_handoff.py", "src/autograde/instructor_web.py")
BROWSER_ASSETS += (
    "web/src/features/student/StudentHome.tsx", "web/src/features/student/client.ts",
    "web/src/features/student/scoreboard.ts",
)
"""
        if faculty_editor or draft_editor:
            release, pin = "R10.35", FACULTY_EDITOR_KIT
            # These are first-party runtime files. The semester comparison
            # below checks every member against the wheel, and python_env
            # independently checks the installed site-packages against it.
            editor += b"""\
FACULTY_FILES = (
    "src/autograde/python_faculty.py",
    "src/autograde/workshops/faculty/editor.html",
    "src/autograde/workshops/faculty/author_archive.js",
    "src/autograde/workshops/faculty/author_assessment.js",
    "src/autograde/workshops/faculty/author_read.js",
)
"""
            if draft_editor:
                release, pin = "R10.36", DRAFT_EDITOR_KIT
                editor += b"""\
FACULTY_FILES += ("src/autograde/workshops/faculty/author_draft.js",)
CASE_MODULES += ("src/autograde/assignment_admin.py", "src/autograde/instructor_semester_web.py")
"""
            if verified_stop:
                release, pin = "R10.37", VERIFIED_STOP_KIT
                # The portal child lives in the wheel. Its guardian and
                # compatibility checks run directly from installed source.
                editor += b"""\
CASE_MODULES += ("src/autograde/pilot_portal_cli.py",)
STOP_SCRIPTS = (
    "scripts/deploy/deploy.py", "scripts/deploy/supervisor.py",
    "scripts/deploy/upgrade_compatibility.py", "scripts/deploy/upgrade_release.py",
    "scripts/deploy/upgrade_backup.py",
)
"""
                checks = checks.replace(b"        package = source(wheel)", b"""\
        if not set(STOP_SCRIPTS) <= manifest.keys():
            raise ValueError("incomplete shutdown controls")
        for name in STOP_SCRIPTS:
            source(name)
        package = source(wheel)""")
            if faculty_studio:
                release, pin = "R10.38", STUDIO_KIT
                # Keep the renderer outside the faculty asset directory.
                # It and the six runtime files must match the installed wheel.
                editor += b"""\
CASE_MODULES += ("src/autograde/python_faculty_studio.py",)
FACULTY_FILES += (
    "src/autograde/workshops/faculty/faculty_studio.css",
    "src/autograde/workshops/faculty/faculty_studio.html",
    "src/autograde/workshops/faculty/faculty_studio.js",
    "src/autograde/workshops/faculty/faculty_student_export.js",
    "src/autograde/workshops/faculty/studio_runner.js",
    "src/autograde/workshops/faculty/studio_notices.json",
)
"""
            if semester_check:
                release, pin = "R10.39", SEMESTER_CHECK_KIT
                # The semester route itself is required by the draft editor.
                # Require the remaining download pipeline and exactly the six
                # checker assets, even if source and wheel are both incomplete.
                editor += b"""\
SEMESTER_CHECK_ASSETS = (
    "src/autograde/workshops/semester/check.html",
    "src/autograde/workshops/semester/check.css",
    "src/autograde/workshops/semester/check.js",
    "src/autograde/workshops/semester/worker.js",
    "src/autograde/workshops/semester/zip.js",
    "src/autograde/workshops/semester/reconcile.js",
)
CASE_MODULES += SEMESTER_CHECK_ASSETS + (
    "src/autograde/platform_http.py", "src/autograde/instructor_download_web.py",
    "src/autograde/instructor_submission_downloads.py", "src/autograde/semester_results.py",
    "src/autograde/semester_check.py",
)
"""
                checks = checks.replace(b"        package = source(wheel)", b"""\
        checker_assets = {name for name in manifest if name.startswith("src/autograde/workshops/semester/")}
        if checker_assets != set(SEMESTER_CHECK_ASSETS):
            raise ValueError("unexpected semester checker assets")
        package = source(wheel)""")
            if receipt_recovery:
                release, pin = "R10.40", RECEIPT_RECOVERY_KIT
                # Check the receipt, retry and handoff paths in the same digest-verified
                # source reads used for the deployment, portal and server comparisons.
                editor += b"""\
CASE_MODULES += ("src/autograde/instructor_student_preview.py",)
BROWSER_ASSETS += ("web/src/features/student/PendingReceipt.tsx",)
RECEIPT_MARKERS = {
    "scripts/deploy/upgrade_compatibility.py": (b"receipt-recovery-r10.39-r10.40",),
    "src/autograde/student_portal_api.py": (b"python_web_submission.lookup(",),
    "src/autograde/python_web_submission.py": (b"def lookup(", b"MAX_SOURCE = 32 * 1024"),
    "src/autograde/instructor_assignment_handoff.py": (b"data-handoff-setup", b"def starter_size_warning("),
    "src/autograde/instructor_student_preview.py": (b"normalized_starter(", b"starter_size_warning("),
    "src/autograde/instructor_web.py": (b"setup_url=", b"if size_warning:"),
    "src/autograde/python_lab_browser.py": (b"def availability_details(",),
    "src/autograde/python_lab_export.py": (b"def normalized_starter(",),
    "web/src/features/student/PendingReceipt.tsx": (b"function WebSubmissionProgress(", b"attempt.submission_id === receipt.submission_id"),
    "web/src/features/student/StudentPortal.tsx": (b"courseReadRetryAt(error)", b"recovering={recoveringReceipt}", b"Date.now() >= courseRetryAt"),
    "web/src/features/student/StudentScores.tsx": (b"waiting && !attempt", b"tabIndex={-1}"),
    "web/src/features/student/client.ts": (b"function courseReadRetryAt(", b"Retry-After"),
    "web/src/features/student/webSubmission.ts": (b"row.submission_id === receipt.submission_id",),
}
"""
                checks = checks.replace(b'            return content', b"""\
            if any(marker not in content for marker in RECEIPT_MARKERS.get(name, ())):
                raise ValueError("incomplete receipt recovery or instructor handoff")
            return content""")
            if resume_practice:
                release, pin = "R10.41", RESUME_PRACTICE_KIT
                # Keep the R10.40 checks. The course ZIP and browser decoder
                # must ship together, including the five supplemental notices.
                editor += b"""\
NOTICE_FILE = "src/autograde/workshops/faculty/studio_notices.json"
NOTICE_DIGEST = "e21a0edd2a59c036d092af3c136c38dc2999345fabb1ff0e41a1ef5ba004b6de"
RECEIPT_MARKERS["scripts/deploy/upgrade_compatibility.py"] += (b"resume-practice-r10.40-r10.41",)
RECEIPT_MARKERS["src/autograde/python_lab_browser.py"] += (
    NOTICE_DIGEST.encode(), b"def _course_notices(", b"tail = _course_notices()", b"len(original) != 9",
)
RECEIPT_MARKERS.update({
    "web/src/features/student/PracticeLaunch.tsx": (
        b"practice-file-cancel", b"practice-file-replace", b"props.onDraft(selected.preview)",
    ),
    "web/src/features/student/PythonSubmission.tsx": (
        b"setPreparing(active)", b"if (active) setConfirmed(false)", b"onPreparing={onPreparing}",
    ),
    "web/src/features/student/practicePackage.ts": (
        b"165485336486cc4c3c1d3cd7a1bbc4f22e2bd6da2b86639c7c28ab12f5f82310",
        b"afterLesson.every(", b"await digest(suffix) === shell.suffix",
    ),
})
"""
                checks = checks.replace(b'            return content', b"""\
            if name == NOTICE_FILE and manifest[name] != NOTICE_DIGEST:
                raise ValueError("unexpected supplemental browser notices")
            return content""")
            if cafe_review:
                release, pin = "R10.42", CAFE_REVIEW_KIT
                # The bank must agree with the reviewed reference, not just
                # with the copy shipped alongside it in the wheel.
                editor += b"""\
CAFE_BANK = "src/autograde/workshops/python_cafe.json"
CAFE_DIGEST = "fc37fa27ad3f11b4b349cf77bfbf4a6c832154feb968599ad38d89cf4ddbfd3b"
CASE_MODULES += (
    CAFE_BANK, "src/autograde/python_workshop.py", "src/autograde/instructor_assignment_style.py",
    "src/autograde/instructor_feedback.py", "src/autograde/submission_review.py", "src/autograde/platform_state.py",
)
RECEIPT_MARKERS["scripts/deploy/upgrade_compatibility.py"] += (b"cafe-review-r10.41-r10.42",)
RECEIPT_MARKERS["src/autograde/instructor_web.py"] += (b"data-cafe-preset", b"self._cafe_workshops(")
RECEIPT_MARKERS.update({
    "scripts/deploy/deploy.py": (CAFE_BANK.encode(), b"if cafe and CAFE_BANK not in selected:"),
    "src/autograde/python_workshop.py": (CAFE_DIGEST.encode(), b"def cafe_catalog(", b"_cafe_lessons()[preset]"),
    "src/autograde/instructor_assignment_style.py": (b"#campus-cafe .cafe-grid",),
    "src/autograde/instructor_feedback.py": (b"def render_case_changes(", b"submission-case-changes"),
    "src/autograde/platform_state.py": (b"def get_instructor_submission_comparison(",),
    "src/autograde/submission_review.py": (b"state.get_instructor_submission_comparison(", b"render_case_changes(previous, current)"),
})
"""
                checks = checks.replace(b'            return content', b"""\
            if name == CAFE_BANK and manifest[name] != CAFE_DIGEST:
                raise ValueError("unexpected cafe bank")
            return content""")
            if grade_continuity:
                release, pin = ("R10.48", GRADING_BUDGET_KIT) if grading_budget else ("R10.47", GRADE_CONTINUITY_KIT)
                if student_continuity:
                    release, pin = "R10.48.1", STUDENT_CONTINUITY_KIT
                # The wheel alone cannot identify the portal. Pin both approved
                # artifacts and require the term importer, deadlines and feedback.
                manifest, wheel = GRADE_PINS[pin]
                editor += f'MANIFEST_SHA256 = "{manifest}"\nWHEEL_SHA256 = "{wheel}"\n'.encode("ascii")
                editor += b"""\
CASE_MODULES += (
    "src/autograde/instructor_term_import.py", "src/autograde/instructor_term_import_browser.py",
    "src/autograde/python_term_archive.py", "src/autograde/python_term_import.py",
    "src/autograde/instructor_check_feedback.py", "src/autograde/platform_grader.py",
    "src/autograde/platform_bundle_worker.py", "src/autograde/operations_readiness.py",
)
BROWSER_ASSETS += ("web/src/features/student/SubmissionDeadline.tsx",)
RECEIPT_MARKERS["scripts/deploy/upgrade_compatibility.py"] += (
    b"python-term-import-r10.42-r10.43", b"term-schedule-r10.43-r10.44",
    b"practice-guidance-r10.45-r10.46", b"grade-continuity-r10.46-r10.47",
)
RECEIPT_MARKERS["web/src/features/student/StudentPortal.tsx"] += (b"function PracticeRecovery(", b"draftKeyFor(")
RECEIPT_MARKERS.update({
    "src/autograde/instructor_term_import.py": (b"def _weekly(",),
    "src/autograde/instructor_term_import_browser.py": (b"data-term-preview",),
    "src/autograde/python_term_archive.py": (b"def read_archive(",),
    "src/autograde/python_term_import.py": (b"def _schedule(", b"def create("),
    "src/autograde/instructor_check_feedback.py": (b"data-check-add",),
    "src/autograde/platform_grader.py": (b"def _shorten_rubric(", b"_shorten_rubric(rubric, size - "),
    "src/autograde/platform_bundle_worker.py": (b"def pool_status(",),
    "src/autograde/operations_readiness.py": (b"def submission_pool_counts(",),
    "web/src/features/student/SubmissionDeadline.tsx": (b"function SubmissionDeadline(",),
    "web/src/features/student/scoreboard.ts": (b"function scoreRefreshSeconds(",),
})
"""
                checks = checks.replace(b"        package = source(wheel)", b"""\
        if (receipt["manifest_sha256"] != MANIFEST_SHA256 or manifest[wheel] != WHEEL_SHA256
                or receipt.get("wheel_sha256") != WHEEL_SHA256):
            raise ValueError("unexpected grade continuity manifest or wheel")
        package = source(wheel)""")
            if grading_budget:
                # Preserve legacy inspection bytes. The new evaluator, guarded
                # downgrade and instructor recovery UI form one release.
                editor += b"""\
CASE_MODULES += (
    "src/autograde/assignment_admin_grader.py", "src/autograde/fixed_stdio_grader.py",
    "src/autograde/grading_recovery.py", "src/autograde/instructor_grading_recovery.py",
)
RECEIPT_MARKERS["scripts/deploy/upgrade_compatibility.py"] += (
    b"grading-budget-r10.47-r10.48", b"requires_r1047_recipe_check=True",
)
RECEIPT_MARKERS["src/autograde/instructor_web.py"] += (b"recovery.request_batch(", b"fixed_stdio_budget_exhausted")
RECEIPT_MARKERS["src/autograde/platform_bundle_worker.py"] += (b"GRADING_BUDGET_MESSAGE", b"fixed_stdio_budget_exhausted")
RECEIPT_MARKERS.update({
    "scripts/deploy/upgrade_release.py": (b"requires_r1047_recipe_check", b"_RECIPES_BY_TARGET[target]"),
    "src/autograde/assignment_admin_grader.py": (b"raise EvaluationBudgetExhausted()", b"remaining < limit"),
    "src/autograde/fixed_stdio_grader.py": (b"PRE_BUDGET_RECIPE_SHA256", b"require_full_budget=True"),
    "src/autograde/grading_recovery.py": (b"def retry_interrupted_batch(", b"latest_only=True"),
    "src/autograde/instructor_grading_recovery.py": (b"def request_batch(", b"retry_interrupted_batch("),
})
"""
            if student_continuity:
                # This web-only patch retains R10.48's wheel. Its starter and
                # acknowledgement must be tied to the student's exact draft.
                editor = editor.replace(b"props.onDraft(selected.preview)",
                                        b"props.onDraft(selected.preview, next.lesson.starter)")
                editor += b"""\
RECEIPT_MARKERS["web/src/features/student/StudentPortal.tsx"] += (
    b"draft?.revision === revision && draft.code === preview",
    b"draft?.pendingRequest === requestId", b"lostRenewal.current", b"warnBeforeLeaving",
)
RECEIPT_MARKERS["web/src/features/student/PythonSubmission.tsx"] += (
    b"props.begin(id, file.preview)", b"props.onAccepted(receipt, id)",
)
RECEIPT_MARKERS["web/src/features/student/student.module.css"] = (b".draftShelf",)
"""
            editor += b"CASE_MODULES += FACULTY_FILES\n"
            checks = checks.replace(b"        package = source(wheel)", b"""\
        faculty_assets = {name for name in manifest if name.startswith("src/autograde/workshops/faculty/")}
        if faculty_assets != set(FACULTY_FILES[1:]):
            raise ValueError("unexpected faculty editor assets")
        package = source(wheel)""")
        # The browser implementation is not in the server wheel. Also
        # require the reviewed portal paths in the pinned source archive.
        checks = checks.replace(b"        package = source(wheel)", b"""\
        if not set(BROWSER_ASSETS) <= manifest.keys():
            raise ValueError("incomplete browser practice")
        for name in BROWSER_ASSETS:
            source(name)
        package = source(wheel)""")
    if semester or opening or browser:
        editor += (b'CASE_MODULES += ("src/autograde/instructor_import_browser.py", '
                   b'"src/autograde/instructor_semester_picker.py", "src/autograde/python_semester.py", '
                   b'"src/autograde/workshops/python_semester.json")\n')
        # Verify the entire shipped application against its source snapshot,
        # including data files and modules shared with non-semester routes.
        checks = checks.replace(b"                for name in CASE_MODULES:", b"""\
                expected = sorted(name for name in manifest if name.startswith("src/autograde/"))
                actual = sorted("src/" + name for name in server.namelist() if name.startswith("autograde/"))
                if expected != actual or not set(CASE_MODULES) <= set(expected):
                    raise ValueError("incomplete semester package")
                for name in expected:""")
    data = (header + f'RELEASE = "{release}"\nKIT_SHA256 = "{pin}"\n'.encode("ascii")
            + editor + b'CASE_MODULES += ("src/autograde/restore_students.py",)\n\n'
            + b"def approved_archives():\n    return ((RELEASE, KIT_SHA256),)\n\n\n" + checks)
    compile(data, path, "exec", dont_inherit=True)
    files[path] = data


def _application(source, *, recovery=False, semester=False, opening=False, browser=False, renewal=False,
                 browser_setup=False, faculty_editor=False, draft_editor=False, verified_stop=False,
                 faculty_studio=False, semester_check=False, receipt_recovery=False, resume_practice=False,
                 cafe_review=False, grade_continuity=False, grading_budget=False, student_continuity=False):
    browser_modes = (browser, renewal, browser_setup, faculty_editor, draft_editor, verified_stop,
                     faculty_studio, semester_check, receipt_recovery, resume_practice, cafe_review,
                     grade_continuity, grading_budget, student_continuity)
    if sum((recovery, semester, opening, *browser_modes)) > 1:
        raise ValueError("Choose only one inspector release")
    if source.resolve(strict=True) != source:
        raise ValueError("Expected an unlinked source directory")
    files = {"__main__.py": ENTRY}
    for name in SOURCES:
        path = source / name
        if path.is_symlink() or not path.is_file() or path.stat().st_nlink != 1:
            raise ValueError("Expected a single, regular source file")
        data = path.read_bytes()
        compile(data, name, "exec", dont_inherit=True)
        files["installation_review/" + name] = data
    uses_browser = any(browser_modes)
    if recovery or semester or opening or uses_browser:
        _dedicated_reference(files, semester=semester, opening=opening, browser=uses_browser,
                             renewal=renewal, browser_setup=browser_setup, faculty_editor=faculty_editor,
                             draft_editor=draft_editor, verified_stop=verified_stop, faculty_studio=faculty_studio,
                             semester_check=semester_check, receipt_recovery=receipt_recovery,
                             resume_practice=resume_practice, cafe_review=cafe_review,
                             grade_continuity=grade_continuity, grading_budget=grading_budget,
                             student_continuity=student_continuity)
    return _archive(files)


def _archive(files, prefix=""):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name, data in files.items():
            info = zipfile.ZipInfo(prefix + name, (2000, 1, 1, 0, 0, 0))
            info.create_system = 3
            info.external_attr = (stat.S_IFREG | 0o600) << 16
            archive.writestr(info, data, compress_type=zipfile.ZIP_DEFLATED if prefix else zipfile.ZIP_STORED)
    return buffer.getvalue()


def _publish(target, content):
    if os.path.lexists(target) or target.parent.resolve(strict=True) != target.parent:
        raise ValueError("Specify a new file in an existing folder, without links")
    with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
        staged = Path(tmp) / "inspection"
        staged.write_bytes(content)
        staged.chmod(0o600)
        os.link(staged, target)


def build(output: Path, *, source=ROOT / "installation_review", recovery=False, semester=False, opening=False,
          browser=False, renewal=False, browser_setup=False, faculty_editor=False, draft_editor=False,
          verified_stop=False, faculty_studio=False, semester_check=False, receipt_recovery=False, resume_practice=False,
          cafe_review=False, grade_continuity=False, grading_budget=False, student_continuity=False):
    if output.suffix != ".pyz":
        raise ValueError("Specify a new .pyz output")
    content = _application(source, recovery=recovery, semester=semester, opening=opening, browser=browser,
                           renewal=renewal, browser_setup=browser_setup, faculty_editor=faculty_editor,
                           draft_editor=draft_editor, verified_stop=verified_stop, faculty_studio=faculty_studio,
                           semester_check=semester_check, receipt_recovery=receipt_recovery,
                           resume_practice=resume_practice, cafe_review=cafe_review,
                           grade_continuity=grade_continuity, grading_budget=grading_budget,
                           student_continuity=student_continuity)
    _publish(output.absolute(), content)
    return {"sha256": sha256(content).hexdigest(), "files": len(SOURCES) + 1}


def _report(read, folder, pin):
    checks = read(folder / "SHA256SUMS", 1024)
    if sha256(checks).hexdigest() != pin:
        raise ValueError("Expected the approved synthetic inspection report")
    files = {"SHA256SUMS": checks}
    for line in checks.decode("ascii").splitlines():
        digest, name = line.split("  ")
        if name not in {"inventory.json", "index.html", "components.cdx.json"} or name in files:
            raise ValueError("Unexpected report member")
        content = read(folder / name, 1 << 20)
        if sha256(content).hexdigest() != digest:
            raise ValueError("Changed inspection report")
        files[name] = content
    return files


def _browser_template(template, installed, differences):
    """Reuse the offline CLI guide, with counts from the two pinned browser reports."""
    clean = json.loads(installed["inventory.json"])
    changed = json.loads(differences["inventory.json"])
    if (clean.get("passed") is not True or changed.get("passed") is not False
            or type(clean.get("source_count")) is not int
            or "components.cdx.json" not in installed or "components.cdx.json" in differences):
        raise ValueError("Expected matching and changed browser reports")
    problems = sum(item["status"] in {"missing", "mismatch", "unexpected"} for item in changed["components"])
    optional = sum(item["status"] == "optional_absent" for item in clean["components"])
    before, start, body = template.decode().partition("<details>")
    guide, end, _ = body.partition("</details>")
    if not start or not end or not before:
        raise ValueError("Missing installation review guide")
    return f"""<header><div><b><mark aria-hidden="true">&gt;_</mark> Autograde</b><span>기관 설치본 · @RELEASE@</span></div></header>
<main>
<small>Python 수업 · 전산 담당자용</small>
<h1>학생 포털과 채점 서버 설치 점검</h1>
<p>같은 모의 수업 환경에서 설치 직후와 일부 파일을 변경한 뒤의 결과를 비교하세요. 인터넷 연결 없이 열 수 있습니다.</p>
<section aria-label="설치 점검 사례">
<article><small>01 &nbsp; 설치 직후</small><h2>원본과 일치</h2>
<p>배포 원본 {clean['source_count']}개와 Python 및 웹 구성 항목 {len(clean['components'])}건을 대조했습니다. 이 중 선택 항목 {optional}건은 이 환경에 설치되지 않았습니다.</p>
<a href="installed/index.html">설치 보고서 열기 →</a>
<a href="installed/components.cdx.json">구성 목록 열기 · CycloneDX</a></article>
<article><small>02 &nbsp; 변경과 누락을 재현한 결과</small><h2>원본 {len(changed['changed_sources'])}개와 패키지 {problems}개 차이</h2>
<p>실습 ZIP, 브라우저 편집기와 실행 환경, 웹 제출 코드의 변경과 누락을 확인하세요. ‘확인 필요’를 선택하면 서버 패키지와 React도 보입니다. 복구 후 보고서는 설치 직후와 일치했습니다.</p>
<a href="differences/index.html">변경 내역 확인하기 →</a></article>
</section>
<h2>학교 서버에서 점검하기</h2>
<p>이 도구는 @RELEASE@ 설치본 전용입니다. 설치 폴더의 파일을 변경하지 않습니다. 실제 웹 화면과 채점 동작은 아래 절차로 따로 확인하세요.</p>
<details>{guide}</details>
<h2>수업 전 교수자와 함께 확인하기</h2>
<ol>
<li>모의 분반에 Python 자전거 대여료 과제를 공개하고 <b>연습 ZIP 배포</b>와 <b>웹 공식 제출</b>을 모두 허용합니다.</li>
<li>별도 Chrome 프로필에서 모의 학생으로 로그인하고 <b>브라우저에서 실습 → 예제 실행</b>을 누릅니다. 연습만으로는 점수가 등록되지 않습니다.</li>
<li><b>제출 전 확인하기</b>에서 코드를 확인해 공식 제출합니다. 답안을 수정해 재제출한 후 이번 점수, 이전 최고점, 학기 정산의 제출 파일을 대조합니다.</li>
</ol>
<footer>전산 담당자용 모의 시험 자료입니다. 학생에게 전달하지 마세요. 재배포 권한, 발행자 서명과 학교 현장 인수는 별도 확인이 필요합니다.</footer>
</main></body></html>
""".encode()


def build_review(output: Path, kit: Path, reports: Path, *, semester=False, opening=False, browser=False):
    """Package only the synthetic fixture from test_installation_inventory.py."""
    source = ROOT / "installation_review"
    reference = runpy.run_path(str(source / "kit.py"))
    if sum((semester, opening, browser)) > 1:
        raise ValueError("Choose only one inspector release")
    if browser:
        release, pin, baseline, altered = "R10.32", BROWSER_KIT, BROWSER_INSTALLED, BROWSER_DIFFERENCES
    elif opening:
        release, pin, baseline, altered = "R10.23", OPENING_KIT, OPENING_INSTALLED, OPENING_DIFFERENCES
    elif semester:
        release, pin, baseline, altered = "R10.22", SEMESTER_KIT, SEMESTER_INSTALLED, SEMESTER_DIFFERENCES
    else:
        release, pin, baseline, altered = reference["RELEASE"], reference["KIT_SHA256"], INSTALLED, DIFFERENCES
    name = "Autograde-Installation-Review-" + release
    if output.name != name + ".zip":
        raise ValueError(f"Specify {name}.zip as the output")
    read = reference["_read"]
    original = read(kit, 16 << 20)
    if sha256(original).hexdigest() != pin:
        raise ValueError("Expected the matching trial installer")
    installed = _report(read, reports / "installed", baseline)
    if _report(read, reports / "restored", baseline) != installed:
        raise ValueError("Restoration differs from the original report")
    differences = _report(read, reports / "differences", altered)
    start = read(source / "start.html", 65536)
    if semester or opening or browser:
        # Reuse the reviewed offline styles and CSP, keeping the old report unchanged.
        head, tag, _ = start.partition(b"<body>")
        if not tag:
            raise ValueError("Missing installation review page header")
        template = read(source / "semester.html", 65536)
        if template.count(b"@RELEASE@") != 2 or template.count(b"@OPENING@") != 1:
            raise ValueError("Unexpected semester review template")
        if browser:
            template = _browser_template(template, installed, differences)
        note = ("<li>모의 학생 한 명만 등록한 분반이면 제출 현황에서 <b>제출 1명, 미제출 0명</b>을 확인합니다. "
                "수령 예정 과제는 시작 시각까지 집계와 교실의 과제 목록에서 제외됩니다.</li>\n" if opening else "")
        start = head + tag + template.replace(b"@RELEASE@", release.encode()).replace(b"@OPENING@", note.encode())
    files = {"Autograde-Inspect.pyz": _application(source, semester=semester, opening=opening, browser=browser),
             "Autograde-Institution-Python.tar.gz": original, "START.html": start}
    for group, entries in (("differences", differences), ("installed", installed)):
        files.update({group + "/" + path: data for path, data in sorted(entries.items())})
    files["SHA256SUMS"] = "".join(f"{sha256(data).hexdigest()}  {path}\n" for path, data in files.items()).encode()
    content = _archive(files, name + "/")
    _publish(output.absolute(), content)
    return dict(sha256=sha256(content).hexdigest(), size=len(content), files=len(files),
                inspector_sha256=sha256(files["Autograde-Inspect.pyz"]).hexdigest())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--output", type=Path, required=True)
    variants = parser.add_mutually_exclusive_group()
    variants.add_argument("--recovery", action="store_true",
                          help="Build only the R10.11 recovery inspector (.pyz). Default: R10.10 inspector.")
    variants.add_argument("--semester", action="store_true",
                          help="Build the R10.22 Python semester inspector or review ZIP.")
    variants.add_argument("--opening", action="store_true",
                          help="Build the R10.23 Python semester inspector or review ZIP.")
    variants.add_argument("--browser", action="store_true",
                          help="Build the R10.32 browser practice inspector or review ZIP.")
    variants.add_argument("--renewal", action="store_true", help="Build the R10.33 portal inspector.")
    variants.add_argument("--browser-setup", action="store_true",
                          help="Build only the R10.34 browser setup and submission recovery inspector (.pyz).")
    variants.add_argument("--faculty-editor", action="store_true",
                          help="Build only the R10.35 faculty Python lesson editor inspector (.pyz).")
    variants.add_argument("--draft-editor", action="store_true",
                          help="Build only the R10.36 Python lesson draft and feedback inspector (.pyz).")
    variants.add_argument("--verified-stop", action="store_true",
                          help="Build only the R10.37 verified portal shutdown inspector (.pyz).")
    variants.add_argument("--faculty-studio", action="store_true",
                          help="Build only the R10.38 faculty Python Studio inspector (.pyz).")
    variants.add_argument("--semester-check", action="store_true",
                          help="Build only the R10.39 semester download checker inspector (.pyz).")
    variants.add_argument("--receipt-recovery", action="store_true",
                          help="Build only the R10.40 submission receipt recovery and instructor handoff inspector (.pyz).")
    variants.add_argument("--resume-practice", action="store_true",
                          help="Build only the R10.41 practice file and browser notices inspector (.pyz).")
    variants.add_argument("--cafe-review", action="store_true",
                          help="Build only the R10.42 cafe and submission comparison inspector (.pyz).")
    variants.add_argument("--grade-continuity", action="store_true",
                          help="Build only the R10.47 grade continuity inspector (.pyz).")
    variants.add_argument("--grading-budget", action="store_true",
                          help="Build only the R10.48 grading budget and batch recovery inspector (.pyz).")
    variants.add_argument("--student-continuity", action="store_true",
                          help="Build only the R10.48.1 student draft and receipt continuity inspector (.pyz).")
    parser.add_argument("--kit", type=Path, help="Approved installer, for packaging the review ZIP only")
    parser.add_argument("--reports", type=Path, help="Synthetic installed, differences and restored reports")
    args = parser.parse_args()
    if bool(args.kit) != bool(args.reports):
        parser.error("Use --kit and --reports together")
    for flag in ("recovery", "renewal", "browser_setup", "faculty_editor", "draft_editor", "verified_stop",
                 "faculty_studio", "semester_check", "receipt_recovery", "resume_practice", "cafe_review",
                 "grade_continuity", "grading_budget", "student_continuity"):
        if getattr(args, flag) and args.kit:
            parser.error(f"--{flag.replace('_', '-')} builds only a .pyz inspector. Omit --kit and --reports.")
    try:
        options = dict(semester=args.semester, opening=args.opening, browser=args.browser)
        result = (build_review(args.output, args.kit, args.reports, **options) if args.kit
                  else build(args.output, recovery=args.recovery, renewal=args.renewal,
                             browser_setup=args.browser_setup, faculty_editor=args.faculty_editor,
                             draft_editor=args.draft_editor, verified_stop=args.verified_stop,
                             faculty_studio=args.faculty_studio, semester_check=args.semester_check,
                             receipt_recovery=args.receipt_recovery, resume_practice=args.resume_practice,
                             cafe_review=args.cafe_review, grade_continuity=args.grade_continuity,
                             grading_budget=args.grading_budget, student_continuity=args.student_continuity, **options))
        print(json.dumps(result))
    except (OSError, ValueError, SyntaxError) as exc:
        parser.error(str(exc))
