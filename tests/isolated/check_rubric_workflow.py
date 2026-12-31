"""Disposable instructor rubric and version review. No external origin, real accounts or student files."""
import argparse
from hashlib import sha256
import os
from pathlib import Path
import re
import socket
import stat
import subprocess
import sys

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / 'scripts'), str(ROOT / 'src'), str(Path(__file__).resolve().parent)]
import check_nextjs_pilot as pilot
from check_student_portal_fixture import seed
from autograde.rubric_assessment import SubmissionEvidenceSource
from autograde.rubric_catalog import open_web_catalog
from maintenance import qa_run


SUITES = {
    'automatic': (
        'tests/integration/test_rubric_case_evidence.py',
        'tests/integration/test_rubric_auto_authoring.py',
        'tests/unit/test_rubric_case_display.py',
    ),
    'feedback': (
        'tests/integration/test_student_attempt_feedback.py',
        'tests/integration/test_review_feedback_access.py',
        'tests/integration/test_instructor_case_comparison.py',
        'tests/integration/test_instructor_case_filter.py',
        'tests/unit/test_platform_grader.py',
    ),
    'rubrics': (
        'tests/integration/test_instructor_rubric.py',
        'tests/integration/test_connected_rubric_assessment.py',
        'tests/integration/test_rubric_privacy_archive.py',
        'tests/integration/test_rubric_assignment_deletion.py',
        'tests/integration/test_rubric_write_lifecycle.py',
        'tests/integration/test_rubric_local_workflow.py',
        'tests/unit/test_rubric_engine.py',
        'tests/integration/test_rubric_authoring.py',
    ),
    'navigation': (
        'tests/integration/test_instructor_stable_menu.py',
        'tests/integration/test_instructor_responsive.py',
        'tests/integration/test_portal_ui_navigation.py',
        'tests/integration/test_instructor_web.py',
        'tests/integration/test_instructor_task_navigation.py',
        'tests/integration/test_instructor_assignment_list_controls.py',
        'tests/integration/test_course_open_submissions.py',
        'tests/integration/test_assignment_role_consistency.py',
        'tests/unit/test_web_design_shell.py',
    ),
    'cleanup': ('tests/unit/test_qa_run.py',),
}


def fingerprints():
    paths = {Path(__file__).resolve().relative_to(ROOT), Path('scripts/maintenance/qa_run.py'),
             Path('tests/isolated/compiled_rubric.py'), Path('scripts/check_nextjs_pilot.py'),
             Path('scripts/check_student_portal_fixture.py')}
    paths.update(Path(file) for files in SUITES.values() for file in files)
    for name in ('instructor_assignment_catalog', 'instructor_browser', 'instructor_rubric',
                 'platform_state', 'platform_grader', 'published_grade', 'rubric_cases',
                 'assignment_admin_grader', 'assignment_admin', 'platform_bundle_worker',
                 'instructor_rubric_assessment', 'instructor_web', 'platform_http',
                 'rubric_assessment', 'rubric_authoring', 'rubric_catalog', 'rubric_engine', 'rubric_store'):
        paths.add(Path('src/autograde') / (name + '.py'))
    return {p.as_posix(): sha256((ROOT / p).read_bytes()).hexdigest() for p in sorted(paths)}


def run_regressions(work):
    env = {k: v for k, v in os.environ.items() if not k.startswith(('PYTEST_', 'PYTHON'))}
    env.update(PYTHONPATH=os.pathsep.join(map(str, (ROOT, ROOT / 'src', ROOT / 'tests/integration'))),
               PYTEST_DISABLE_PLUGIN_AUTOLOAD='1', AUTOGRADE_SOURCE_TEST_KITS=str(ROOT.parent / 'output'))
    results = {}
    for name, files in SUITES.items():
        xml = work / (name + '.xml')
        with (work / (name + '.log')).open('xb') as log:
            proc = subprocess.run([sys.executable, '-B', '-m', 'pytest', '-p', 'no:cacheprovider',
                                   '-q', '--tb=short', '--basetemp', work / name, '--junitxml', xml, *files],
                                  cwd=ROOT, env=env, stdout=log, stderr=subprocess.STDOUT)
            if proc.returncode:
                raise RuntimeError(f'{name} 시험에 실패했습니다. 기록을 확인하세요. {log.name}')
        results[name] = qa_run.verified_cases(xml, files)
    return results


