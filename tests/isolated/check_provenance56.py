"""Offline Chrome acceptance of the 43 technical reviews for a pinned distribution."""
from argparse import ArgumentParser
from codecs import BOM_UTF8
import csv
from hashlib import sha256
from io import StringIO
import json
import os
from pathlib import Path
import re
import sys
from time import monotonic, sleep
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_portal_sources import WIDTHS as BASE_WIDTHS, download, layout, links, visit

WIDTHS = tuple(sorted(set(BASE_WIDTHS) | {560, 561, 960, 961}))

RELEASE = 'R10.49.56'
INDEX = 'f73c00db5e9d3050015f9b8b64c4603cb63b3a8f029b69f02c537689d283c588'
COUNT = {'web': 26, 'image': 4, 'browser': 6, 'python': 7}
MEMO_INTERVAL = 0.65
MODES = ('cases', 'packages', 'profiles')
THEMES = ('light', 'dark')
EVIDENCE = Path(__file__).resolve().parents[2] / 'docs/testing/assets/provenance56'


def digest(raw):
    return sha256(raw).hexdigest()


def load_review(kit):
    """Check the source of truth independently of the JavaScript payload."""
    original = (kit / 'index.json').read_bytes()
    assert digest(original) == INDEX
    index = json.loads(original)
    assert index['release'] == RELEASE and not index['production_approved']
    assert [len(index[key]) for key in MODES] == [43, 96, 7]
    technical = {}
    for domain, count in COUNT.items():
        original = (EVIDENCE / domain / 'report.json').read_bytes()
        assert original == (kit / 'technical' / domain / 'report.json').read_bytes()
        rows = json.loads(original)
        assert rows['index_sha256'] == INDEX and rows['release'] == RELEASE
        assert not rows.get('production_approved') and len(rows['cases']) == count
        for item in rows['cases']:
            assert item['id'] not in technical and all(item.get(key) for key in ('checks', 'summary', 'remaining'))
            key = item['id']
            entry = json.loads((kit / 'technical' / (key + '.json')).read_bytes())
            assert entry['index_sha256'] == INDEX and entry['source_sha256'] == digest(original)
            assert entry['case'] == item and entry['release'] == RELEASE
            assert not any(entry[k] for k in ('production_approved', 'redistribution_approved', 'license_review_complete'))
            assert entry['files'] == [row['file'] for row in index['profiles'] if key in row['cases']]
            technical[key] = (domain, item)
    assert set(technical) == {r['id'] for r in index['cases']}
    return index, technical


def row_keys(page):
    return page.locator('#list button.line').evaluate_all('els=>els.map(el=>el.dataset.key)')


def check_menu(page, index):
    """The same header, tabs, columns and toolbar must fit at every CSS boundary."""
    page.evaluate('window.scrollTo(0,0)')
    baseline = None
    for mode, key in zip(MODES, ('id', 'sha256', 'key'), strict=True):
        visit(page, mode)
        assert row_keys(page) == [item[key] for item in index[mode]], mode
        layout(page)
        batch_geometry(page, mode == 'cases')
        geometry = page.locator('header,nav,nav>a').evaluate_all("""els=>els.map(el=>{
           const r=el.getBoundingClientRect();
           return [r.left,r.top,r.width,r.height]
        })""")
        assert len(geometry) == 5
        assert baseline is None or geometry == baseline, (page.viewport_size, mode, geometry, baseline)
        baseline = geometry
        available = page.locator('#scope option').evaluate_all('els=>els.map(el=>el.value)')
        assert len(set(available)) == len(available)
        assert {v for v in available if v.startswith('tech-')} == (
            {'tech-' + domain for domain in COUNT} if mode == 'cases' else set())
        page.evaluate("window.scrollTo(0,document.body.scrollHeight)")
        assert page.locator('nav').bounding_box()['y'] <= 1
        page.evaluate('window.scrollTo(0,0)')


def fit_detail(page):
    layout(page)
    issues = page.locator('#technical-section').evaluate("""s=>{
      const errors=[];
      const box=s.getBoundingClientRect();
      const dlg=s.closest('dialog').getBoundingClientRect();
      if(box.left < dlg.left-1 || box.right > dlg.right+1 || !box.height)errors.push('panel');
      const anchors=[...s.querySelectorAll('a')];
      for(const [i,a] of anchors.entries()){
        const r=a.getBoundingClientRect();
        if(!r.height || !r.width || r.left<box.left-1 || r.right>box.right+1 ||
             a.scrollHeight>a.clientHeight+1)errors.push([i,'clipped action']);
        for(const b of anchors.slice(0,i)){
          const t=b.getBoundingClientRect();
          if(r.top<t.bottom-1 && t.top<r.bottom-1 && r.left<t.right-1 && t.left<r.right-1)
            errors.push([i,'overlap']);
        }
      }
      return errors;
    }""")
    assert not issues, (page.viewport_size, issues)


