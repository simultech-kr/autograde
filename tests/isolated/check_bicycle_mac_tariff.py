"""Exercise the moved Mac evaluation package using its bundled interpreter and real local grader.

Run with the application's Contents/Resources/Engine/Python/bin/python3 -IBS, and
pass a new empty directory for screenshots. Only disposable synthetic identities.
"""
from hashlib import sha256
from html import escape
import json
from pathlib import Path
import re
from shutil import copyfile
import sys
from urllib.parse import urlsplit
from zipfile import ZipFile


TITLE = '자전거 대여료 · 25분 무료, 15분당 700원, 최대 4,200원'
LAB = 'Autograde-Python-Lab.html'
SHELL = 'ef796a6d58bcf6bc40a44512e74ebee8bb02bfd03b798c244560e31794295270'


def export(trial, output):
    """Collect all three portal products before either learner submits."""
    from playwright.sync_api import expect
    teacher = trial.views['teacher']
    original = teacher.url
    draft, = trial.admin.list_drafts(trial.course)
    challenge = trial.admin.get_draft(trial.course, draft['draft_id'])
    assert [c['score'] for c in challenge['latest_check']['details']['cases']] == [100, 60]

    def download(locator, name):
        with teacher.expect_download() as result:
            locator.click()
        result.value.save_as(output / name)

    download(teacher.get_by_test_id('practice-download'), 'practice.zip')
    teacher.get_by_role('link', name='등록 파일·제출물 다운로드', exact=True).click()
    download(teacher.locator('a[href$="/downloads/delivery.zip"]'), 'starter.zip')
    download(teacher.locator('a[href$="/downloads/all.zip"]'), 'instructor.zip')
    assert teacher.goto(original).ok
    with ZipFile(output / 'starter.zip') as package:
        assert sorted(package.namelist()) == ['README.md', 'main.py']
        starter = package.read('main.py').decode()
        assert 'return -1' in starter and 'extra_minutes' not in starter
        readme = package.read('README.md').decode()
        assert TITLE in readme and '여러 단위 뒤의 나머지' not in readme
    with ZipFile(output / 'practice.zip') as package:
        assert package.namelist() == [LAB]
        html = package.read(LAB)
        marker = b'<script type="application/json" id="data">{"lessons":'
        start = html.index(marker) + len(marker)
        end = html.index(b',"worker":', start)
        assert sha256(html[:start] + html[end:]).hexdigest() == SHELL
        public = [dict(name=t['title'], input=t['input'], output=t['output'])
                  for t in challenge['tests'] if t['public'] and t.get('practice')]
        assert len(public) == 3
        assert json.loads(html[start:end]) == [dict(id='assigned', topic='수업 과제', title=TITLE,
            task=challenge['description'], starter=starter, cases=public)]
    with trial.browser.new_context(offline=True, service_workers='block') as offline:
        page = offline.new_page()
        requests = []
        page.on('request', lambda req: requests.append(req.url) if req.url.startswith(('http:', 'https:')) else None)
        (trial.materials / LAB).write_bytes(html)
        # Only the markup has arrived. A visible editor must not accept a
        # paste before the large embedded runtime has initialized the lesson.
        page.set_content(html[:html.index(marker)].decode('utf-8'))
        expect(page.locator('#source')).to_be_disabled()
        expect(page.locator('#run')).to_be_disabled()
        page.locator('#source').focus()
        page.keyboard.insert_text('early edit')
        expect(page.locator('#source')).to_have_value('')
        page.goto((trial.materials / LAB).as_uri(), wait_until='commit')
        for name, count, actual in [('negative', 2, '0'), ('solution', 3, '700')]:
            page.locator('#source').fill((output / (name + '.py')).read_text(encoding='utf-8'))
            page.locator('#run').click()
            expect(page.locator('#count')).to_have_text(f'{count} / 3 통과', timeout=45_000)
            page.locator('#cases button').nth(2).click()
            expect(page.locator('#given')).to_have_text('26')
            expect(page.locator('#actual')).to_have_text(actual)
        assert not requests


