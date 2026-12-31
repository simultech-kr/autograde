"""Mac course ZIP -> real instructor HTTP -> Python grading in a disposable local classroom."""
import argparse
from base64 import b64encode
from datetime import datetime, timezone
from hashlib import sha256
from importlib.resources import files as package_files
import io
import json
from pathlib import Path
import re
import runpy
import time
import traceback
from urllib.parse import urlsplit
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[2]
CAFE = '67ff1bb568a2c21c6a184be09d2138adbdcf4e9d1542cdfafd1602b95ef8fe10'
# R10.44 and R10.45 share a server but only the latter has the new score view.
# The guide targets an explicit portal version. Never guess it from the ZIP name.
TEMPLATE_RELEASE = 'R10.48'
TRIAL = 'trial'
CURRENT = TRIAL
WEEKLY_RELEASES = ('R10.44', 'R10.45', 'R10.46', 'R10.47', TEMPLATE_RELEASE, TRIAL)
FEEDBACK_1044 = '8acd32878136de17a10a2cd11374e7b7958f6a16abc4d3f493bf577ed603d9e3'
FEEDBACK_1046 = '87af8461b9256f90e74e6242ba36a05e993c353c4d28b46045befbb62c34bf26'
BUDGET_1048 = '0ccb35e7dad439b1146e1886383dad9af61b2a694a4db120d98f88cf485e79be'
# Trial only. Checked against the server wheels of both .28 editions and
# the current trial. Keep the historical handout selections above intact.
FEEDBACK_TRIAL = '450d464ae9d9a4344b2e2c39ee3211172762ba27db7ae1711cd5d432f12796c7'
BUDGET_TRIAL = 'ddb741f3dce51d0a5023f6d5e8e1a9c32ef28b3fa468cb7af0735ddc36be20c0'
TERM_TRIAL = '65b5e4b9d17436ae250b675eaecbe490018d85fba8fa1e6662727e105781b82c'
RUNNER_TRIAL = 'ad088c651dcc29566a1faf6b7ef62455a14e51deda10eaebebbc4b62c1421064'


class GuideVersionError(ValueError):
    pass


def guide_html(release):
    target = WEEKLY_RELEASES.index(release)
    source = (ROOT / 'scripts/python_term_guide.html').read_text(encoding='utf-8')

    def section(match):
        return match[2] if WEEKLY_RELEASES.index(match[1]) <= target else ''

    page = re.sub(r'<!-- since (R10\.\d+|trial) -->\n(.*?)<!-- end -->\n', section, source, flags=re.S)
    if '<!-- since' in page or '<!-- end' in page or re.findall(r'R10\.\d+', page) != [TEMPLATE_RELEASE] * 3:
        raise GuideVersionError('Check the instructor guide version markers')
    return page.replace(TEMPLATE_RELEASE, 'Python 수업 시험판' if release == TRIAL else release).encode('utf-8')


def check_guide_version(target, release):
    labels = re.findall(r'R\d+\.\d+|(?<![a-z])trial(?![a-z])', target.name, re.I)
    if release not in WEEKLY_RELEASES or any(label.lower() != release.lower() for label in labels):
        raise GuideVersionError('Instructor ZIP name and --handout-release do not match')
    pin = FEEDBACK_1046 if release in ('R10.46', 'R10.47', 'R10.48') else FEEDBACK_1044
    if release == TRIAL:
        pin = FEEDBACK_TRIAL
    # Read from the same package used by the test, including when it is a zipped wheel.
    source = package_files('autograde')
    checks = [(pin, ('instructor_browser.py', 'instructor_check_feedback.py'))]
    if release in ('R10.48', TRIAL):
        # The feedback UI alone is also present in R10.47, without budget recovery.
        budget = BUDGET_TRIAL if release == TRIAL else BUDGET_1048
        checks.append((budget, ('assignment_admin_grader.py', 'fixed_stdio_grader.py',
                                'platform_bundle_worker.py', 'instructor_grading_recovery.py',
                                'grading_recovery.py', 'instructor_web.py')))
    if release == TRIAL:
        checks.append((RUNNER_TRIAL, ('workshops/faculty/case_runner.js',)))
        # The template and controls implement how pasted test cases retain
        # line endings. Check their bytes alongside the Python importer.
        checks.append((TERM_TRIAL, ('python_lab_browser.py', 'python_faculty_studio.py',
                                    'python_term_import.py', 'instructor_term_import.py',
                                    'instructor_term_import_browser.py', 'workshops/faculty/editor.html',
                                    'workshops/faculty/faculty_studio.js')))
    for expected, files in checks:
        if sha256(b''.join((source / name).read_bytes() for name in files)).hexdigest() != expected:
            raise GuideVersionError('Load the server wheel matching --handout-release via PYTHONPATH')


