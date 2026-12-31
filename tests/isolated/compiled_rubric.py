"""Exercise the real grading worker using only the two fixed programs below."""
from datetime import timedelta
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path

from playwright.sync_api import expect

import check_nextjs_pilot as pilot
from check_student_portal_fixture import accept_assignment, STUDENT_KEY
from autograde import assignment_admin_grader
from autograde.assignment_admin import _document, _grading_configuration
from autograde.platform_bundle_worker import BundleSubmissionProcessor
from autograde.platform_grader import PILOT_LOCAL_RUNNER, PilotLocalGrader
from autograde.platform_state import utc_iso
from autograde.workspace import WorkspaceBuilder


TARGET = 'fixed_sum'
PRIVATE = 'synthetic-private-marker'


def seed_compiled(fixture, language):
    """Pilot-local runs trusted C/C++ only. No directory, file or code supplied by the caller."""
    assert language in ('c', 'cpp')
    state, course = fixture.state, pilot.COURSE
    api = fixture.services[course]
    document = _document(dict(title='두 수의 합', mode='direct', language=language, negative_score=0, tests=[
        dict(title=PRIVATE, public=False, evaluation=PRIVATE, input=give + '\n', output=want + '\n', weight=w)
        for give, want, w in [('2 5', '7', 2), ('3 0', '3', 3), ('-5 2', '-3', 5)]]))
    builder = WorkspaceBuilder(fixture.root / 'compiled')
    assessment, data = fixture.root / 'grader', fixture.root / 'data'
    assessment.mkdir()
    data.mkdir()
    (assessment / 'grade.py').write_bytes(Path(assignment_admin_grader.__file__).read_bytes())
    (data / 'tests.json').write_text(json.dumps(_grading_configuration(document)), encoding='utf-8')
    state.register_bundle_assignment_release(
        course_key=course, assignment_id=TARGET, assignment_key='sum', release_id='v1',
        title=document['title'], ready=True, due_at=fixture.now + timedelta(days=7),
        result_policy='immediate', max_score=10,
        starter_path=str(fixture.starter.path), starter_digest=fixture.starter.digest,
        starter_size_bytes=fixture.starter.compressed_bytes, runner_image=PILOT_LOCAL_RUNNER,
        rubric_version='fixed-stdio-v1', assessment_path=str(assessment), data_path=str(data),
        assessment_digest=builder.digest_instructor_tree(assessment).sha256,
        dataset_digest=builder.digest_instructor_tree(data, label='data').sha256)
    with state._write() as db:
        db.execute("""INSERT INTO instructor_assignment_drafts
                      (draft_id,course_key,revision,document_json,published_assignment_id,created_at,updated_at)
                      VALUES('sum-draft',?,1,?,?,?,?)""", (course, json.dumps(document), TARGET, utc_iso(), utc_iso()))
    credential = state.get_student_password_credential(student_key=STUDENT_KEY, course_key=course)
    token = accept_assignment(api, credential, TARGET)
    ids = []
    with PilotLocalGrader() as grader:
        worker = BundleSubmissionProcessor(state=state, course_key=course, workspace_builder=builder,
                                           grader=grader, discard_completed_workspaces=True)
        for version, expression in enumerate(('a + b', 'a < 0 ? 0 : a + b'), 1):
            source = fixture.root / f'code-{version}'
            source.mkdir()
            (source / assignment_admin_grader.SOURCE_FILES[language]).write_text(
                '#include <stdio.h>\nint main(void) {\n    int a, b;\n'
                '    if (scanf("%d%d", &a, &b) != 2) return 1;\n'
                f'    printf("%d\\n", {expression});\n    return 0;\n}}\n', encoding='ascii')
            archive = fixture.bundles.create_from_directory(source, kind='submission').path.read_bytes()
            sid = api.submit_bundle(token, 'fixed-sum-' + str(version), TARGET,
                BytesIO(archive), len(archive))['submission']['submission_id']
            outcome = worker.process(sid)
            assert outcome.state.value == 'published', (language, version, outcome.state.value)
            ids.append(sid)
    assert not grader.active_process_ids
    assert official_scores(state, ids) == [10, 5]
    return ids


def official_scores(state, ids):
    with state._connection() as db:
        return [db.execute('SELECT score FROM bundle_submission_results WHERE submission_id=?',
                           (sid,)).fetchone()[0] for sid in ids]


