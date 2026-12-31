"""Offline Chrome test of the exported professor kit including 3 official-submission examples."""
from argparse import ArgumentParser
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from time import monotonic
from zipfile import ZipFile

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
try:
    from scripts import build_python_professor_demo as demo
    from check_faculty_start import verify_sample
    import python_bicycle_student as student
finally:
    del sys.path[:2]


def _handout(browser, root, archive, *, workshop=False):
    """Exercise the same public download a professor will pass to a student."""
    folder = root / 'lab'
    teacher = folder / demo.LESSON
    public = demo.notices.STUDENT
    errors = []
    with browser.new_context(offline=True, service_workers="block", accept_downloads=True) as ctx:
        ctx.on('weberror', lambda _: errors.append('page error'))
        ctx.on('request', lambda req: errors.append('network') if req.url.startswith(('http:', 'https:')) else None)
        page = ctx.new_page()
        page.goto((folder / 'START.html').as_uri())
        page.locator('#delivery > summary').click()
        with page.expect_download() as job:
            page.locator(f'a[download][href="{public}"]').click()
        data = job.value.path().read_bytes()
        assert sha256(data).hexdigest() == demo.notices.PINS[public]
        for item, ok in ((teacher, 'false'), (archive, 'false'), (job.value.path(), 'true')):
            page.locator('#check-file').set_input_files(item)
            expect(page.locator('#result')).to_have_attribute('data-ok', ok)
        expect(page.locator('#result')).to_contain_text('이 예제를 배포할 때만' if workshop else '공개 예제 3개')
        verify_sample(ctx, folder, editor=demo.notices.EDITOR)
        assert not errors, errors
    with ZipFile(teacher) as kit:
        doc = json.loads(kit.read('document.json'))
        with ZipFile(BytesIO(kit.read('starter.zip'))) as starter:
            initial = starter.read('main.py').decode()
    html = demo.notices._student(data)
    payload = json.loads(html.split(b'<script type="application/json" id="data">', 1)[1].split(b'</script>', 1)[0])
    tests = doc['tests']
    cases = [dict(name=t['title'], input=t['input'], output=t['output']) for t in tests if t['public'] and t['practice']]
    assert len(tests) == 7 and sum(t['weight'] for t in tests) == 120 and len(cases) == 3
    lesson = dict(id='assigned', topic='수업 과제', title=doc['title'], task=doc['description'], starter=initial, cases=cases)
    assert payload['lessons'] == [lesson]
    for t in tests:
        assert t['hint'].encode() not in html and t['evaluation'].encode() not in html
        if not t['public']:
            assert t['title'].encode() not in html
    for answer in (root / 'instructor-only').glob('*/main.py'):
        assert answer.read_bytes().strip() not in html
    # Open only the downloaded HTML in a clean student browser context.
    with TemporaryDirectory() as temp, browser.new_context(offline=True, service_workers='block') as ctx:
        output = Path(temp).resolve()
        path = output / student.PAGE
        path.write_bytes(html)
        ctx.on('request', lambda req: errors.append('unexpected request')
               if req.url != path.as_uri() and not req.url.startswith(('blob:', 'data:')) else None)
        ctx.on('weberror', lambda _: errors.append('student page error'))
        page = ctx.new_page()
        page.goto(path.as_uri())
        student._exercise(page, lesson, output, portal=True)
        assert (output / 'main.py').read_bytes() == (root / 'instructor-only/attempt-2/main.py').read_bytes()
        assert not errors, errors
    print('PASS · student-only ZIP, public tests 0/3 → 2/3 → 3/3, main.py and reset', flush=True)


def _practice(page, *, guided):
    with page.expect_popup() as popup:
        page.locator('.hero a').press('Enter')
    practice = popup.value
    get = practice.locator
    expect(get('#rubric')).to_contain_text('120점 만점')
    if guided:
        seed = get('#code').input_value()
        expect(get('#tip-body')).to_contain_text('코드를 고치기 전에 모의 제출')
        started = monotonic()
        get('#examples').press('Enter')
        expect(get('#passed')).to_have_text('2 / 3', timeout=45_000)
        expect(get('#count')).to_have_text('0')
        expect(get('#tip-body')).to_contain_text('이대로 모의 제출')
        expect(get('#revise')).to_be_hidden()
        expect(get('#code')).to_have_value(seed)
        print(f'Examples only · 0 submissions · {monotonic()-started:.2f}s', flush=True)
    for i, (score, previous) in enumerate([('60점', '—'), ('120점', '60점'), ('60점', '120점')], 1):
        if i == 2:
            expect(get('#revise')).to_be_visible()
            get('#revise').press('Space')
            corrected = get('#code').input_value()
        if i == 3:
            get('#samples').press('Enter')
            practice.get_by_role('button', name='처음 코드').press('Enter')
            if guided:
                expect(get('#tip-body')).to_contain_text('다시 모의 제출')
        started = monotonic()
        get('#submit').press('Enter')
        expect(get('#count')).to_have_text(str(i), timeout=45_000)
        expect(get('#current')).to_have_text(score)
        expect(get('#previous')).to_have_text(previous)
        print(f'Submission {i} · {score} · previous {previous} · {monotonic()-started:.2f}s', flush=True)
    if guided:
        expect(get('#tip-title')).to_contain_text('최신 제출과 최고점')
        get('#compare').press('Enter')
        expect(get('#graded')).to_have_text('3차 · 60점')
        get('#best').press('Enter')
        expect(get('#graded')).to_have_text('2차 · 120점')
        get('#clear').press('Enter')
        get('#accept').press('Enter')
        expect(get('#count')).to_have_text('0')
        expect(get('#code')).to_have_value(seed)
        expect(get('#revise')).to_be_hidden()
        expect(get('#tip-body')).to_contain_text('코드를 고치기 전에 모의 제출')
        # A professor may fix the code by hand before making any submission.
        # Never require submitting an incorrect solution to continue.
        get('#code').fill(corrected)
        started = monotonic()
        get('#submit').press('Enter')
        expect(get('#current')).to_have_text('120점', timeout=45_000)
        expect(get('#previous')).to_have_text('—')
        expect(get('#tip-title')).to_contain_text('첫 제출')
        expect(get('#revise')).to_be_hidden()
        get('#samples').press('Enter')
        get('#initial').press('Enter')
        get('#code').press('Control+Enter')
        expect(get('#passed')).to_have_text('2 / 3', timeout=45_000)
        expect(get('#count')).to_have_text('1')
        expect(get('#previous')).to_have_text('120점')
        expect(get('#tip-body')).to_contain_text('다시 모의 제출')
        expect(get('#revise')).to_be_hidden()
        print(f'Reset, manual first submission 120, examples only · {monotonic()-started:.2f}s', flush=True)
    practice.close()


