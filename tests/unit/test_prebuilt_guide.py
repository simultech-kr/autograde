"""Offline guide tests. capture() checks real delivery bytes before taking a screenshot."""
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
    from scripts.portal_installer import prebuilt_guide as guide
finally:
    sys.path.pop(0)


def command(page):
    return unescape(re.search(r'<pre id="command"[^>]*>(.*?)</pre>', page, re.S)[1])


@pytest.mark.parametrize('edition', ['standard', 'google'])
def test_page_contract(edition):
    pin = sha256(edition.encode()).hexdigest()
    page = guide.render(edition, pin).decode()
    assert page == guide.render(edition, pin).decode()
    for tag in ('style', 'script'):
        body, = re.findall(fr'<{tag}>(.*?)</{tag}>', page, re.S)
        assert "'sha256-" + b64encode(sha256(body.encode()).digest()).decode() + "'" in page
    assert "default-src 'none'" in page and "connect-src 'none'" in page
    assert '@@' not in page and 'http:' not in page and 'https:' not in page
    assert page.count(pin) == 2 and page.count('<button') == 1
    assert all(word in page for word in ('출하 보류', 'Ubuntu 24.04 AMD64', 'Node.js 26.15.1',
                                         'npm 11.21.3', 'classroom-setup', '별도 경로', '실제 채점', '복원',
                                         'SHA256SUMS', '원본 파일 6개', '폴더가 없어도'))
    cmd = command(page)
    assert cmd.count('python3.12') == 1
    assert 'python3.12 -ISB ./Autograde-Web.pyz check --kit "$kit"' in cmd
    assert 'sha256sum --check --strict' in cmd and 'IFS= read -r -p' in cmd
    assert not any(op in cmd for op in ('sudo ', 'install', 'restore', 'eval ', 'curl ', 'source '))


@pytest.mark.parametrize('edition', ['google ', 'other', None, 0, '<script>'])
def test_invalid_edition(edition):
    with pytest.raises(ValueError):
        guide.render(edition, 'a' * 64)


@pytest.mark.parametrize('pin', [None, [], 'a' * 63, 'B' * 64, 'a' * 64 + '\n', '<script>'])
def test_invalid_pin(pin):
    with pytest.raises(ValueError):
        guide.render('standard', pin)


@pytest.mark.skipif(not all(shutil.which(k) for k in ('bash', 'sha256sum', 'python3.12')),
                    reason='Bash, sha256sum and Python 3.12 are required')
def test_bash_preserves_path_and_refuses_tampering(tmp_path):
    folder = tmp_path.resolve()
    kit = folder / '수업 준비 $(touch injected)'
    kit.mkdir()
    tool = folder / 'Autograde-Web.pyz'
    tool.write_bytes(b'import sys\nassert sys.argv[1:3] == ["check","--kit"] and len(sys.argv) == 4\n'
                     b'assert sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode\nprint(sys.argv[3])')
    page = guide.render('standard', sha256(tool.read_bytes()).hexdigest()).decode()
    script = command(page)

    def run(path):
        return subprocess.run(['bash', '--noprofile', '--norc', '-c', script], cwd=folder,
                              env={'PATH': os.environ['PATH']}, input=str(path) + '\n',
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=10)
    for invalid in ('relative', '', kit / 'missing', tool):
        result = run(invalid)
        assert result.returncode and not result.stdout
    result = run(kit)
    assert result.returncode == 0 and result.stdout.strip() == str(kit)
    assert not (folder / 'injected').exists()
    tool.write_bytes(b'print("do not execute")')
    result = run(kit)
    assert result.returncode != 0 and not result.stdout


def _exercise(html, width, theme):
    from playwright.sync_api import sync_playwright
    errors = []
    start = html.as_uri()
    denied = width < 600
    with sync_playwright() as runner:
        with runner.chromium.launch(channel="chrome", headless=True, chromium_sandbox=True) as browser:
            with browser.new_context(viewport={"width": width, "height": 940}, color_scheme=theme,
                                     locale="ko-KR", offline=True) as context:
                page = context.new_page()
                page.on('request', lambda r: errors.append('request') if r.url != start else None)
                page.on('pageerror', lambda _: errors.append('script'))
                page.on('console', lambda m: errors.append('console') if m.type == 'error' else None)
                mock = "throw Error('denied')" if denied else 'window.copied=value'
                page.add_init_script("Object.defineProperty(navigator,'clipboard',{value:{writeText:async(value)=>{"
                                     + mock + "}}});")
                page.goto(start)
                page.set_default_timeout(2500)
                check, cmd, copy = (page.locator('#' + k) for k in ('confirm', 'command', 'copy'))
                assert not check.is_checked() and cmd.is_hidden() and copy.is_disabled()
                copy.focus()
                page.keyboard.press('Tab')
                assert check.evaluate('el=>el.matches(":focus-visible")')
                page.keyboard.press('Space')
                assert check.is_checked() and not copy.is_disabled() and cmd.is_visible()
                page.keyboard.press('Tab')
                assert copy.evaluate('el=>el.matches(":focus-visible")')
                assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
                assert page.evaluate("""() => [...document.querySelectorAll('section,button,#pin,pre')]
                     .every(el => el.scrollWidth <= el.clientWidth + 1)""")
                assert copy.bounding_box()['height'] >= 44
                page.keyboard.press('Enter')
                page.wait_for_function("()=> /복사했습니다|선택한 명령/.test(document.getElementById('status').textContent)")
                got = page.evaluate("window.getSelection().toString()" if denied else "window.copied")
                assert got == command(html.read_text(encoding='utf-8')) == cmd.text_content()
                page.evaluate('window.getSelection().removeAllRanges()')
                page.keyboard.press('Shift+Tab')
                page.keyboard.press('Space')
                assert not check.is_checked() and cmd.is_hidden() and copy.is_disabled()
                page.keyboard.press('Space')
                check.evaluate("el=>{el.blur();window.scrollTo(0,0)}")
                snapshot = page.screenshot(full_page=True)
                page.reload()
                assert cmd.is_hidden() and not check.is_checked() and copy.is_disabled()
                assert not errors
                return snapshot


def capture(html: Path, destination: Path):
    """Call with the delivered START.html and a new absolute PNG filename."""
    assert __debug__ and html.name == 'START.html' and html.resolve(strict=True) == html
    assert destination.suffix == '.png' and destination.resolve() == destination and not destination.exists()
    pin = sha256((html.parent / 'Autograde-Web.pyz').read_bytes()).hexdigest()
    data = html.read_bytes()
    edition, = [s for s in ('standard', 'google') if data == guide.render(s, pin)]
    width, theme = (1366, 'light') if edition == 'standard' else (390, 'dark')
    raw = _exercise(html, width, theme)
    with destination.open('xb') as image:
        image.write(raw)


@pytest.mark.parametrize("edition,width,theme", [
    ("standard", 1366, "light"), ("google", 390, "dark"),
    ("standard", 320, "light"), ("google", 768, "dark"),
])
def test_local_browser(tmp_path, edition, width, theme):
    pytest.importorskip("playwright.sync_api")
    html = tmp_path.resolve() / "START.html"
    html.write_bytes(guide.render(edition, sha256(b"demo").hexdigest()))
    assert _exercise(html, width, theme).startswith(b"\x89PNG")
