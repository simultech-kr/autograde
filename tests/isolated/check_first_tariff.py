"""Rehearse an unseeded installation with the instructor ZIP from the 25-minute bicycle lesson.

Run in a private, extracted source tree, never on a production server. See
docs/operations/python-first-tariff.md for the build and harness files.
"""
from argparse import ArgumentParser
from contextlib import contextmanager
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlsplit
from zipfile import ZipFile
import re
import secrets
import sys

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_first_course as course
from first_course_server import first_course_server
from institution_capacity import _activate_member
from demo_python_class import Browser, field

SEATS = 20
TITLE = '자전거 대여료 · 25분 무료, 15분당 700원, 최대 4,200원'
FILES = {
    '1-60.py': '173c594836d90fcf99215a97bc1a4fcf8ea016b693bcdc066a2735eb7b60cc0f',
    '2-100.py': '84dcbbb9580bb1406809d6e7a19632bbb4e8db4e3db0e59d9760f6f1fdc79005',
}
LESSON = {
    'document.json': '0b8c6ecfed7e42aec978e6bb7345020bb2984434d6508edefddd79b93286f9e5',
    'grading.zip': 'd49f6b4aa1659a5a83d0b113da26fdc088f5fc4d7646ed270fe02117acb9bd28',
    'negative.zip': 'b9499c2b191b8f5318cc01eeb8f205477f3642aa16c5e144675db1b82a3d1d43',
    'solution.zip': 'd5011a509381e9c16af0db36c2afc990c353c98aea631a681dac58f5a709ee1c',
    'starter.zip': '68627a345c5c9a2634fbb41ebb4e54bc542aacdae1b70d95039c08b4aacee6d8',
}


def check_kit(kit):
    """Pin all teaching content. A new class receives fresh IDs for the same exported lesson."""
    assert __debug__ and not kit.is_symlink()
    for name in (*FILES, 'instructor.zip'):
        path = kit / name
        assert path.is_file() and not path.is_symlink() and path.stat().st_size < 16384
    assert all(sha256((kit / name).read_bytes()).hexdigest() == digest for name, digest in FILES.items())
    with ZipFile(kit / 'instructor.zip') as archive:
        assert sorted(archive.namelist()) == sorted((*LESSON, 'download-info.json'))
        assert sum(i.file_size for i in archive.infolist()) < 16384
        assert all(sha256(archive.read(name)).hexdigest() == digest for name, digest in LESSON.items())
        assert re.fullmatch(rb'\{\s*"assignment_id": "basn_[\w-]{24}",\s*"draft_id": "draft_[\w-]{24}",'
                            rb'\s*"origin": "web",\s*"unavailable": \{\}\s*\}\s*', archive.read('download-info.json'))


def finish_enrollment(session, teacher, base, output, first_password, count):
    """Remaining students use the same isolated HTTPS service via the normal API."""
    assert urlsplit(session.origin).hostname == '127.0.0.1' and teacher.url == session.origin + base
    web = SimpleNamespace(public_base_url=session.origin, demo_tls_context=session.tls_context)
    client = Browser(web)
    client.cookie = '; '.join(c['name'] + '=' + c['value']
                              for c in teacher.context.cookies([session.origin + base + '/registrations']))
    csrf = field(client.request(base + '/registrations'), 'csrf')
    key = base.split('/')[2]
    pins = {course.NUMBER: first_password}
    for seat in range(1, count):
        number = f'{int(course.NUMBER) + seat:07d}'
        pins[number] = secrets.token_urlsafe(20)
        _activate_member({'Browser': Browser}, client, web, key, number, pins[number], csrf)
    assert teacher.reload().ok
    panel = teacher.get_by_test_id('course-connections')
    expect(panel).to_contain_text(f'현재 명단 {count}명 중 {count}명 이용 가능')
    expect(panel).not_to_contain_text(course.NUMBER)
    course.capture(teacher.get_by_test_id('course-start'), 'joined', output)
    return client, pins


def publish(teacher, kit):
    with teacher.expect_response('**/assignments/import') as loaded:
        teacher.get_by_test_id('course-start').get_by_role('link', name='이전 과제 가져오기').click()
    assert loaded.value.status == 200, f'Instructor ZIP page returned HTTP {loaded.value.status}'
    expect(teacher.locator('#assignment-archive')).to_have_count(1)
    teacher.locator('#assignment-archive').set_input_files(kit / 'instructor.zip')
    teacher.locator('[data-import-preview]').click()
    expect(teacher.locator('[data-import-summary]')).to_contain_text(TITLE)
    teacher.locator('form:has(#assignment-archive) [name=no_deadline]').check()
    teacher.get_by_role('button', name='비공개 초안으로 가져오기', exact=True).click()
    expect(teacher).to_have_url(re.compile('/drafts/[^/?#]+'))
    expect(teacher.locator('input[name=title]')).to_have_value(TITLE)
    expect(teacher.locator('form[action$="/publish"]')).to_have_count(0)
    teacher.locator('[name=trusted_code]').check()
    teacher.locator('form[action$="/checks"] button[type=submit]').click()
    expect(teacher.locator('[data-student-preview-link]')).to_be_visible(timeout=120_000)
    form = teacher.locator('form[action$="/publish"]')
    for selector in ('[name=delivery][value=browser]', '[name=confirm_practice]', '[name=confirm_web]', '[name=confirm]'):
        form.locator(selector).check()
    form.locator('button[type=submit]').click()
    expect(teacher.locator('#browser-setup')).to_contain_text('2/2')
    return urlsplit(teacher.url).path.split('/')[-1]


