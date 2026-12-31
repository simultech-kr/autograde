"""Check the portable presentation offline, including every boundary example."""
from pathlib import Path
from decimal import Decimal, ROUND_CEILING
import json
import subprocess
import sys

from playwright.sync_api import sync_playwright
from autograde.python_tariff import Tariff


def verify(path: Path, output: Path):
    output.mkdir(mode=0o700)
    report = Path(__file__).resolve().parents[2] / 'docs/operations/evidence/python-graded-copies/check.json'
    classroom = json.loads(report.read_text(encoding='utf-8'), parse_float=Decimal)['classroom']
    timing = [str(max(classroom[w][metric]['p95'] for w in ('first', 'resubmit'))
                  .quantize(Decimal('.1'), rounding=ROUND_CEILING)) + '초'
              for metric in ('receipt_seconds', 'visibility_seconds')]
    sources = Tariff(25, 15, 700, 4200).lesson()
    expected = {}
    for minutes in (25, 26, 40, 41, 116):
        expected[minutes] = []
        for name in ('negative.py', 'solution.py'):
            fee = subprocess.check_output([sys.executable, '-IBS', '-c', sources[name]],
                                          input=f'{minutes}\n', text=True, timeout=5)
            expected[minutes].append(f'{int(fee):,}원')
    errors = []
    with sync_playwright() as pw, pw.chromium.launch(channel='chrome', headless=True, chromium_sandbox=True) as browser:
        ctx = browser.new_context(offline=True, service_workers='block')
        page = ctx.new_page()
        page.on('pageerror', lambda exc: errors.append(str(exc)))
        page.on('request', lambda req: errors.append('network') if not req.url.startswith(('file:', 'data:')) else None)
        page.goto(path.resolve().as_uri())
        for width in (1366, 768, 375, 320):
            page.set_viewport_size(dict(width=width, height=960))
            page.evaluate('Promise.all(Array.from(document.images, e => e.decode()))')
            assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
            assert page.locator('img').count() == 6
            buttons = page.locator('.choices button').all()
            assert [int(b.inner_text().strip('분')) for b in buttons] == list(expected)
            for button in buttons:
                minutes = int(button.inner_text().strip('분'))
                button.click()
                assert button.get_attribute('aria-pressed') == 'true'
                assert page.locator('#try .money strong').all_text_contents() == expected[minutes]
            assert page.locator('nav a').count() == 6
            for a in page.locator('nav a').all():
                a.click()
                assert page.url.endswith(a.get_attribute('href'))
                assert page.locator(a.get_attribute('href')).is_visible()
            last = page.locator('#delivery-check')
            assert last.locator('.money strong').all_text_contents() == timing
            assert '40명' in last.inner_text() and '모의 학생' in last.inner_text()
            last.locator('summary').focus()
            page.keyboard.press('Enter')
            assert last.locator('details[open]').is_visible()
            assert '최신 답안을 모두' in last.inner_text()
            assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
            if width in (1366, 375):
                last.screenshot(path=output / f'class-{width}.png')
            last.locator('summary').click()
            assert last.locator('details[open]').count() == 0
            page.locator('footer a').click()
            page.get_by_role('button', name='26분', exact=True).click()
            if width in (1366, 375):
                page.screenshot(path=output / f'{width}.png')
        assert not errors, errors
    print('PASS offline presentation, 4 widths, 6 anchors, 5 pairs of Python results and class evidence')


if __name__ == '__main__':
    if not __debug__:
        raise SystemExit('Enable assertions')
    verify(Path(sys.argv[1]), Path(sys.argv[2]))