def exercise_compiled(page, fixture, origin, output, width, language, ids, js):
    pictures, errors = {}, []
    page.set_default_timeout(6000)
    confirmations = []

    def handle_dialog(dialog):
        if dialog.type == 'confirm' and '미평가로 남긴' in dialog.message:
            confirmations.append(dialog.message)
            dialog.dismiss()
        else:
            dialog.accept()

    page.on('dialog', handle_dialog)
    page.on('pageerror', lambda err: errors.append(type(err).__name__))
    page.on('response', lambda res: errors.append(res.status) if res.status >= 400 else None)
    main = page.locator('main')

    def verify(stage):
        assert page.url.startswith(origin + '/') and not errors, (stage, errors)
        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth + 1'), stage
        expect(main).not_to_contain_text(PRIVATE)
        if width != 320 and stage in ('select', 'review', 'assessment'):
            name = f'auto-{stage}-{width}.png'
            png = page.screenshot(full_page=True)
            with (output / name).open('xb') as stream:
                stream.write(png)
            pictures[name] = sha256(png).hexdigest()

    def button(name):
        main.get_by_role('button', name=name, exact=True).click()

    def link(name):
        main.get_by_role('link', name=name, exact=True).click()

    base = '/courses/' + pilot.COURSE + '/instructor/rubrics'
    assert page.goto(origin + base + '/new').ok
    link('평가 기준 작성 · 두 수의 합')
    for key, text in dict(name='덧셈 구현 평가', maximum='100', c0_title='양수와 음수',
                          c0_description='양수와 음수 입력에서 계산 결과가 올바르다.', c0_points='40',
                          c0_partial='두 검사 중 하나만 통과한다.').items():
        page.locator('#' + key).fill(text)
    button('여러 검사 직접 선택')
    page.locator('#c0_check_0').check()
    page.locator('#c0_check_2').check()
    verify('select')
    button('선택 적용')
    expect(page.locator('#c0_cases')).to_have_value('case_1,case_3')
    button('항목 추가')
    for key, text in dict(c1_title='입력 검증', c1_points='60',
                          c1_description='정수 두 개를 읽었는지 확인한다.').items():
        page.locator('#' + key).fill(text)
    button('배점·수준 미리보기')
    expect(main).to_contain_text('테스트 1, 테스트 3')
    verify('preview')
    page.locator('input[name=confirm]').check()
    button('이 버전 등록')
    page.locator('input[name=confirm]').check()
    button('평가 사용 승인')
    link('제출물 선택·루브릭 평가')
    link('이 제출 평가 · 20260001 · 버전 2 · 최신 제출')
    expect(main).to_contain_text('루브릭 예상 점수 20 / 40점')
    expect(main).to_contain_text('테스트 1 · 통과')
    expect(main).to_contain_text('테스트 3 · 실패')
    expect(main).not_to_contain_text('테스트 2 ·')
    page.locator('#review_1_level').select_option('met')
    expect(page.locator('#review_1_file')).to_have_value('0')
    expect(page.locator('#review_1_file option:checked')).to_contain_text(assignment_admin_grader.SOURCE_FILES[language])
    for field, value in (('start', '4'), ('end', '4'), ('reason', '입력 개수를 확인한 뒤 계산합니다.')):
        page.locator('#review_1_' + field).fill(value)
    page.locator('input[name=confirm]').check()
    if js:
        page.locator('#review_1_level').select_option('')
        button('평가 기록 저장')
        assert len(confirmations) == 1
        expect(page.locator('#review_1_reason')).to_have_value('입력 개수를 확인한 뒤 계산합니다.')
        expect(page.locator('#review_1_level')).to_be_focused()
        page.locator('#review_1_level').select_option('met')
    verify('review')
    button('평가 기록 저장')
    expect(main).to_contain_text('80.00 / 100점')
    expect(main).to_contain_text('테스트 3 · 실패')
    verify('assessment')
    link('제출 목록으로 돌아가기')
    link('이 제출 평가 · 20260001 · 버전 1 · 이전 제출')
    expect(main).to_contain_text('루브릭 예상 점수 40 / 40점')
    expect(main).to_contain_text('테스트 3 · 통과')
    verify('earlier')
    with fixture.instructor.rubrics.store._connect(read_only=True) as db:
        rows = db.execute('SELECT evidence_json,result_json FROM rubric_web_assessments WHERE submission_id=?',
                          (ids[1],)).fetchall()
        assert len(rows) == 1 and PRIVATE not in rows[0][0] + rows[0][1]
        evidence, record = map(json.loads, rows[0])
        assert evidence['tests'] == [{'case_id': 'case_1', 'status': 'passed'},
                                     {'case_id': 'case_3', 'status': 'failed'}]
        assert record['total'] == '80' and not record['gradebook_updated'] and not record['publication_allowed']
    assert official_scores(fixture.state, ids) == [10, 5]
    return dict(width=width, screenshots=pictures, language=language, compiled_submissions=2,
                checked_deferred_reason=bool(confirmations),
                official_scores_before_after=[10, 5], official_maximum=10, assessment=80, maximum=100,
                earlier_automatic_points=40, latest_automatic_points=20, manual_points=60, selected_tests=evidence['tests'])