def build_kit(output):
    """Keep the tested public and instructor-only files separate, with an offline guide."""
    folder = output / 'presentation'
    folder.mkdir(mode=0o700)
    student, staff = folder / 'student', folder / 'instructor-only'
    student.mkdir(mode=0o700)
    staff.mkdir(mode=0o700)
    for name in ('starter.zip', 'practice.zip'):
        copyfile(output / name, student / name)
    with ZipFile(student / 'practice.zip') as bundle:
        (student / 'practice.html').write_bytes(bundle.read(LAB))
    for source, name in (('negative.py', '1-60.py'), ('solution.py', '2-100.py'), ('instructor.zip', 'instructor.zip'),
                         ('tariff-1280.png', 'controls.png'), ('scores.png', 'scores.png')):
        copyfile(output / source, staff / name)
    template = Path(__file__).resolve().parents[2] / 'scripts/faculty_tryout/tariff-guide.html.in'
    guide = template.read_text(encoding='utf-8')
    assert guide.count('{{FIRST_SOLUTION}}') == 1
    code = (staff / '1-60.py').read_text(encoding='utf-8').rstrip()
    (folder / 'index.html').write_text(guide.replace('{{FIRST_SOLUTION}}', escape(code)), encoding='utf-8')
    for where in (student, staff, folder):
        manifest = ''.join(f'{sha256(item.read_bytes()).hexdigest()}  {item.relative_to(where)}\n'
                           for item in sorted(where.rglob('*')) if item.is_file())
        (where / 'SHA256SUMS').write_text(manifest, encoding='utf-8')


