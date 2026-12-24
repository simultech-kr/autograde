"""Exercise the instructor server and downloaded semester HTML in an offline Chrome context.

Use only generated SQLite fixtures. Optional --legacy is the previous public Python
walkthrough's samples directory, never a teacher's private download directory.
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager
from hashlib import sha256
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / 'src'), str(ROOT / 'tests/integration'), str(ROOT / 'scripts')]
import test_instructor_semester_web as web
from build_semester_check import build
from demo_python_class import seed_members
from check_large_semester import run as generate


def download(browser, root):
    with contextmanager(web.portal.__wrapped__)(root, object()) as portal:
        _, admin = web.attach_admin(portal, root)
        seed_members(admin.state, 'come3105', {'99000007': 'synthetic semester password'})
        sid, _, _ = web.submit(portal, root, {
            'main.py': b'print("private-example")\n', '자료：예제.txt': b'test\n', '함수？.py': b'pass\n'})
        state = admin.state
        state.transition_bundle_submission(sid, 'queued')
        state.transition_bundle_submission(sid, 'running')
        state.record_bundle_graded_result(sid, result_id='finished', score=7.375, max_score=10)
        state.publish_bundle_result(sid)
        origin = 'http://127.0.0.1:' + str(portal[0].server_port)
        with browser.new_context(extra_http_headers={'Authorization': web.AUTH}) as ctx:
            ctx.route('**/*', lambda r: r.continue_() if r.request.url.startswith(origin + '/') else r.abort())
            page = ctx.new_page()
            page.set_default_timeout(8000)
            response = page.goto(origin + web.ROOT + '?policy=latest')
            assert response.status == 200
            for name in ('grades.csv', 'submissions.zip', 'check.html'):
                with page.expect_download() as incoming:
                    page.locator('a[href*="/' + name + '?"][href*="scope=all"]').click()
                incoming.value.save_as(root / name)
                assert incoming.value.suggested_filename.endswith(Path(name).suffix)
        assert b'private-example' not in (root / 'check.html').read_bytes()


def alter(root, mode):
    path = root / (mode + '.zip')
    with ZipFile(root / 'submissions.zip') as source, ZipFile(path, 'w') as target:
        manifest = json.loads(source.read('manifest.json'))
        member = next(f for f in manifest['file_inventory']['files'] if f['path'].endswith('main.py'))
        code = b'print("changed")\n'
        if mode == 'retag':
            member.update(size=len(code), sha256='sha256:' + sha256(code).hexdigest())
        for info in source.infolist():
            data = source.read(info)
            if info.filename == member['path']:
                if mode == 'missing':
                    continue
                data = code
            if info.filename == 'manifest.json' and mode == 'retag':
                data = json.dumps(manifest, ensure_ascii=False).encode()
            target.writestr(info, data)
    return path


def check_files(page, csv, archive, tone='ok', title='', cancel=False):
    page.locator('#csv').set_input_files(csv)
    expect(page.locator('#feedback')).to_be_hidden()
    page.locator('#zip').set_input_files(archive)
    expect(page.locator('#proof')).to_be_hidden()
    if cancel:
        page.evaluate("() => {document.querySelector('#start').click();document.querySelector('#stop').click()}")
        expect(page.locator('#feedback')).to_have_attribute('data-tone', 'stopped')
        expect(page.locator('#proof')).to_be_hidden()
    page.locator('#start').click()
    expect(page.locator('#feedback')).to_have_attribute('data-tone', tone, timeout=35000)
    if title:
        expect(page.locator('#outcome')).to_contain_text(title)
    if tone == 'failed':
        expect(page.locator('#proof')).to_be_hidden()
    assert all(value not in page.locator('body').inner_text() for value in
               ['20260001', '99000007', 'private-example', '7.375', '990001', '자료：예제.txt', '함수？.py'])


def offline(ctx, root, evidence, legacy):
    errors = []
    network = []
    page = ctx.new_page()
    page.on('pageerror', lambda exc: errors.append(type(exc).__name__))
    page.on('request', lambda req: network.append(True) if req.url.startswith(('http:', 'https:')) else None)
    page.set_default_timeout(8000)
    page.goto((root / 'check.html').as_uri())
    expect(page.locator('#demo')).to_be_hidden()
    expect(page.locator('#intro')).to_contain_text('분반 전체 · 최신 제출')
    csv, archive = root / 'grades.csv', root / 'submissions.zip'
    check_files(page, csv, archive, title='포털에서 받은 두 원본과 일치')
    expect(page.locator('#files')).to_have_text('3개')
    expect(page.locator('#students')).to_have_text('2명')
    page.screenshot(path=evidence / 'portal.png', full_page=True)
    check_files(page, root / 'sample/latest.csv', archive, 'failed', '이 점수표는 대조 도구의 기준과 다릅니다')
    for mode in ('missing', 'changed', 'retag'):
        other = alter(root, mode)
        check_files(page, csv, other, 'failed', '서버에서 만든 제출물 ZIP과 다릅니다' if mode == 'retag' else '제출')
    page.locator('#reset').click()
    expect(page.locator('#start')).to_be_disabled()
    expect(page.locator('#feedback')).to_be_hidden()
    page.goto((root / 'demo.html').as_uri())
    for width in (1366, 768, 375, 320):
        page.set_viewport_size({'width': width, 'height': 860})
        page.emulate_media(color_scheme='dark' if width == 375 else 'light')
        for choice, text in [('latest', '3차 제출 · 60점'), ('best', '2차 제출 · 100점'), ('mixed', '')]:
            button = page.locator('[data-example=' + choice + ']')
            button.click()
            expect(page.locator('#feedback')).to_have_attribute('data-tone', 'ok' if text else 'failed')
            expect(button).to_have_attribute('aria-pressed', 'true')
            if text:
                expect(page.locator('#explanation')).to_contain_text(text)
                expect(page.locator('#review')).to_contain_text('미제출 1건')
            else:
                expect(page.locator('#outcome')).to_contain_text('점수 CSV와 제출물 ZIP이 다릅니다')
                expect(page.locator('#proof')).to_be_hidden()
            assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
            if (width, choice) in ((1366, 'best'), (1366, 'mixed'), (375, 'latest')):
                page.screenshot(path=evidence / f'{choice}-{width}.png', full_page=True)
    page.set_viewport_size({'width': 1366, 'height': 860})
    for size, value in [('60x12', '720건'), ('100x20', '2,000건')]:
        for policy in ('latest', 'best'):
            check_files(page, root / size / (policy + '.csv'), root / size / (policy + '.zip'),
                        cancel=size == '100x20' and policy == 'latest')
            expect(page.locator('#submissions')).to_have_text(value)
    check_files(page, csv, root / 'changed.zip', 'failed', '제출 파일이 기록과 다릅니다')
    check_files(page, csv, root / 'missing.zip', 'failed')
    if legacy:
        check_files(page, legacy / 'grades-100.csv', legacy / 'submissions-100.zip', 'limited', '파일별 검증값 없음')
    assert not network and not errors
    assert page.evaluate('localStorage.length + sessionStorage.length') == 0


def run(evidence, legacy):
    evidence.mkdir(mode=0o700, exist_ok=False)
    with TemporaryDirectory() as folder, sync_playwright() as p, p.chromium.launch(channel='chrome') as browser:
        root = Path(folder).resolve()
        download(browser, root)
        generated = [generate(root / name, n, labs, sample=name == 'sample')
                     for name, n, labs in [('sample', 3, 1), ('60x12', 60, 12), ('100x20', 100, 20)]]
        meta = build(root / 'demo.html', root / 'sample')
        with browser.new_context(offline=True, locale='ko-KR', viewport={'width': 1366, 'height': 860}) as ctx:
            offline(ctx, root, evidence, legacy)
        return dict(html=meta, sqlite=generated, chrome=browser.version, synthetic=True, offline=True,
                    http_downloads=3, widths=[1366, 768, 375, 320], legacy_limited=bool(legacy),
                    rejected=['mixed', 'wrong_csv', 'missing', 'changed', 'retag'], production_approved=False)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('evidence', type=Path, help='New directory for synthetic screenshots')
    parser.add_argument('--legacy', type=Path)
    args = parser.parse_args()
    print(json.dumps(run(args.evidence, args.legacy), indent=2))