def exercise(page, origin, output, width, js):
    page.set_default_timeout(6000)
    errors, pictures, seen = [], {}, []
    page.on('pageerror', lambda err: errors.append(type(err).__name__))
    page.on('dialog', lambda dialog: dialog.accept())
    page.on('response', lambda res: errors.append(res.status) if res.status >= 500 else None)

    def check(stage):
        assert page.url.startswith(origin + '/'), stage
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1"), stage
        assert not errors, (stage, errors)
        seen.append(stage)
        if width in (375, 1366) and stage in ('write', 'preview', 'submissions', 'result'):
            name = f'{stage}-{width}.png'
            png = page.screenshot(full_page=True)
            with (output / name).open('xb') as handle:
                handle.write(png)
            assert png.startswith(b'\x89PNG') and (output / name).read_bytes() == png
            pictures[name] = sha256(png).hexdigest()

    def button(name):
        page.get_by_role('button', name=name, exact=True).click()

    def link(name):
        page.get_by_role('link', name=name, exact=True).click()

    base = '/courses/' + pilot.COURSE + '/instructor/rubrics'
    assert page.goto(origin + base).ok
    link('루브릭 등록')
    page.locator('#q').fill('반복자')
    button('검색')
    expect(page.get_by_role('link', name=re.compile('^평가 기준 작성 · 과제 '))).to_have_count(2)
    check('selection')
    link('평가 기준 작성 · 과제 03 · 반복자 실습')
    expect(page.locator('main')).not_to_contain_text('qa_feedback')
    page.locator('#name').fill('반복자 구현 평가')
    page.locator('#c0_title').fill('순회 순서')
    page.locator('#c0_description').fill('모든 원소를 입력 순서대로 한 번씩 방문한다.')
    page.locator('#c0_points').fill('60')
    page.locator('#c0_partial').fill('일부 원소만 순서대로 방문한다.')
    button('항목 추가')
    expect(page.locator('#c0_title')).to_have_value('순회 순서')
    page.locator('#c1_title').fill('빈 입력 처리')
    page.locator('#c1_description').fill('원소가 없을 때 순회를 바로 종료한다.')
    page.locator('#c1_points').fill('30')
    if js:
        expect(page.locator('[data-rubric-total]')).to_contain_text('10점 부족')
    button('배점·수준 미리보기')
    expect(page.locator('main')).to_contain_text('배점 합계 90점')
    expect(page.locator('#c0_partial')).to_have_value('일부 원소만 순서대로 방문한다.')
    page.locator('#c1_points').fill('40')
    if js:
        expect(page.locator('[data-rubric-total]')).to_contain_text('배점 일치')
    check('recovery')
    button('배점·수준 미리보기')
    expect(page.locator('main')).to_contain_text('과제 03 · 반복자 실습')
    expect(page.locator('main')).to_contain_text('총 배점 100점')
    check('preview')
    page.locator('input[name=confirm]').check()
    button('이 버전 등록')
    expect(page.locator('main')).to_contain_text('과제 03 · 반복자 실습')
    root = page.url
    check('detail')
    link('최신 기준으로 새 버전 작성')
    expect(page.locator('#c1_title')).to_have_value('빈 입력 처리')
    expect(page.locator('main')).to_contain_text('버전 2')
    check('write')
    assert page.goto(root).ok
    page.locator('input[name=confirm]').check()
    button('평가 사용 승인')
    link('제출물 선택·루브릭 평가')
    expect(page.locator('main')).to_contain_text('버전 1 · 이전 제출')
    expect(page.locator('main')).to_contain_text('버전 2 · 최신 제출')
    check('submissions')
    link('이 제출 평가 · 20260001 · 버전 2 · 최신 제출')
    for index, level in enumerate(('partial', 'met')):
        prefix = f'#review_{index}_'
        page.locator(prefix + 'level').select_option(level)
        expect(page.locator(prefix + 'file')).to_have_value('0')
        for field, value in (('start', '1'), ('end', '1'), ('reason', '첫 줄의 순회 종료 조건을 확인했습니다.')):
            page.locator(prefix + field).fill(value)
    page.locator('input[name=confirm]').check()
    check('review')
    if js:
        reasons = [page.locator(f'#review_{index}_reason') for index in range(2)]
        for reason in reasons:
            reason.fill('한' * 3900)
        button('평가 기록 저장')
        expect(page.locator('[data-save-status]')).to_contain_text('전송 한도(64 KiB)')
        for reason in reasons:
            expect(reason).to_have_value('한' * 3900)
            reason.fill('첫 줄의 순회 종료 조건을 확인했습니다.')
        check('oversize-recovery')
    button('평가 기록 저장')
    expect(page.locator('main')).to_contain_text('70.00 / 100점')
    expect(page.locator('main')).to_contain_text('20260001 · 제출 버전 2')
    check('result')
    link('이 제출의 평가 이력')
    check('history')
    link('제출 목록으로 돌아가기')
    expect(page.locator('main')).to_contain_text('과제 03 · 반복자 실습')
    check('return')
    return dict(width=width, javascript=js, stages=seen, screenshots=pictures)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--with-tests', action='store_true', help='Run the rubric, navigation and cleanup suites first.')
    parser.add_argument('--compile-synthetic', action='store_true',
                        help='Also compile and grade two built-in, trusted C/C++ examples with pilot-local.')
    args = parser.parse_args()
    output = args.output.absolute()
    if not __debug__ or output.parent.resolve() != output.parent or not output.is_relative_to(ROOT / 'build'):
        parser.error('Use normal Python and a new output directory under build/.')
    with qa_run.attempt(output, ROOT.parent / 'output') as (work, report), sync_playwright() as pw:
        report['inputs_sha256'] = fingerprints()
        if args.with_tests:
            report['tests'] = run_regressions(work)
        if args.compile_synthetic:
            from compiled_rubric import seed_compiled, exercise_compiled
            report['compiled'] = []
        browser = pw.chromium.launch(channel='chrome', chromium_sandbox=True)
        checks = []
        for width, js in ((1366, True), (375, True), (320, False)):
            with socket.socket() as sock:
                sock.bind(('127.0.0.1', 0))
                port = sock.getsockname()[1]
            origin = pilot.WEB_ORIGIN = pilot.API_ORIGIN = f'http://127.0.0.1:{port}'
            trial = work / str(width)
            trial.mkdir()
            fixture = pilot.PilotFixture(trial)
            seed(fixture, scenario='roles')
            if args.compile_synthetic:
                lang = 'c' if width == 375 else 'cpp'
                ids = seed_compiled(fixture, lang)
            ui = fixture.instructor
            ui.rubrics = open_web_catalog(ui.assignments.paths, ui.catalog, pilot.SECRET,
                evidence_source=SubmissionEvidenceSource(fixture.state, fixture.bundles))
            ui.submission_review = lambda key, auth, sid, index, **opts: fixture.services[key].instructor_submission_page(
                auth, sid, index, **opts)
            with pilot.serving(fixture.portal, origin, port), browser.new_context(
                    viewport=dict(width=width, height=900), locale='ko-KR', service_workers='block',
                    color_scheme='dark' if width == 375 else 'light', java_script_enabled=js,
                    http_credentials=dict(origin=origin, username='teacher', password=pilot.PASSWORD)) as client:
                client.route('**/*', lambda route: route.continue_() if route.request.url.startswith(origin + '/') else route.abort())
                checks.append(exercise(client.new_page(), origin, output, width, js))
                if args.compile_synthetic:
                    report['compiled'].append(exercise_compiled(client.new_page(), fixture, origin,
                                                                output, width, lang, ids, js))
            expected = 2 if args.compile_synthetic else 1
            with ui.rubrics.store._connect(read_only=True) as db:
                assert db.execute('SELECT COUNT(*) FROM rubric_web_assessments').fetchone()[0] == expected
            assert ui.rubrics.store.list_versions(pilot.COURSE)['count'] == expected
        browser.close()
        assert fingerprints() == report['inputs_sha256'], '시험 중 입력 파일이 바뀌어 시험 자료를 보존합니다.'
        for check in checks + report.get('compiled', []):
            for name, digest in check['screenshots'].items():
                assert sha256((output / name).read_bytes()).hexdigest() == digest
        report.update(passed=True, production_approved=False, synthetic=True, chrome=browser.version,
                      checks=checks, temporary_file_bytes=sum(
                          p.lstat().st_size for p in work.rglob('*') if stat.S_ISREG(p.lstat().st_mode)))


if __name__ == '__main__':
    main()