def _exercise(browser, root, width, theme, *, guided, workshop=False):
    errors = []
    with browser.new_context(viewport=dict(width=width, height=860), locale='ko-KR', color_scheme=theme,
                             service_workers='block') as ctx:
        def local_only(route):
            if route.request.url.startswith('file:'):
                route.continue_()
            else:
                errors.append('network')
                route.abort()
        ctx.route('**/*', local_only)
        ctx.on('weberror', lambda _: errors.append('script'))
        page = ctx.new_page()
        page.on('console', lambda msg: errors.append('console') if msg.type == 'error' else None)
        # Do not replace a real user's clipboard with an example answer.
        page.add_init_script("""Object.defineProperty(navigator,'clipboard',{value:{
            writeText: async s=>{window.testCopy=s;}
        }})""")
        page.goto((root / 'START.html').as_uri())
        if guided:
            release = demo.notices.WORKSHOP_RELEASE if workshop else demo.notices.GUIDED_RELEASE
            expect(page.locator('footer')).to_contain_text(release)
            if workshop:
                expect(page.locator('#own-lesson')).to_have_attribute('href', 'lab/MAKE-LESSON.html')
            expect(page.locator('.hero')).to_contain_text('처음 코드로 모의 제출')
        assert page.evaluate('document.body.scrollWidth<=innerWidth')
        tabs = page.get_by_role('tab')
        expect(tabs).to_have_count(3)
        with page.expect_download(timeout=8000) as job:
            page.locator('#p1 a[download]').click()
        assert sha256(job.value.path().read_bytes()).hexdigest() == demo.PRIVATE
        tabs.nth(0).focus()
        page.keyboard.press('ArrowRight')
        expect(page.locator('#p2')).to_be_visible()
        for i, score in enumerate([60, 120, 60]):
            page.locator('.attempts button').nth(i).click()
            assert page.evaluate('document.body.scrollWidth<=innerWidth')
            raw = (root / f'instructor-only/attempt-{i+1}/main.py').read_bytes()
            assert page.locator('pre:visible').text_content().encode() == raw
            expect(page.locator('#predictions aside:visible strong')).to_have_text(f'{score} / 120점')
            page.locator('#copy').click()
            assert page.evaluate('window.testCopy').encode() == raw
            with page.expect_download(timeout=8000) as job:
                page.locator('#p2 a:visible').click()
            assert job.value.suggested_filename == 'main.py' and job.value.path().read_bytes() == raw
        tabs.nth(2).click()
        expect(page.locator('#p3')).to_be_visible()
        assert page.evaluate('document.body.scrollWidth<=innerWidth')
        assert page.evaluate('document.images.length===2 && [...document.images].every(i=>i.naturalWidth>0)')
        page.locator('summary').click()
        expect(page.locator('details ol')).to_be_visible()
        if width == 1040:
            _practice(page, guided=guided)
        assert not errors, errors
    print(width, theme, 'PASS', flush=True)


def verify(archive, faculty, *, guided=False, workshop=False):
    if not __debug__:
        raise ValueError('Assertions required')
    if workshop:
        sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
        try:
            from scripts import build_professor_workshop as builder
        finally:
            sys.path.pop(0)
        guided = True
        files = builder.assemble(faculty)
    else:
        files = demo.assemble(faculty, guided=guided)
    if archive.stat().st_size > 64 << 20 or archive.read_bytes() != demo.pack._archive(files):
        raise ValueError('Unexpected distribution. Rebuild the professor kit before testing.')
    with TemporaryDirectory() as work:
        root = Path(work).resolve()
        for name, data in files.items():
            dest = root / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(data)
        with sync_playwright() as pw, pw.chromium.launch(channel='chrome') as browser:
            if guided:
                _handout(browser, root, archive, workshop=workshop)
            for width, theme in [(1040, 'light'), (360, 'dark'), (320, 'light'), (740, 'dark')]:
                _exercise(browser, root, width, theme, guided=guided, workshop=workshop)


if __name__ == '__main__':
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('--archive', required=True, type=Path)
    parser.add_argument('--faculty', required=True, type=Path)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument('--workshop', action='store_true', help='Test R10.49.28.2 using the R10.49.28.1 professor ZIP as --faculty')
    modes.add_argument('--guided', action='store_true', help='Verify R10.49.28.1 guidance and manual correction')
    args = parser.parse_args()
    verify(args.archive, args.faculty, guided=args.guided, workshop=args.workshop)
