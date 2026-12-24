"""Synthetic scope, safe paths and CSP coverage for the offline IDE review."""
from base64 import b64encode
from hashlib import sha256
from pathlib import Path
import re
import runpy

import pytest


render = runpy.run_path(str(Path(__file__).resolve().parents[2] / 'scripts/ide/npm_origin_view.py'))['render']
HASH = 'c' * 64
LINK = f'notices/{HASH}.txt'


def sample(**notice):
    data = dict(kind='readme', path='node_modules/test/README.md', sha256=HASH, file=LINK)
    data.update(notice)
    row = dict(kind='nested', ref='package:node_modules/lib/test/package.json', name='@example/library',
               owner='@example/test@1.0', version='1.1.0', owner_declaration='ISC', declarations=['MIT'],
               installed=6, matched=3, changed=1, missing=1, not_checked=1, manifest_sha256='1' * 64,
               source_sha256='2' * 64, lockfile='extensions/example/package-lock.json', notices=[data])
    application = dict(kind='application', ref='autograde-ide', name='Autograde IDE',
                       owner='제품 패키지', version='1.0', declarations=[], installed=0, matched=0,
                       changed=0, missing=0, not_checked=0, manifest_sha256=None, notices=[])
    info = dict(components=1200, directly_linked=1108, without_direct=92, upstream_candidates=91)
    return dict(ide_version='0.5.34', upstream_commit='b' * 40,
                platforms={'macos-native': dict(info, additional=[row]),
                           'linux-native': dict(info, additional=[application])})


def test_render_matches_hashes_summary_scope_and_filters():
    report = sample()
    result = render(report)
    assert type(result) is bytes and result == render(report)
    page = result.decode()
    assert 'default-src \'none\'' in page and 'https://' not in page
    for tag in ('script', 'style'):
        body, = re.findall(fr'<{tag}>(.*?)</{tag}>', page, re.S)
        token = b64encode(sha256(body.encode()).digest()).decode()
        assert f"{tag}-src 'sha256-{token}'" in page
    assert re.findall(r'href="([^"]*)"', page) == ['builtin.html', LINK]
    assert '일치하지 않는 파일' not in page
    assert page.count('직접 연결 1,108건') == 2
    assert page.count('직접 연결 없음 92건 중 상위 고지 대조 91건') == 2
    assert '고지 후보 없음 <b>0건' in page and '고지 후보 없음 <b>1건' in page
    assert '설치 6 · 일치 3 · 원본에 없음 1 · 내용 다름 1 · 미대조 1' in page
    assert '상용 배포 검토 중' in page
    assert 'data-platform="macos-native" data-review="conflict changed missing unchecked"' in page
    assert 'data-platform="linux-native" data-review="unchecked absent product"' in page
    assert 'aria-atomic="true"' in page and 'role="search"' in page
    for key in ('query', 'platform', 'review', 'reset'):
        assert f'id="{key}"' in page


def test_differing_files_are_escaped_text_and_builtin_link_is_fixed():
    report = sample()
    report['builtin'] = 'https://example.invalid/file'
    report['platforms']['macos-native']['additional'][0]['differences'] = [
        'src/파일 이름.ts', 'test/<a href="unsafe">.js']
    page = render(report).decode()
    assert '일치하지 않는 파일' in page and '<code>src/파일 이름.ts</code>' in page
    assert 'test/&lt;a href=&quot;unsafe&quot;&gt;.js' in page
    assert re.findall(r'href="([^"]*)"', page) == ['builtin.html', LINK]


def test_untrusted_manifest_fields_are_text_and_declarations_agree():
    value = '<script>alert("bad")</script>'
    report = sample(path=value)
    row = report['platforms']['macos-native']['additional'][0]
    row.update(name=value, version=value, ref=value, owner=value, lockfile=value,
               owner_declaration='MIT', declarations=['MIT', value])
    page = render(report).decode()
    assert value not in page and page.count('&lt;script&gt;') == 7
    assert 'data-review="conflict' not in page
    assert 'innerHTML' not in page


@pytest.mark.parametrize('file', ['../' + LINK, LINK + '?q=x', LINK + '#x', LINK + '\n',
                                  '/etc/example', 'https://example.invalid/' + LINK, 'javascript:void(0)',
                                  'notices/' + 'a' * 64 + '.txt'])
def test_notice_must_be_a_hash_matched_offline_path(file):
    with pytest.raises(ValueError, match='SHA-256'):
        render(sample(file=file))


def test_hash_field_cannot_create_an_arbitrary_link():
    with pytest.raises(ValueError, match='SHA-256'):
        render(sample(sha256='../untrusted', file='notices/../untrusted.txt'))


@pytest.mark.parametrize('bad', ['<img>', -1, 0.5, False])
def test_counts_cannot_inject_markup(bad):
    report = sample()
    report['platforms']['macos-native']['additional'][0]['matched'] = bad
    with pytest.raises(ValueError, match='구성요소'):
        render(report)