def _lose_answers(student):
    """Only the disposable student tab sees a broken response, after a real receipt."""
    assert urlsplit(student.url).hostname == '127.0.0.1'
    student.evaluate("""() => {
      const fetch = window.fetch.bind(window);
      const trace = window.receiptTrace = {sent:0, lookups:0, interrupted:0, matched:true, delays:[]};
      let request, failedAt;
      const overload = (status, type, text) => {
        failedAt = performance.now();
        return new Response(text, {status, headers:{'content-type':type, 'retry-after':'2'}});
      };
      window.fetch = async (path, options={}) => {
        const url = new URL(path, location.href);
        if (url.origin !== location.origin || !url.pathname.startsWith('/student/api/course/'))
          return fetch(path, options);
        if (options.method === 'POST' && url.pathname.endsWith('/submissions')) {
          const body = new URLSearchParams(options.body);
          if (body.get('action') === 'lookup') {
            trace.delays.push(performance.now()-failedAt);
            trace.matched &&= body.get('request_id') === request && !body.has('source');
            if (++trace.lookups === 1) return overload(429,'text/html','Busy');
          } else if (body.has('source')) {
            const receipt = await fetch(path, options);
            if (receipt.status === 202 && ++trace.sent === 1) {
              request = body.get('request_id');
              await receipt.text();
              return overload(503,'application/json','{"error":');
            }
            return receipt;
          }
        }
        if (options.method === 'GET' && trace.sent === 2 && trace.interrupted < 2) {
          if (++trace.interrupted === 1) return overload(503,'application/json','{"error":');
          return overload(408,'text/html','Timed out');
        }
        return fetch(path,options);
      };
    }""")


def submit(student, invite, assignment, kit, output, *, recovery=False):
    assert student.goto(invite).ok
    postpone = student.get_by_role('button', name='나중에 선택하고 닫기')
    student.add_locator_handler(postpone, lambda: postpone.click())
    card = student.locator(f'article[data-assignment="{assignment}"]')
    expect(card).to_contain_text(TITLE, timeout=20_000)
    result = student.locator(f'article[data-score-assignment="{assignment}"]')
    get = card.get_by_test_id
    if recovery:
        _lose_answers(student)
    for filename, examples, score in (('1-60.py', 2, 60), ('2-100.py', 3, 100)):
        get('practice-open').click()
        get('practice-editor-code').fill((kit / filename).read_text(encoding='utf-8'))
        get('practice-editor-run').click()
        expect(get('practice-editor-results')).to_have_text(f'{examples} / 3 통과', timeout=30_000)
        get('practice-editor-use').click()
        get('web-submission-confirm').check()
        with student.expect_response('**/assignments/*/submissions') as response:
            get('web-submission-send').click()
        assert response.value.status == 202
        if recovery:
            if score == 60:
                issue = student.get_by_test_id('web-receipt-issue')
                button = student.get_by_test_id('web-receipt-lookup')
                for _ in range(2):
                    expect(issue).to_be_visible()
                    expect(button).to_be_disabled()
                    expect(issue.get_by_role('timer')).to_be_visible()
                    expect(button).to_be_enabled()
                    button.click()
                expect(issue).to_have_count(0)
                trace = student.evaluate('window.receiptTrace')
                assert trace['sent'] == 1 and trace['lookups'] == 2 and trace['matched']
                assert len(trace['delays']) == 2 and min(trace['delays']) >= 1990
            receipt = student.get_by_test_id('web-submission-receipt')
            expect(receipt).to_have_attribute('data-submission-id', response.value.json()['result']['submission_id'])
        expect(result.locator('dd').first).to_have_text(f'{score} / 100점', timeout=60_000)
        if score == 60:
            if recovery:
                # The receipt came from lookup. Replays only fetch feedback on demand.
                expect(result.get_by_test_id('first-correction')).to_have_count(0)
                result.get_by_role('button', name='평가 항목·수정 힌트 보기').click()
                expect(result.get_by_text('1 // 15').first).to_be_visible()
            else:
                expect(result.get_by_test_id('first-correction')).to_contain_text('1 // 15')
            course.capture(result, 'correction', output)
            student.get_by_text('과제로 돌아가기', exact=True).click()
    expect(result.locator('dd').nth(1)).to_have_text('60 / 100점')
    expect(result.get_by_text('+40점', exact=True)).to_be_visible()
    course.capture(result, 'improvement', output)
    assert student.evaluate('!localStorage.length && !sessionStorage.length')
    if recovery:
        trace = student.evaluate('window.receiptTrace')
        assert trace['sent'] == trace['interrupted'] == trace['lookups'] == 2
        print('PASS lost 202, HTTP 429 lookup pause, truncated 503 and HTML 408, two writes total', flush=True)