def capture(page, folder, step):
    for width, height, theme in ((1320, 1024, 'light'), (375, 860, 'dark'), (320, 760, 'light')):
        page.set_viewport_size(dict(width=width, height=height))
        page.emulate_media(color_scheme=theme, reduced_motion='reduce')
        page.evaluate('document.fonts.ready')
        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth'), (step, width)
        panel = page.locator('.term-transfer')
        assert panel.evaluate("""n => [n, ...n.querySelectorAll(
          'fieldset, button, label, [data-term-entry], [data-term-count]'
        )].every(el => el.scrollWidth <= el.clientWidth + 1)"""), (step, width)
        panel.screenshot(path=folder / f'{step}-{width}.png', animations='disabled')
    page.set_viewport_size(dict(width=1320, height=1024))


def open_import(browser, session):
    """Sign in to the disposable instructor page. Authorize only its loopback origin."""
    web, _, key, teacher, *_ = session
    origin = web.public_base_url
    assert re.fullmatch('http://127[.]0[.]0[.]1:[0-9]+', origin)
    base = origin + f'/courses/{key}/instructor'
    auth = 'Basic ' + b64encode(('instructor:' + teacher).encode()).decode()
    errors = []

    def local(route):
        if not route.request.url.startswith(origin + '/'):
            errors.append('external')
            return route.abort()
        return route.continue_(headers={**route.request.headers, 'Authorization': auth})

    context = browser.new_context(locale='ko-KR', service_workers='block')
    context.route('**/*', local)
    page = context.new_page()
    page.set_default_timeout(9000)
    page.on('pageerror', lambda error: errors.append(type(error).__name__))
    assert page.goto(base + '/assignments').ok
    page.get_by_role('link', name='Python 학기 ZIP 가져오기', exact=True).click()
    assert urlsplit(page.url).path.endswith('/assignments/import-term')
    return page, base, errors