def main(output):
    if not sys.flags.isolated or not sys.flags.no_site or not sys.dont_write_bytecode or not __debug__:
        raise RuntimeError("Use the isolated packaged Python with -IBS")
    resources = Path(sys.executable).resolve().parents[3]
    if not (resources / 'Room/lesson_check.py').is_file():
        raise RuntimeError("Use the Mac application interpreter")
    if output.resolve().is_relative_to(resources.parents[1]):
        raise ValueError("Save evidence outside the app")
    output.mkdir(mode=0o700, parents=True)
    sys.path[:0] = [str(resources), str(resources / 'Room')]
    import entry
    import lesson_check

    real_check = lesson_check.run
    stages = []

    def on_stage(name):
        print(name, flush=True)
        stages.append(name)

    def personalize(teacher):
        from playwright.sync_api import expect

        origin = urlsplit(teacher.url)
        assert origin.hostname == '127.0.0.1' and origin.scheme == 'https'
        teacher.set_viewport_size(dict(width=1280, height=900))
        area = teacher.locator('details.tariff-workshop')
        area.locator('summary').click()
        form = area.locator('form')
        preview = form.locator('#tariff-preview')
        expect(preview).to_contain_text('21분 → 600원')
        for name, value in (('free_minutes', '25'), ('block_minutes', '15'), ('block_fee', '700'), ('fee_limit', '600')):
            form.locator(f'input[name={name}]').fill(value)
        expect(preview).to_contain_text('2,800~8,400원')
        assert not form.evaluate('form => form.checkValidity()')
        form.locator('input[name=fee_limit]').fill('4200')
        assert form.evaluate('form => form.checkValidity()')
        for pair in ('25분 → 0원', '55분 → 1,400원', '26분 → 700원'):
            expect(preview).to_contain_text(pair)
        for width in (1280, 375):
            teacher.set_viewport_size(dict(width=width, height=900))
            assert area.evaluate('e => e.scrollWidth <= e.clientWidth + 1 && e.getBoundingClientRect().right <= innerWidth')
            area.screenshot(path=output / f'tariff-{width}.png')
        teacher.set_viewport_size(dict(width=1280, height=900))

        # Discard only the first successful create receipt after the real server has committed.
        teacher.evaluate("""() => {
          const original = window.fetch.bind(window);
          window.receiptTest = {creates: 0, reads: 0, lost: false};
          window.fetch = async (input, options) => {
            const result = await original(input, options);
            const path = new URL(result.url).pathname;
            if (path.endsWith('/instructor/drafts/creation-status')) window.receiptTest.reads++;
            if (path.endsWith('/instructor/drafts') && options?.method === 'POST') {
              window.receiptTest.creates++;
              if (result.ok && !window.receiptTest.lost) {
                window.receiptTest.lost = true;
                throw new TypeError('test: receipt lost');
              }
            }
            return result;
          };
        }""")
        form.get_by_role('button', name='이 조건으로 초안 만들기').click()
        recover = form.locator('[data-creation-recover]')
        expect(recover).to_be_visible()
        expect(form.locator('input[name=fee_limit]')).to_have_value('4200')
        recover.click()
        opened = form.locator('[data-created-draft]')
        expect(opened).to_be_visible()
        assert teacher.evaluate('window.receiptTest') == dict(creates=1, reads=1, lost=True)
        on_stage('RECOVERED_ONCE')
        href = opened.get_attribute('href')
        assert urlsplit(href).netloc == origin.netloc and '/instructor/drafts/draft_' in href
        with teacher.expect_popup() as popup:
            opened.click()
        restored = popup.value
        expect(restored.locator('input[name=title]')).to_have_value(TITLE)
        restored.close()
        teacher.goto(href)
        return read_codes(teacher)

    def read_codes(teacher):
        from playwright.sync_api import expect
        grading = teacher.locator('[data-python-editor=grading]')
        grading.locator('[data-open-code]').click()
        partial = grading.locator('#code-negative')
        solution = grading.locator('#code-solution')
        expect(partial).to_have_value(re.compile(r'blocks = extra_minutes // 15'))
        first = partial.input_value()
        second = solution.input_value()
        assert first.replace('extra_minutes // 15', '(extra_minutes + 14) // 15') == second
        for name, text in (('negative', first), ('solution', second)):
            path = output / (name + '.py')
            if path.exists():
                assert path.read_text(encoding='utf-8') == text
            else:
                path.write_text(text, encoding='utf-8')
        grading.locator('[data-open-code]').click()
        return first, second, 15

    def reimport(teacher):
        from playwright.sync_api import expect
        assert urlsplit(teacher.url).hostname == '127.0.0.1'
        teacher.get_by_role('link', name='이전 과제 가져오기', exact=True).first.click()
        teacher.locator('#assignment-archive').set_input_files(output / 'instructor.zip')
        teacher.locator('[data-import-preview]').click()
        expect(teacher.locator('[data-import-summary]')).to_contain_text(TITLE)
        teacher.locator('form:has(#assignment-archive) [name=no_deadline]').check()
        teacher.get_by_role('button', name='비공개 초안으로 가져오기', exact=True).click()
        expect(teacher).to_have_url(re.compile('/drafts/[^/?#]+'))
        expect(teacher.locator('input[name=title]')).to_have_value(TITLE)
        expect(teacher.locator('form[action$="/publish"]')).to_have_count(0)
        return read_codes(teacher)

    def exercise(trial, notify):
        def after_publish(name):
            if name == 'SAVE':
                export(trial, output)
            notify(name)

        real_check(trial, after_publish, customize=personalize)
        assert len(trial.admin.list_drafts(trial.course)) == 1
        trial.views['teacher'].get_by_test_id('result-row').first.locator(
            'xpath=..').screenshot(path=output / 'scores.png')
        on_stage('ONE_ASSIGNMENT')

    # Route only this process's exercise through the alternate authoring path.
    # Keep the packaged preflight, credentials, TLS proxy, Docker and cleanup unchanged.
    lesson_check.run = exercise
    result = entry.session('--check', on_stage)
    assert result == 'PASSED' and stages == [
        'ENGINE', 'FILES', 'PORTAL', 'BROWSER', 'AUTHOR', 'RECOVERED_ONCE',
        'SAVE', 'FIRST', 'RETRY', 'ONE_ASSIGNMENT', 'CLEAN']
    original_stages = stages.copy()
    stages.clear()
    lesson_check.run = lambda trial, notify: real_check(trial, notify, customize=reimport)
    assert entry.session('--check', on_stage) == 'PASSED'
    assert stages == ['ENGINE', 'FILES', 'PORTAL', 'BROWSER', 'AUTHOR', 'SAVE', 'FIRST', 'RETRY', 'CLEAN']
    report = dict(check=result, stages=original_stages, parameters=[25, 15, 700, 4200],
                  archive_reimport_stages=stages, offline_practice=[2, 3], offline_external_requests=0,
                  editing_disabled_during_loading=True,
                  exports={p.name: sha256(p.read_bytes()).hexdigest() for p in sorted(output.glob('*.zip'))},
                  public=[[25, 0], [55, 1400], [26, 700]], submissions=[60, 100], previous_best=60,
                  second_student="not submitted", count=1, synthetic=True, loopback=True)
    build_kit(output)
    (output / 'check.json').write_text(json.dumps(report, indent=2) + '\n', encoding='utf-8')
    print(result)


if __name__ == '__main__':
    main(Path(sys.argv[1]))