def open_card(page, identity):
    row = page.locator(f'#list button[data-key="{identity}"]')
    row.press('Enter')
    expect(page.locator('#detail')).to_be_visible()
    expect(page.locator('#close')).to_be_focused()
    return row


def close_card(page, button):
    page.keyboard.press('Escape')
    expect(page.locator('#detail')).to_be_hidden()
    expect(button).to_be_focused()


def compare_technical(page, kit, row, technical):
    domain, item = technical[row['id']]
    identity = row['id']
    section = page.locator('#technical-section')
    assert section.count() == 1 and section.is_visible()
    assert page.locator('#title').text_content() == row['title']
    assert section.locator('.checks li').all_text_contents() == item['checks'], identity
    assert section.locator('.pending').text_content() == item['remaining'], identity
    assert item['summary'] in section.text_content(), identity
    assert 'undefined' not in page.locator('#body').inner_text()
    assert row['id'] in page.locator('#body').inner_text()
    urls = page.locator('#body a').evaluate_all('els=>els.map(a=>a.href)')
    links(kit, urls)
    assert (kit / row['worklist']['path']).as_uri() in urls
    assert (kit / 'review' / row['path']).as_uri() in urls
    expected = {kit / 'technical' / (identity + '.txt'), kit / 'technical' / (identity + '.json'),
                kit / 'technical' / domain / 'report.json'}
    values = section.locator('a').evaluate_all('els=>els.map(a=>a.href)')
    assert len(values) == len(expected) and set(values) == {p.as_uri() for p in expected}, identity
    button = section.locator('a[download]')
    assert button.count() == 1 and button.get_attribute('download') == identity + '.txt'
    assert button.evaluate('a=>a.href') == (kit / 'technical' / (identity + '.txt')).as_uri()
    fit_detail(page)
    return urls


def memo(page, kit, item):
    identity = item['id']
    location = page.url
    with page.expect_download() as event:
        page.locator('#technical-section a[download]').click()
    assert page.url == location and page.locator('#detail').is_visible(), identity
    download_item = event.value
    try:
        assert download_item.suggested_filename == identity + '.txt'
        raw = download_item.path().read_bytes()
        assert raw == (kit / 'technical' / (identity + '.txt')).read_bytes()
        text = raw.decode('utf-8-sig')
        entry = json.loads((kit / 'technical' / (identity + '.json')).read_bytes())
        for part in (identity, RELEASE, INDEX, *entry['files'], entry['source_sha256'],
                     item['summary'], *item['checks'], item['remaining']):
            assert part in text, (identity, 'memo missing', part[:70])
    finally:
        download_item.delete()
    return digest(raw)


def csv_literal(value):
    text = re.sub(r'[\x00-\x1f\x7f]', ' ', value).strip()
    return "'" + text if re.match('^[=+@＝＋－＠-]', text) else text


def read_csv(page, expected, technical):
    save = page.locator('#save-list:enabled')
    expect(save).to_be_visible()
    with page.expect_download() as event:
        save.click()
    file = event.value
    try:
        assert file.suggested_filename == f'Autograde-{RELEASE}-cases.csv'
        raw = file.path().read_bytes()
    finally:
        file.delete()
    assert raw.startswith(BOM_UTF8)
    header, *records = csv.reader(StringIO(raw.decode('utf-8-sig'), newline=''), strict=True)
    assert header == ['판', '항목 ID', '구성요소', '버전', '검토 상태', '권장 담당', '검토 범위', '지문 대상',
                      'SHA-256', '적용 대상', '남은 질문', '요청서', '기술 대조 결과', '기술 검토 메모'], header
    assert [values[1] for values in records] == [row['id'] for row in expected]
    for row, values in zip(expected, records, strict=True):
        fields = dict(zip(header, values, strict=True))
        _, item = technical[row['id']]
        assert fields['판'] == RELEASE and fields['검토 상태'] == '미적용'
        assert fields['요청서'] == row['worklist']['path'] and fields['SHA-256'] == row['sha256']
        assert fields['남은 질문'] == csv_literal(item['remaining']), row['id']
        assert fields['기술 대조 결과'] == csv_literal(item['summary']), row['id']
        assert fields['기술 검토 메모'] == f"technical/{row['id']}.txt"
        for value in values:
            assert not value.lstrip().startswith(('=', '+', '-', '@', '＝', '＋', '－', '＠'))
            assert not re.search(r'[\x00-\x1f\x7f]', value)
    return len(records)