def exercise(browser, session, demo, archive, folder, weekly):
    from playwright.sync_api import expect

    web, api, key, _, pins, admin, bundles = session
    page, base, errors = open_import(browser, session)
    form = page.locator('form[data-term-import]')

    def preview():
        form.locator('[name=file]').set_input_files(dict(name='Cafe-3-Instructor-Only.zip',
                                                         mimeType='application/zip', buffer=archive))
        form.locator('[data-term-preview]').click()
        expect(form.locator('[data-term-entry]')).to_have_count(3)

    preview()
    assert not admin.list_drafts(key)
    expect(form.locator('[name=selection]')).to_have_value('0,1,2')
    form.locator('[data-term-item="0"]').uncheck()
    expect(form.locator('[name=selection]')).to_have_value('1,2')
    form.locator('[data-term-all]').click()
    if weekly:
        year = datetime.now(timezone.utc).year + 1
        form.locator('[data-week-toggle]').check()
        form.locator('#week-open').fill(f'{year}-03-04T09:00')
        form.locator('#week-due').fill(f'{year}-03-04T11:50')
        form.locator('[data-week-build]').click()
        form.locator('[data-week-row="1"]').get_by_role('button', name='여기부터 1주 미루기').click()
        form.locator('#term-close-1').fill(f'{year}-03-18T12:20')
        expect(form.locator('#term-open-2')).to_have_value(f'{year}-03-25T09:00')
    form.locator('[name=confirmed]').check()
    capture(page, folder, 'choose')
    form.locator('[type=submit]').click()
    result = page.locator('[data-transfer-receipt]')
    expect(result).to_be_visible()
    assert page.reload().ok
    links = result.locator('a[href*="/drafts/"]')
    expect(links).to_have_count(3)
    if weekly:
        expect(result.locator('[data-term-saved-dates]')).to_have_text([
            f'수령 시작 {year}-03-{day} 09:00 · 제출 마감 {year}-03-{day} {due}'
            for day, due in [('04', '11:50'), ('18', '12:20'), ('25', '11:50')]])
    capture(page, folder, 'saved')
    drafts = admin.list_drafts(key)
    assert len(drafts) == 3 and all(not d['published_assignment_id'] and not d['latest_check'] for d in drafts)
    print('Three private drafts, zero validation jobs and releases', flush=True)
    receipt = page.url
    assert page.goto(base + '/assignments/import-term').ok
    preview()
    expect(form.locator('[data-term-item]:disabled')).to_have_count(3)
    expect(form.locator('[type=submit]')).to_be_disabled()
    assert page.goto(receipt).ok
    links.nth(1).click()
    draft = urlsplit(page.url)._replace(query='', fragment='').geturl()
    draft_id = draft.split('/')[-1]
    assert '주문 수량 검증' in admin.get_draft(key, draft_id)['title']
    if weekly:
        # Open just this exercise now for the live grading demonstration.
        opening = page.locator('[data-draft-schedule] [name=opens_at]')
        expect(opening).to_have_value(f'{year}-03-18T09:00')
        opening.fill('')
        with page.expect_response(lambda r: r.url == draft and r.request.method == 'POST') as response:
            opening.locator('xpath=ancestor::form').locator('button[type=submit]').first.click()
        assert response.value.ok
        assert not admin.get_draft(key, draft_id)['opens_at']
        assert page.goto(draft).ok
    page.locator('[name=trusted_code]').check()
    page.locator('form[action$="/checks"] button[type=submit]').click()
    start = time.monotonic()
    while not page.locator('#draft-publish [data-student-preview-link]').is_visible():
        assert time.monotonic() - start < 110
        page.wait_for_timeout(900)
        assert page.goto(draft).ok
    item = admin.get_draft(key, draft_id)
    assert [case['score'] for case in item['latest_check']['details']['cases']] == [100, 60]
    publish = page.locator('form[action$="/publish"]')
    publish.locator('[name=confirm]').check()
    publish.locator('[type=submit]').click()
    expect(page.locator('#draft-publish')).to_contain_text('공개 완료')
    assert sum(bool(d['published_assignment_id']) for d in admin.list_drafts(key)) == 1
    assignment = admin.get_draft(key, draft_id)['published_assignment_id']
    print('Only lesson 02 validated and published after instructor confirmation', flush=True)
    lesson = ROOT / 'examples/python-first-class/02-validation'

    def resubmit(student, before, after):
        client = demo['connect'](web, api, key, student, pins[student], assignment,
                                 starter_source=(lesson / 'starter.py').read_bytes())
        first, old = demo['submit'](client, assignment, bundles, (lesson / before).read_bytes())
        latest, new = demo['submit'](client, assignment, bundles, (lesson / after).read_bytes())
        assert first != latest and new['previous_best']['score'] == old['score']
        return dict(grades=[old['score'], new['score']], previous_best=new['previous_best']['score'])

    improvement = resubmit('990002', 'negative.py', 'solution.py')
    assert improvement['grades'] == [60, 100]
    decline = resubmit('990001', 'solution.py', 'negative.py')
    assert decline['grades'] == [100, 60]
    assert page.goto(receipt).ok
    if weekly:
        expect(result.locator('[data-term-saved-dates]').nth(1)).to_have_text(
            f'수령 시작 미지정 · 제출 마감 {year}-03-18 12:20')
    assert urlsplit(result.get_by_role('link', name='등록 과제 열기').get_attribute('href')).path.endswith(
        '/assignments/' + assignment)
    expect(links).to_have_count(2)
    assert not errors
    page.context.close()
    return dict(synthetic=True, production_approved=False, input_sha256=CAFE, chrome=browser.version,
                drafts=3, duplicate_import_prevented=True, published=1, weekly=weekly,
                student_starter_matches=True, **improvement, lower_resubmission=decline)


