"""Offline operator guide. No installed service, real clipboard or private path input."""
from base64 import b64encode
from hashlib import sha256
from html import unescape
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts.portal_installer import prebuilt_audit_guide as guide
finally:
    sys.path.pop(0)


def commands(page):
    return {name: unescape(body) for name, body in
            re.findall(r'<template id="cmd-([a-z]+)">(.*?)</template>', page, re.S)}


def test_offline_static_contract():
    pin = sha256(b"tool").hexdigest()
    page = guide.render(pin).decode()
    assert page.encode() == guide.render(pin)
    assert '@@' not in page and 'http:' not in page and 'https:' not in page
    assert "default-src 'none'" in page and "connect-src 'none'" in page and "form-action 'none'" in page
    for tag in ('script', 'style'):
        data, = re.findall(fr'<{tag}>(.*?)</{tag}>', page, re.S)
        assert "'sha256-" + b64encode(sha256(data.encode()).digest()).decode() + "'" in page
    assert all(x not in page for x in ('<form', '<textarea', 'readText', 'localStorage', 'sessionStorage', 'fetch('))
    assert sorted(re.findall(r'<input type="([^"]+)"', page)) == ['checkbox', 'radio', 'radio']
    assert all(x in page for x in ('7b9bba1fb0d4', 'Ubuntu 24.04 AMD64', '읽기 전용', '별도 경로', '원본 480개',
                                    '파일 308개', '웹 파일 103개', '서비스 실행', '키 값', '캐시',
                                    'node_modules', '성적', '백업', '배포 승인', '현재 설치를 유지'))
    options = commands(page)
    assert options.keys() == {'standard', 'google'}
    assert page.count(pin) == 3
    for edition, command in options.items():
        assert command.count(pin) == 1 and command.count('python3.12') == 1
        assert f'python3.12 -ISB ./Autograde-Check-Web.pyz --edition {edition} --root "$root"' in command
        assert 'sha256sum --check --strict' in command and 'IFS= read -r -p' in command
        assert not any(op in command for op in ('sudo ', 'install', 'restore', 'eval ', 'curl ', 'rm ', 'source '))


@pytest.mark.parametrize('bad', [None, 5, 'A' * 64, 'f' * 63, '0' * 64 + '\n', '</template>'])
def test_invalid_pin(bad):
    with pytest.raises(ValueError):
        guide.render(bad)


@pytest.mark.skipif(not all(shutil.which(name) for name in ('bash', 'sha256sum', 'python3.12')),
                    reason='Bash, sha256sum and Python 3.12 are required')
@pytest.mark.parametrize('edition', ['standard', 'google'])
def test_bash_treats_paths_as_data_and_stops_on_sha_mismatch(tmp_path, edition):
    folder = tmp_path.resolve()
    root = folder / '교실 $(touch injected) & "literal"'
    root.mkdir()
    app = folder / 'Autograde-Check-Web.pyz'
    app.write_bytes(b'import sys\nassert sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode\n'
                    b'assert len(sys.argv) == 5 and sys.argv[1:4:2] == ["--edition", "--root"]\n'
                    b'print(sys.argv[2], sys.argv[4])')
    command = commands(guide.render(sha256(app.read_bytes()).hexdigest()).decode())[edition]

    def run(path):
        return subprocess.run(['bash', '--noprofile', '--norc', '-c', command], cwd=folder, text=True,
                              env={'PATH': os.environ['PATH']}, input=str(path) + '\n',
                              capture_output=True, timeout=10)

    for invalid in ('', '.', root.name, app, root / 'missing'):
        result = run(invalid)
        assert result.returncode and not result.stdout
    result = run(root)
    assert result.returncode == 0 and result.stdout == f'{edition} {root}\n'
    assert not (folder / 'injected').exists() and not list(root.iterdir())
    app.write_bytes(b'print("overwritten tool must not execute")')
    result = run(root)
    assert result.returncode != 0 and not result.stdout