def other_details(page, index, kit):
    urls = set(page.locator('footer a').evaluate_all('els=>els.map(el=>el.href)'))
    for mode, key in (('packages', 'sha256'), ('profiles', 'key')):
        visit(page, mode)
        result = page.locator('button.line').evaluate_all("""buttons=>buttons.map(e=>{
            e.click();
            const d=document.querySelector('dialog[open]');
            const row={key:e.dataset.key,links:[...d.querySelectorAll('a')].map(a=>a.href),
              title:d.querySelector('#title').innerText,content:d.innerText,
              fits:d.scrollWidth<=d.clientWidth+1,tech:!!d.querySelector('#technical-section')};
            d.querySelector('#close').click();
            return row;
        })""")
        for row, seen in zip(index[mode], result, strict=True):
            assert seen['fits'] and seen['links'] and not seen['tech']
            assert seen['key'] == row[key] and row['sha256'] in seen['content']
            assert not re.search(r'undefined|\[object Object\]|\bnull\b', seen['content'])
            if mode == 'profiles':
                assert row['file'] in seen['content']
            else:
                assert row['name'] == seen['title']
            urls.update(seen['links'])
        ids = [r['file' if mode == 'profiles' else key] for r in index[mode]]
        assert download(page, mode, ids, {'SHA256:'}, False, int(RELEASE.rsplit('.', 1)[1])) == len(ids)
    links(kit, urls)
    return urls


def batch_geometry(page, visible):
    button = page.locator('#save-memos')
    assert button.count() == 1 and button.is_visible() == visible
    if not visible:
        return
    assert '메모 모아 저장' in button.inner_text()
    issues = button.evaluate("""m=>{
        const r=m.getBoundingClientRect(), problems=[];
        if(r.height<44 || r.left<0 || r.right>innerWidth || m.scrollWidth>m.clientWidth+1 ||
           m.scrollHeight>m.clientHeight+1)problems.push('memo button');
        for(const other of document.querySelectorAll('#count,#batch,#save-list')){
          const t=other.getBoundingClientRect();
          if(r.top<t.bottom-1 && t.top<r.bottom-1 && r.left<t.right-1 && t.left<r.right-1)
            problems.push(other.id);
        }
        return problems;
    }""")
    assert not issues, (page.viewport_size, issues)


def batch_download(page, kit, expected):
    ids = [row['id'] for row in expected]
    assert row_keys(page) == ids
    action = page.locator('#save-memos')
    expect(action).to_be_enabled()
    current = page.url
    with page.expect_download() as event:
        action.click()
    file = event.value
    try:
        assert file.suggested_filename == f'Autograde-{RELEASE}-memos.txt'
        raw = file.path().read_bytes()
    finally:
        file.delete()
    assert page.url == current and row_keys(page) == ids
    header = f'Autograde {RELEASE} · 검토 메모 {len(ids)}건\n'
    combined = b''.join(b'\n------------------------------\n' + (kit / 'technical' / (key + '.txt')).read_bytes()
                        for key in ids)
    assert raw == BOM_UTF8 + header.encode() + combined, ('memo bundle', len(ids))
    return dict(count=len(ids), sha256=digest(raw))


