"""Exercise account management through the production proxy routes on disposable local HTTPS."""
from argparse import ArgumentParser
import json
from pathlib import Path
import sys

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / d) for d in ('src', 'scripts/deploy', 'scripts', 'tests/isolated')]

from autograde.instructor_account_web import LOGIN_COOKIE, LOGIN_PATH
from autograde.instructor_sessions import COOKIE
from check_first_course import create_class, permission_setup
from deploy import readiness
from faculty_live import IMAGE, certificate_flag
from first_course_server import first_course_server


def session_only(context, origin):
    cookies = [c for c in context.cookies(origin + LOGIN_PATH) if c['name'] in {COOKIE, LOGIN_COOKIE}]
    session, = cookies
    assert session['name'] == COOKIE and session['path'] == '/'
    assert session['httpOnly'] and session['secure'] and session['sameSite'] == 'Strict'


def run(out, server, browser):
    origin = server.origin
    checks = readiness({'web_url':origin, 'api_url':server.api_origin}, external=True, tls_context=server.tls_context)
    assert len(checks) == 8 and all(checks.values()), checks
    logs = []
    def context():
        ctx = browser.new_context(service_workers='block', locale='ko-KR', viewport={'width':1366,'height':768})
        ctx.route('**/*', lambda r: r.continue_() if r.request.url.startswith(origin + '/') else r.abort())
        ctx.on('page', lambda p: p.on('pageerror', lambda e: logs.append(type(e).__name__)))
        ctx.set_default_timeout(10000)
        return ctx

    with context() as admin, context() as staff:
        owner, teacher = admin.new_page(), staff.new_page()
        base, codes = create_class(owner, server)
        session_only(admin, origin)
        permission_setup(owner, server, base, codes, teacher, out)
        session_only(staff, origin)
        accounts = origin + '/instructor/accounts'
        history = accounts + '?view=history'
        assert teacher.goto(history).status == 403
        assert owner.goto(accounts).ok
        # Incomplete reauthentication must neither commit nor destroy the section choices.
        grant = owner.locator('#grant-course form')
        grant.locator('[name=username]').select_option('python_teacher')
        grant.locator('[name=course_key]').select_option(base.split('/')[2])
        grant.locator('[name=current_password]').fill(server.admin_password)
        grant.locator('[name=factor]').fill('invalid')
        with owner.expect_response(lambda res: res.url == accounts and res.request.method == 'POST') as reply:
            grant.locator('button').click()
        assert reply.value.status == 401
        expect(owner.locator('main [role=alert]')).to_contain_text('비밀번호')
        expect(grant.locator('[name=username]')).to_have_value('python_teacher')
        expect(grant.locator('[name=current_password]')).to_have_value('')
        expect(grant.locator('[name=factor]')).to_have_value('')
        owner.get_by_role('link', name='담당 분반 관리 다시 시도').click()
        expect(grant).to_be_in_viewport()
        # Returning to login from another tab must preserve this authenticated administrator.
        extra = admin.new_page()
        extra.goto(origin + LOGIN_PATH)
        expect(extra).to_have_url(origin + '/instructor')
        extra.close()
        revoke = owner.locator('#revoke-course form')
        revoke.locator('[name=grant]').select_option(index=1)
        revoke.locator('[name=current_password]').fill(server.admin_password)
        revoke.locator('[name=factor]').fill(next(codes))
        revoke.locator('button').click()
        expect(owner.locator('#revoke-course')).to_contain_text('회수할 담당 분반이 없습니다')
        teacher.goto(origin + base)
        expect(teacher).to_have_url(origin + LOGIN_PATH)
        owner.locator('.account-tabs a').nth(2).click()
        owner.get_by_role('link', name='python_teacher 계정 이력 보기').click()
        form = owner.locator('#account-history form')
        form.locator('[name=group]').select_option('grants')
        form.locator('button').click()
        rows = owner.locator('#account-history tbody tr')
        expect(rows).to_have_count(2)
        expect(rows.nth(0)).to_contain_text('담당 분반 회수')
        expect(rows.nth(1)).to_contain_text('담당 분반 추가')
        for index in (0,1):
            for text in ('python_teacher', '수업 관리자', '02분반'):
                expect(rows.nth(index)).to_contain_text(text)
        assert 'python_teacher' not in owner.url and 'group=grants' in owner.url
        assert owner.url.endswith('#history-results')
        for width, scheme in ((1366, 'light'), (390, 'dark')):
            owner.set_viewport_size({'width':width, 'height':868})
            owner.emulate_media(color_scheme=scheme)
            owner.locator('#history-results').evaluate('el=>el.scrollIntoView()')
            expect(rows.first).to_be_in_viewport()
            assert owner.evaluate('document.documentElement.scrollWidth <= innerWidth')
            owner.screenshot(path=out/f'grants-{width}.png')
        # Inspect the affected data after an actual server process restart.
        with server.offline():
            pass
        assert owner.reload().ok
        expect(rows).to_have_count(2)
        session_only(admin, origin)
        assert not logs
    return dict(browser=browser.version, synthetic=True, loopback_https=True, local_nginx=True, asgi=True,
                readiness=checks, teacher_forbidden=True, reauth_error=401, password_redisplayed=False,
                share_browser_tabs=True, grant_events=['course_revoked','course_granted'],
                session_revoked=True, persisted_after_restart=True)


def main():
    if not __debug__:
        raise RuntimeError('Enable assertions')
    args = ArgumentParser()
    args.add_argument('out', type=Path)
    args.add_argument('--next', type=Path, required=True)
    args.add_argument('--lab', type=Path, required=True)
    opts = args.parse_args()
    opts.out.mkdir(mode=0o700)
    with first_course_server(opts.next, IMAGE, lab=opts.lab) as server, sync_playwright() as pw:
        with pw.chromium.launch(channel='chrome', chromium_sandbox=True,
                                args=[certificate_flag(server.proxy)]) as browser:
            report = run(opts.out, server, browser)
    (opts.out / 'checks.json').write_text(json.dumps(report, indent=2)+'\n')
    print('Verified login, section assignment, recovery, revocation and persisted history')


if __name__ == '__main__':
    main()