def _exercise(html, width, theme):
    from playwright.sync_api import sync_playwright

    denied = width < 600
    start = html.as_uri()
    options = commands(html.read_text(encoding='utf-8'))
    errors = []
    with sync_playwright() as runner:
        with runner.chromium.launch(channel="chrome", headless=True, chromium_sandbox=True) as browser:
            with browser.new_context(viewport={"width": width, "height": 970}, color_scheme=theme,
                                     locale="ko-KR", offline=True) as context:
                page = context.new_page()
                page.set_default_timeout(3000)
                page.on('pageerror', lambda _: errors.append('script'))
                page.on('request', lambda r: errors.append('request') if r.url != start else None)
                page.on('console', lambda m: errors.append('console') if m.type == 'error' else None)
                mock = "throw Error('denied')" if denied else ''
                page.add_init_script("window.writes=[];Object.defineProperty(navigator,'clipboard',{value:{"
                                     "writeText:async text=>{window.writes.push(text);" + mock + "}}});")
                page.goto(start)
                confirm, cmd, copy = (page.locator('#' + key) for key in ('confirm', 'command', 'copy'))
                standard, google = (page.locator(f'input[value={key}]') for key in ('standard', 'google'))

                def locked():
                    assert not confirm.is_checked() and cmd.is_hidden() and copy.is_disabled()
                    assert not cmd.text_content()

                locked()
                assert confirm.is_disabled() and not standard.is_checked() and not google.is_checked()
                nav = page.get_by_role("navigation", name="전산 담당자 안내")
                for target in ('inspect', 'result', 'prepare'):
                    nav.locator(f'a[href="#{target}"]').focus()
                    page.keyboard.press('Enter')
                    assert page.evaluate("document.activeElement.id") == target
                page.keyboard.press('Tab')
                assert standard.evaluate('el=>el.matches(":focus-visible")')
                page.keyboard.press('Space')
                chosen = 'google' if denied else 'standard'
                if denied:
                    page.keyboard.press('ArrowRight')
                locked()
                radio = google if denied else standard
                assert radio.is_checked() and confirm.is_enabled()
                page.keyboard.press('Tab')
                assert confirm.evaluate('el=>el.matches(":focus-visible")')
                page.keyboard.press('Space')
                assert cmd.is_visible() and copy.is_enabled() and cmd.text_content() == options[chosen]
                assert not page.evaluate("window.writes")
                assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
                assert page.evaluate("""() => [...document.querySelectorAll('section,nav,button,label,#pin,pre')]
                    .every(el => el.scrollWidth <= el.clientWidth + 1)""")
                assert copy.bounding_box()['height'] >= 44
                page.keyboard.press('Tab')
                assert copy.evaluate('el=>el.matches(":focus-visible")')
                page.keyboard.press('Enter')
                page.wait_for_function("()=> /복사했습니다|선택한 명령/.test(document.getElementById('status').textContent)")
                assert page.evaluate('window.writes') == [options[chosen]]
                if denied:
                    assert page.evaluate("window.getSelection().toString()") == options[chosen]
                page.evaluate('window.getSelection().removeAllRanges()')
                page.keyboard.press('Shift+Tab')
                page.keyboard.press('Space')
                locked()
                page.keyboard.press('Space')
                page.evaluate("document.activeElement.blur(); window.scrollTo(0,0)")
                snapshot = page.screenshot(full_page=True)
                radio.focus()
                page.keyboard.press('ArrowLeft' if denied else 'ArrowRight')
                locked()
                assert not radio.is_checked()
                page.keyboard.press('Tab')
                page.keyboard.press('Space')
                assert cmd.text_content() == options['standard' if denied else 'google']
                assert page.evaluate('window.writes') == [options[chosen]]
                page.reload()
                locked()
                assert not standard.is_checked() and not google.is_checked() and confirm.is_disabled()
                assert not page.evaluate("window.writes") and not errors
                return snapshot


def capture(html: Path, target: Path, width=1366):
    """Capture the delivered offline guide with its actual checker digest."""
    assert __debug__ and html.name == 'START.html' and html.resolve(strict=True) == html
    assert target.suffix == '.png' and target.resolve() == target and not target.exists()
    app = html.parent / 'Autograde-Check-Web.pyz'
    assert app.resolve(strict=True) == app and app.is_file() and 0 < app.stat().st_size <= 1 << 20
    assert html.read_bytes() == guide.render(sha256(app.read_bytes()).hexdigest())
    raw = _exercise(html, width, 'dark' if width < 600 else 'light')
    with target.open('xb') as image:
        image.write(raw)


@pytest.mark.parametrize("width,theme", [(320, "light"), (390, "dark"), (768, "dark"), (1366, "light")])
def test_local_browser(tmp_path, width, theme):
    pytest.importorskip("playwright.sync_api")
    html = tmp_path.resolve() / "START.html"
    html.write_bytes(guide.render(sha256(b"demo").hexdigest()))
    assert _exercise(html, width, theme).startswith(b"\x89PNG")