def filters(page, index, technical, kit):
    results = {}
    visit(page, 'cases')
    page.click('#clear')
    cases = index['cases']
    bundles = {'all': batch_download(page, kit, cases)}
    results['all'] = read_csv(page, cases, technical)
    page.select_option('#scope', 'pending')
    assert row_keys(page) == [r['id'] for r in cases]
    page.select_option('#scope', 'done')
    assert not row_keys(page) and page.locator('#save-list').is_disabled()
    assert page.locator('#save-memos').is_disabled()
    page.click('#clear')
    page.fill('#find', 'does-not-exist')
    assert not row_keys(page) and page.locator('.empty').is_visible() and page.locator('#save-list').is_disabled()
    page.click('#clear')
    for domain, count in COUNT.items():
        page.select_option('#scope', 'tech-' + domain)
        expected = [row for row in cases if technical[row['id']][0] == domain]
        assert len(expected) == count and row_keys(page) == [row['id'] for row in expected]
        bundles[domain] = batch_download(page, kit, expected)
        results[domain] = read_csv(page, expected, technical)
    page.click('#clear')
    for profile in index['profiles']:
        visit(page, 'profiles')
        page.click('#clear')
        key = profile['key']
        page.locator(f'button[data-key="{key}"]').click()
        page.click('#pick')
        expect(page.locator('nav a[href="#cases"]')).to_have_attribute('aria-current', 'page')
        expect(page.locator('#profile')).to_have_value(key)
        rows = [r for r in cases if r['id'] in profile['cases']]
        assert row_keys(page) == [r['id'] for r in rows]
        results[key] = {}
        for domain in COUNT:
            page.select_option('#scope', 'tech-' + domain)
            expected = [r for r in rows if technical[r['id']][0] == domain]
            assert row_keys(page) == [r['id'] for r in expected], (key, domain)
            if not expected:
                assert page.locator('.empty').is_visible() and page.locator('#save-list').is_disabled()
                assert page.locator('#save-memos').is_disabled()
                results[key][domain] = 0
                continue
            if key == 'update':
                bundles['update-' + domain] = batch_download(page, kit, expected)
            results[key][domain] = read_csv(page, expected, technical)
            identity = expected[-1]['id']
            page.fill('#find', identity)
            assert row_keys(page) == [identity]
            page.fill('#find', '')
            assert len(row_keys(page)) == len(expected)
    page.click('#clear')
    page.select_option('#profile', 'standard/ubuntu-arm64')
    page.select_option('#scope', 'tech-web')
    page.fill('#find', 'client-only')
    expected = [r for r in cases if r['title'] == 'client-only']
    assert row_keys(page) == [r['id'] for r in expected] and len(expected) == 2
    visit(page, 'packages')
    assert page.input_value('#profile') == 'standard/ubuntu-arm64'
    assert len(row_keys(page)) == 78
    page.go_back()
    expect(page.locator('nav a[href="#cases"]')).to_have_attribute('aria-current', 'page')
    assert (page.input_value('#find'), page.input_value('#scope')) == ('client-only', 'tech-web')
    assert row_keys(page) == [r['id'] for r in expected]
    bundles['scoped_search'] = batch_download(page, kit, expected)
    results['scoped_search'] = read_csv(page, expected, technical)
    page.click('#clear')
    assert page.input_value('#scope') == page.input_value('#profile') == page.input_value('#find') == ''
    assert len(row_keys(page)) == len(cases)
    return results, bundles


def geometry(page, index, kit, technical):
    samples = [(domain, next(r for r in index['cases'] if technical[r['id']][0] == domain))
               for domain in COUNT]
    for width in WIDTHS:
        page.set_viewport_size({'width': width, 'height': 900 if width >= 900 else 812})
        for theme in THEMES:
            page.emulate_media(color_scheme=theme)
            check_menu(page, index)
            visit(page, 'cases')
            for domain, sample in samples:
                page.select_option('#scope', 'tech-' + domain)
                assert len(row_keys(page)) == COUNT[domain]
                layout(page)
                trigger = open_card(page, sample['id'])
                compare_technical(page, kit, sample, technical)
                close_card(page, trigger)
            page.click('#clear')


def inspect_cards(page, index, kit, technical, out):
    memos, urls = {}, set()
    next_click = 0
    for width, theme in ((320, 'dark'), (1440, 'light')):
        page.set_viewport_size({'width': width, 'height': 910})
        page.emulate_media(color_scheme=theme)
        page.evaluate('scrollTo(0,0)')
        if width == 1440:
            page.screenshot(path=out / 'overview.png')
        for row in index['cases']:
            identity = row['id']
            trigger = open_card(page, identity)
            urls.update(compare_technical(page, kit, row, technical))
            if width == 1440:
                # Allow a reader's pace. Chrome throttles bursts of automated file downloads.
                sleep(max(0, next_click - monotonic()))
                next_click = monotonic() + MEMO_INTERVAL
                memos[identity] = memo(page, kit, technical[identity][1])
            close_card(page, trigger)
    for width, theme, domain in ((1440, 'light', 'browser'), (375, 'dark', 'python')):
        page.set_viewport_size({'width': width, 'height': 960 if width == 1440 else 864})
        page.emulate_media(color_scheme=theme)
        page.select_option('#scope', 'tech-' + domain)
        page.evaluate('scrollTo(0,0)')
        page.screenshot(path=out / f'filter-{width}.png')
        trigger = open_card(page, row_keys(page)[0])
        page.locator('#detail').evaluate("""el=>{
           const y=el.querySelector('#technical-section').getBoundingClientRect().top;
           el.scrollTop+=y-el.querySelector('.spread').getBoundingClientRect().bottom-10;
        }""")
        page.screenshot(path=out / f'detail-{width}.png')
        close_card(page, trigger)
        page.click('#clear')
    assert len(memos) == len(set(memos.values())) == 43
    return memos, urls


