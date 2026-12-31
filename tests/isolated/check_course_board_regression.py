"""Run the instructor course board regression suite in one disposable workspace."""
from argparse import ArgumentParser
import json
import os
from pathlib import Path
import subprocess
import sys
from xml.etree import ElementTree

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from scripts.maintenance import qa_run, stable_run
from scripts.qa_files import _cli_path, _read, _require


MODULES = (
    "tests/integration/test_accepted_assignment_catalog.py",
    "tests/integration/test_admin_overview.py",
    "tests/integration/test_assignment_delivery_review.py",
    "tests/integration/test_assignment_document_delivery.py",
    "tests/integration/test_assignment_notice_identity.py",
    "tests/integration/test_assignment_participation.py",
    "tests/integration/test_assignment_picker.py",
    "tests/integration/test_assignment_role_consistency.py",
    "tests/integration/test_course_deadlines.py",
    "tests/integration/test_course_open_submissions.py",
    "tests/integration/test_course_overview_counts.py",
    "tests/integration/test_course_start.py",
    "tests/integration/test_instructor_account_history.py",
    "tests/integration/test_instructor_assignment_context.py",
    "tests/integration/test_instructor_assignment_list_controls.py",
    "tests/integration/test_instructor_browser.py",
    "tests/integration/test_instructor_browser_auth.py",
    "tests/integration/test_instructor_documents.py",
    "tests/integration/test_instructor_grant_picker.py",
    "tests/integration/test_instructor_portal.py",
    "tests/integration/test_instructor_python.py",
    "tests/integration/test_instructor_students.py",
    "tests/integration/test_instructor_task_navigation.py",
    "tests/integration/test_instructor_ux.py",
    "tests/integration/test_instructor_web.py",
    "tests/integration/test_instructor_web_api.py",
    "tests/integration/test_live_course_board_auth.py",
    "tests/integration/test_portal_ui_navigation.py",
    "tests/integration/test_preparation_roster_web.py",
    "tests/integration/test_python_browser_readiness.py",
    "tests/integration/test_python_publish_browser.py",
    "tests/integration/test_python_readiness.py",
    "tests/integration/test_student_assignment_link.py",
    "tests/integration/test_student_records.py",
    "tests/integration/test_student_records_html.py",
    "tests/integration/test_student_records_http.py",
    "tests/unit/test_assignment_handoff.py",
    "tests/unit/test_browser_setup_ui.py",
    "tests/unit/test_bundle_platform_state.py",
    "tests/unit/test_course_admin.py",
    "tests/unit/test_course_summary_scope.py",
    "tests/unit/test_dashboard_scope.py",
    "tests/unit/test_instructor_browser_sessions.py",
    "tests/unit/test_instructor_identity.py",
    "tests/unit/test_instructor_practice_setup.py",
    "tests/unit/test_instructor_trial.py",
    "tests/unit/test_learning_runtime.py",
    "tests/unit/test_platform_service.py",
    "tests/unit/test_platform_service_bundle.py",
    "tests/unit/test_portal_candidate.py",
    "tests/unit/test_portal_source_bundle.py",
    "tests/unit/test_publication_lesson.py",
    "tests/unit/test_python_browser_schedule.py",
    "tests/unit/test_python_web_policy.py",
    "tests/unit/test_student_scores_view.py",
    "tests/unit/test_web_design_shell.py",
)


def run(media, output):
    _require(media.is_dir() and media.resolve() == media, "원본 보관 경로를 확인하세요.")
    _require(len(MODULES) == len(set(MODULES)), "시험 목록이 중복됩니다.")
    with stable_run.attempt(output, media) as (work, report):
        xml = work / "results.xml"
        env = {k: v for k, v in os.environ.items() if not k.startswith(("PYTEST_", "PYTHON"))}
        env.update(AUTOGRADE_SOURCE_TEST_KITS=str(media), PYTEST_DISABLE_PLUGIN_AUTOLOAD="1",
                   PYTHONDONTWRITEBYTECODE="1", PYTHONPATH=os.pathsep.join((".", "src", "tests/integration")))
        command = [sys.executable, "-B", "-m", "pytest", "-p", "no:cacheprovider", "-q", "--tb=short",
                   "--basetemp", work / "pytest", "--junitxml", xml, *MODULES]
        with (work / "tests.log").open("xb") as log:
            subprocess.run(command, cwd=ROOT, env=env, check=True, stdout=log, stderr=subprocess.STDOUT)
        passed = qa_run.verified_cases(xml, MODULES)
        cases = ElementTree.parse(xml).findall(".//testcase")
        _require(len({(row.attrib["classname"], row.attrib["name"]) for row in cases}) == passed,
                 "시험 보고서에 중복된 사례가 있습니다.")
        report.update(passed=True, production_approved=False, modules=list(MODULES), unique_tests=passed,
                      failures=0, errors=0, skipped=0)
    _require(json.loads(_read(output / "summary.json", 32768)) == dict(report, scratch_removed=True),
             "시험에 통과했지만 임시 파일이 사용 중입니다. 정리 기록을 확인하세요.")
    print(f"PASS · {len(MODULES)} modules, {passed} unique tests, scratch removed")


if __name__ == "__main__":
    if not (__debug__ and sys.flags.isolated and sys.dont_write_bytecode and os.getuid() == os.geteuid() != 0):
        raise SystemExit("Use python3.12 -IB as an unprivileged QA user.")
    os.umask(0o077)
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ("media", "output"):
        parser.add_argument("--" + name, type=_cli_path, required=True)
    run(**vars(parser.parse_args()))