@contextmanager
def classroom(kit, output, count):
    root = course.ROOT
    assert __debug__ and sys.flags.isolated and sys.dont_write_bytecode
    import autograde
    assert Path(autograde.__file__).resolve().is_relative_to(root / 'src')
    assert (root / 'release/Autograde-Python-Lab.zip').is_file()
    check_kit(kit)
    output.mkdir(mode=0o700)
    with first_course_server(root / 'web', course.IMAGE) as session, sync_playwright() as pw, pw.chromium.launch(
            channel='chrome', headless=True, chromium_sandbox=True,
            args=[course.certificate_flag(session.proxy), '--no-proxy-server']) as browser:
        errors = []

        def isolate():
            ctx = browser.new_context(base_url=session.origin, locale='ko-KR', service_workers='block')
            ctx.set_default_timeout(12_000)
            ctx.route('**/*', lambda r: r.continue_() if r.request.url.startswith(session.origin + '/') else r.abort())
            ctx.on('weberror', lambda _: errors.append('browser error'))
            return ctx.new_page()

        owner, teacher, student = isolate(), isolate(), isolate()
        base, codes = course.create_class(owner, session)
        course.permission_setup(owner, session, base, codes, teacher, output)
        print('PASS empty database, owner and instructor MFA, section grant', flush=True)
        invite = course.setup_roster(teacher, base, output, seats=count)
        password = course.enroll(teacher, student, base, invite, output, check_queue=True)
        print('PASS personal activation, queue transitions, concealment, print exclusion', flush=True)
        client, pins = finish_enrollment(session, teacher, base, output, password, count)
        print(f'PASS {count}/{count} enrolled, 1 browser and {count-1} HTTPS clients', flush=True)
        assignment = publish(teacher, kit)
        print('PASS instructor ZIP, private draft, validation, browser delivery', flush=True)
        yield session, teacher, student, invite, assignment, client, pins, base, owner
        assert not errors
    assert not session.paths.root.exists()


def verify(kit, output, *, recovery=False):
    with classroom(kit, output, SEATS) as (_, teacher, student, invite, assignment, *_):
        submit(student, invite, assignment, kit, output, recovery=recovery)
        print('PASS two official submissions, hint, 60 to 100, previous best 60', flush=True)
        teacher.get_by_role('link', name='이 과제의 제출·미제출 명단', exact=True).click()
        rows = teacher.locator('[data-result-key]')
        expect(rows).to_have_count(SEATS)
        submitted = rows.filter(has_text=course.NUMBER)
        expect(submitted).to_have_attribute('data-publication', 'published')
        expect(submitted.locator('.result-score-value')).to_have_text('100 / 100점')
        expect(submitted).to_contain_text('누적 제출 2건')
        expect(teacher.locator('[data-result-key][data-submitted="no"]')).to_have_count(SEATS - 1)
        submitted.get_by_role('link', name='코드·제출 이력 확인').click()
        scores = teacher.locator('.review-score strong')
        expect(scores).to_have_text(['100 / 100', '60 / 100'])
        course.capture(teacher.locator('.review-head'), 'teacher', output)
        teacher.get_by_role('link', name='직전 제출과 코드 비교').click()
        expect(teacher.locator('#compare-head')).to_contain_text(TITLE)
        expect(teacher.locator('#compare-files')).to_contain_text('main.py')
        expect(teacher.locator('.comparison-head')).to_contain_text('+40')
        delta = teacher.locator('#compare-files .source-code')
        expect(delta).to_contain_text('blocks = extra_minutes // 15')
        expect(delta).to_contain_text('blocks = (extra_minutes + 14) // 15')
        course.capture(delta, 'change', output)
    print('PASS 1 submitted and 19 not submitted, teacher agrees, temporary class removed', flush=True)


if __name__ == '__main__':
    if not __debug__:
        raise SystemExit('Assertions required')
    p = ArgumentParser()
    p.add_argument('--kit', type=Path, required=True)
    p.add_argument('--evidence', type=Path, required=True)
    p.add_argument('--test-recovery', action='store_true')
    args = p.parse_args()
    verify(args.kit, args.evidence, recovery=args.test_recovery)
