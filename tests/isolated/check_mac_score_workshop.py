"""Exercise one reviewed synthetic score workshop in the delivered Mac instructor app.

Run with Contents/Resources/Engine/Python/bin/python3 -IBS, followed by this
script, the generated case directory and a new evidence directory outside the
application. Uses the app's disposable class, not a running institution server.
"""
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import re
import sys
from urllib.parse import urlsplit
from zipfile import ZipFile


def starter_files(blob):
    with ZipFile(BytesIO(blob)) as package:
        assert sorted(package.namelist()) == ['README.md', 'main.py']
        return {name: package.read(name).decode('utf-8') for name in package.namelist()}


def inspect_public(text, private, document):
    for code in private.values():
        assert code.strip() and code.strip() not in text
    for test in document['tests']:
        if not test['public']:
            assert test['input'].strip() and test['input'].strip() not in text


def check_downloads(teacher, output, document, starter, private):
    """Compare the actual released student files and the embedded browser lesson."""
    def download(locator, name):
        with teacher.expect_download() as event:
            locator.click()
        path = output / name
        event.value.save_as(path)
        return path

    original = teacher.url
    practice = download(teacher.get_by_test_id('practice-download'), 'practice.zip')
    teacher.get_by_role('link', name='등록 파일·제출물 다운로드', exact=True).click()
    delivery = download(teacher.locator('a[href$="/downloads/delivery.zip"]'), 'starter.zip')
    assert starter_files(delivery.read_bytes()) == starter
    assert teacher.goto(original).ok
    with ZipFile(practice) as archive:
        assert archive.namelist() == ['Autograde-Python-Lab.html']
        page = archive.read(archive.namelist()[0])
    # Compare the whole public payload, and pin the remaining static runtime to
    # the 1.10 package so extra embedded instructor data cannot be overlooked.
    marker = b'<script type="application/json" id="data">{"lessons":'
    start = page.index(marker) + len(marker)
    end = page.index(b',"worker":', start)
    assert sha256(page[:start] + page[end:]).hexdigest() == (
        'ef796a6d58bcf6bc40a44512e74ebee8bb02bfd03b798c244560e31794295270')
    examples = [dict(name=t['title'], input=t['input'], output=t['output'])
                for t in document['tests'] if t['public'] and t.get('practice')]
    assert len(examples) == 3
    lessons = json.loads(page[start:end])
    assert lessons == [dict(id='assigned', topic='수업 과제', title=document['title'],
                            task=document['description'], starter=starter['main.py'], cases=examples)]
    for text in (lessons[0]['task'], starter['main.py'], starter['README.md']):
        inspect_public(text, private, document)