def run(kit, out):
    start_pin = digest((kit / 'START.html').read_bytes())
    index, technical = load_review(kit)
    out.mkdir(parents=True, exist_ok=False)
    errors, external = [], []
    with sync_playwright() as playwright, playwright.chromium.launch(channel='chrome', chromium_sandbox=True) as browser:
        page = browser.new_page(locale='ko-KR', offline=True, accept_downloads=True)
        page.set_default_timeout(5000)
        page.on('pageerror', lambda e: errors.append(type(e).__name__))
        page.on('console', lambda e: errors.append(e.type) if e.type == 'error' else None)
        page.on('request', lambda r: external.append(1) if urlsplit(r.url).scheme not in ('file', 'blob') else None)
        page.goto((kit / 'START.html').as_uri())
        page.locator('button.line').first.wait_for()
        assert '회신 기록 미적용' in page.inner_text('#batch')
        geometry(page, index, kit, technical)
        memos, urls = inspect_cards(page, index, kit, technical, out)
        page.set_viewport_size({'width': 320, 'height': 780})
        urls.update(other_details(page, index, kit))
        page.set_viewport_size({'width': 1440, 'height': 920})
        page.emulate_media(color_scheme='light')
        csv_rows, bundles = filters(page, index, technical, kit)
        assert not errors and not external, (errors, external)
        assert start_pin == digest((kit / 'START.html').read_bytes()), 'START.html changed during the trial'
        result = dict(chrome=browser.version, release=RELEASE, start_sha256=start_pin,
                      index_sha256=INDEX, widths=WIDTHS, themes=THEMES, production_approved=False, signed=False,
                      menu_stable=True, filter_restored=True, keyboard=True, offline=True, errors=0,
                      external_requests=0, unique_local_links=len(urls), memo_sha256=memos, csv_rows=csv_rows,
                      memo_min_interval_seconds=MEMO_INTERVAL, combined_downloads=bundles,
                      csv_formula_like_cells=0, domains=COUNT, profile_domain_filters=7*len(COUNT),
                      layout_views=len(MODES) * len(THEMES) * len(WIDTHS),
                      sample_dialog_views=len(COUNT) * len(THEMES) * len(WIDTHS),
                      all_case_dialog_views=2*len(index['cases']), other_dialog_views=96+7,
                      captures=sorted(p.name for p in out.glob('*.png')))
    encoded = json.dumps(result, indent=2, sort_keys=True, ensure_ascii=False)
    (out / 'report.json').write_text(encoded + '\n', encoding='utf-8')
    print(encoded)


if __name__ == '__main__':
    os.umask(0o077)
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('--kit', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--release', type=int, choices=(56, 57, 58, 59), default=56)
    args = parser.parse_args()
    if args.release == 57:
        RELEASE = 'R10.49.57'
        INDEX = '6b34efa0996062e8d84956c0850ce715d43ce9e056eafaed506d11a2e1c8260a'
        EVIDENCE = EVIDENCE.with_name('provenance57')
    elif args.release == 58:
        RELEASE = 'R10.49.58'
        INDEX = 'a06ef8e1929b0e6a1eac8f1c6286cea34f47b213aa19413727c97b802910f333'
        EVIDENCE = EVIDENCE.with_name('provenance58')
    elif args.release == 59:
        RELEASE = 'R10.49.59'
        INDEX = 'cf99a7a63454aa786dc43bcd60501b048ce05804dbc57178ff8489594b84df97'
        EVIDENCE = EVIDENCE.with_name('provenance59')
    run(args.kit.resolve(strict=True), args.output)