def instructor_guide(target, archive, evidence, release=CURRENT):
    """Use only this run's synthetic screenshots and the checked course ZIP."""
    assert target.suffix == '.zip' and sha256(archive).hexdigest() == CAFE
    check_guide_version(target, release)
    files = {'START.html': guide_html(release),
             'Cafe-3-Instructor-Only.zip': archive}
    for state in ('choose', 'saved'):
        for width in (375, 1320):
            name = f'{state}-{width}.png'
            picture = evidence / name
            assert not picture.is_symlink() and picture.is_file() and picture.stat().st_size < 2 << 20
            files[name] = picture.read_bytes()
            assert files[name].startswith(b'\x89PNG\r\n\x1a\n')
    output = io.BytesIO()
    with ZipFile(output, 'w') as packed:
        for name, body in sorted(files.items()):
            info = ZipInfo('Autograde-Cafe-Instructor/' + name)
            info.create_system = 3
            info.external_attr = 0o100600 << 16
            packed.writestr(info, body, compress_type=ZIP_DEFLATED)
    with target.open('xb') as stream:
        stream.write(output.getvalue())


def check(image, evidence, weekly=False, handout=None, handout_release=CURRENT):
    from playwright.sync_api import sync_playwright

    if handout is not None:
        check_guide_version(handout, handout_release)
    demo = runpy.run_path(str(ROOT / 'scripts/demo_python_class.py'))
    cafe = runpy.run_path(str(ROOT / 'scripts/build_python_first_class.py'))
    archive = cafe['collection']([cafe['material'](k)[:2] for k in cafe['TOPICS']])
    assert sha256(archive).hexdigest() == CAFE
    evidence.mkdir(parents=True, mode=0o700, exist_ok=False)
    with demo['classroom'](image) as session, sync_playwright() as pw:
        browser = pw.chromium.launch(channel='chrome', headless=True)
        try:
            record = exercise(browser, session, demo, archive, evidence, weekly)
        finally:
            browser.close()
    if handout is not None:
        assert weekly and record['weekly'] and record['grades'] == [60, 100]
        instructor_guide(handout, archive, evidence, handout_release)
        record.update(handout_release=handout_release, handout_sha256=sha256(handout.read_bytes()).hexdigest())
    (evidence / 'result.json').write_text(json.dumps(record, indent=2) + '\n')
    print('Verified transferred starter, scores 60 to 100 and 100 to 60, previous bests and isolated cleanup')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(allow_abbrev=False)
    parser.add_argument('--image', required=True)
    parser.add_argument('--evidence', type=Path, required=True)
    parser.add_argument('--weekly', action='store_true')
    parser.add_argument('--handout', type=Path, help='New instructor-only ZIP, including answers and hidden tests')
    parser.add_argument('--handout-release', choices=WEEKLY_RELEASES,
                        help=f'Target portal for the instructor guide (default {CURRENT})')
    args = parser.parse_args()
    if args.handout and (not args.weekly or args.handout.suffix != '.zip' or args.handout.exists()):
        parser.error('Use --weekly and a new .zip path outside the evidence folder')
    if args.handout_release and not args.handout:
        parser.error('--handout-release requires --handout')
    if not __debug__:
        parser.error('Assertions required')
    try:
        check(args.image, args.evidence, args.weekly, args.handout, args.handout_release or CURRENT)
    except GuideVersionError as error:
        raise SystemExit(str(error)) from None
    except Exception as error:
        lines = [x.lineno for x in traceback.extract_tb(error.__traceback__) if x.filename == __file__]
        raise SystemExit(f'Transfer check failed: {type(error).__name__}, lines {lines}') from None