def author(trial, notify, archive, output, document, starter, private):
    from playwright.sync_api import expect
    teacher = trial.views['teacher']
    teacher.bring_to_front()
    teacher.get_by_role('link', name='새 과제 등록', exact=True).click()
    teacher.get_by_role('link', name='이전 과제 가져오기', exact=True).first.click()
    teacher.locator('#assignment-archive').set_input_files({
        'name': 'instructor.zip', 'mimeType': 'application/zip', 'buffer': archive})
    teacher.locator('[data-import-preview]').click()
    summary = teacher.locator('[data-import-summary]')
    expect(summary).to_contain_text(document['title'])
    summary.screenshot(path=output / 'import.png')
    assert not trial.admin.list_drafts(trial.course)
    teacher.locator('form:has(#assignment-archive) [name=no_deadline]').check()
    teacher.get_by_role('button', name='비공개 초안으로 가져오기', exact=True).click()
    expect(teacher).to_have_url(re.compile('/drafts/[^/?#]+'))
    expect(teacher.locator('input[name=title]')).to_have_value(document['title'])
    publish = teacher.locator('form[action$="/publish"]')
    expect(publish).to_have_count(0)
    item, = trial.admin.list_drafts(trial.course)
    draft = trial.admin.get_draft(trial.course, item['draft_id'])
    assert not draft['published_assignment_id'] and not draft['can_publish']
    assert draft['tests'] == document['tests'] and draft['result_policy'] == 'immediate'
    assert trial.admin.python_sources(trial.course, item['draft_id'], draft['revision'], 'grading') == private
    assert trial.admin.grading_runtime == 'docker'
    notify('VALIDATE')
    teacher.locator('[name=trusted_code]').check()
    teacher.locator('form[action$="/checks"] button[type=submit]').click()
    link = teacher.locator('[data-student-preview-link]')
    expect(link).to_be_visible(timeout=120_000)
    validated = trial.admin.get_draft(trial.course, item['draft_id'])
    assert validated['can_publish'] and not validated['published_assignment_id']
    assert [(case['case'], case['score'], case['passed']) for case in
            validated['latest_check']['details']['cases']] == [('solution', 100, True), ('negative', 60, True)]
    notify('PREVIEW')
    with teacher.context.expect_page() as opened:
        link.click()
    preview = opened.value
    try:
        preview.set_viewport_size(dict(width=1280, height=1050))
        expect(preview.locator('[data-browser-readiness]')).to_contain_text('3/3')
        assert preview.locator('[data-preview-source]').text_content() == starter['main.py']
        assert preview.locator('[data-preview-readme]').text_content() == starter['README.md']
        result = preview.locator('[data-preview-result]')
        expect(result.locator('.preview-score strong')).to_have_text('60 / 100점')
        inspect_public(preview.locator('body').text_content(), private, document)
        result.locator('h3').click()
        result.screenshot(path=output / 'preview.png')
    finally:
        preview.close()
    teacher.bring_to_front()
    for name in ('[name=delivery][value=browser]', '[name=confirm_practice]', '[name=confirm_web]', '[name=confirm]'):
        publish.locator(name).check()
    publish.locator('button[type=submit]').click()
    expect(teacher.locator('#browser-setup')).to_contain_text('2/2')
    assignment = urlsplit(teacher.url).path.split('/')[-1]
    notify('PUBLIC_FILES')
    check_downloads(teacher, output, document, starter, private)
    return assignment


def submit_twice(trial, notify, output, assignment, starter, private, document):
    from playwright.sync_api import expect
    from section_student_journey import _confirm_submission

    page = trial.views['a']
    page.set_viewport_size(dict(width=1280, height=1050))
    page.bring_to_front()
    postpone = page.get_by_role('button', name='나중에 선택하고 닫기')
    page.add_locator_handler(postpone, lambda: postpone.click())
    assert page.reload().ok
    expect(page.locator(f'article[data-assignment="{assignment}"]')).to_be_visible(timeout=20_000)
    article = page.locator(f'article[data-score-assignment="{assignment}"]')
    get = page.get_by_test_id
    attempts, receipts = [], set()

    def track(request):
        if request.method == 'POST' and request.url.endswith('/submissions'):
            attempts.append(request.url)

    page.on('request', track)
    for version, (role, count, score, previous) in enumerate(
            [('negative', 2, 60, '—'), ('solution', 3, 100, '60 / 100점')], 1):
        notify('FIRST' if version == 1 else 'RETRY')
        get('practice-open').click()
        editor = get('practice-editor-code')
        if version == 1:
            expect(editor).to_have_value(starter['main.py'])
        editor.fill(private[role])
        get('practice-editor-run').click()
        expect(get('practice-editor-results')).to_have_text(f'{count} / 3 통과', timeout=30_000)
        expect(get('practice-editor-case')).to_have_count(3)
        get('practice-editor').screenshot(path=output / f'practice-{count}.png')
        get('practice-editor-use').click()
        assert len(attempts) == version - 1
        sid = _confirm_submission(page, article, f'**/assignments/{assignment}/submissions',
                                  private[role], score, previous)
        receipts.add(sid)
        assert len(receipts) == len(attempts) == version
        expect(article).to_contain_text(f'버전 {version}')
        if version == 1:
            expect(article.get_by_test_id('first-correction')).to_contain_text(document['tests'][2]['hint'])
        else:
            expect(article.get_by_text('+40점', exact=True)).to_be_visible()
            expect(article.get_by_test_id('first-correction')).to_have_count(0)
        article.screenshot(path=output / f'score-{score}.png')
        if version == 1:
            article.get_by_text('과제로 돌아가기', exact=True).click()
    notify('RESULTS')
    teacher = trial.views['teacher']
    teacher.bring_to_front()
    teacher.get_by_role('link', name='이 과제의 제출·미제출 명단', exact=True).click()
    rows = teacher.get_by_test_id('result-row')
    expect(rows).to_have_count(2)
    submitted = rows.filter(has_text='990001')
    expect(submitted.get_by_test_id('current-score')).to_contain_text('100 / 100점')
    expect(submitted.get_by_test_id('previous-best')).to_contain_text('60 / 100점')
    expect(submitted).to_contain_text('누적 제출 2회')
    expect(rows.filter(has_text='990002')).to_contain_text('미제출')
    rows.first.locator('xpath=..').screenshot(path=output / 'scores.png')


def main(case, output):
    if not sys.flags.isolated or not sys.flags.no_site or not sys.dont_write_bytecode or not __debug__:
        raise RuntimeError('Use the packaged isolated Python with -IBS')
    resources = Path(sys.executable).resolve().parents[3]
    if not (resources / 'Room/lesson_check.py').is_file() or output.resolve().is_relative_to(resources.parents[1]):
        raise ValueError('Use the Mac interpreter and a new evidence folder outside the application')
    os.umask(0o077)
    output.mkdir(mode=0o700, parents=True)
    # Use exactly the same bytes for inspection, the real file input and the
    # evidence digest, even if the workshop is regenerated during grading.
    archive = (case / 'instructor.zip').read_bytes()
    with ZipFile(BytesIO(archive)) as contents:
        document = json.loads(contents.read('document.json'))
        assert document['language'] == 'python' and document['negative_score'] == 60
        assert contents.read('starter.zip') == (case / 'starter.zip').read_bytes()
        starter = starter_files(contents.read('starter.zip'))
    private = {role: (case / f'{role}.py').read_text(encoding='utf-8') for role in ('negative', 'solution')}
    sys.path[:0] = [str(resources), str(resources / 'Room')]
    import entry
    import lesson_check

    stages = []

    def on_stage(name):
        print(name, flush=True)
        stages.append(name)

    def exercise(trial, notify):
        assert trial.check and urlsplit(trial.origin).hostname == '127.0.0.1'
        assert not trial.admin.list_drafts(trial.course)
        trial.smoke()
        notify('IMPORT')
        assignment = author(trial, notify, archive, output, document, starter, private)
        submit_twice(trial, notify, output, assignment, starter, private, document)
        assert trial.active() and not trial.errors

    # Replace only this interpreter's test exercise. Use the shipped server,
    # local Docker preflight, synthetic identities, TLS and profile cleanup.
    lesson_check.run = exercise
    assert entry.session('--check', on_stage) == 'PASSED'
    assert stages == ['ENGINE', 'FILES', 'PORTAL', 'BROWSER', 'IMPORT', 'VALIDATE', 'PREVIEW',
                      'PUBLIC_FILES', 'FIRST', 'RETRY', 'RESULTS', 'CLEAN']
    report = dict(check='PASSED', title=document['title'], stages=stages, synthetic=True, loopback=True,
                  grading_runtime='docker', practice_passed=[2, 3], submissions=[60, 100], previous_best=60,
                  second_student='not submitted', public_files_verified=True,
                  instructor_sha256=sha256(archive).hexdigest())
    (output / 'check.json').write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print('PASSED')


if __name__ == '__main__':
    if len(sys.argv) != 3:
        raise SystemExit('Expected <case-dir> <new-evidence-dir>')
    main(Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve())
