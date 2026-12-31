"""Mac 1.13 notice reader keeps historical source material separate from current paths."""
from __future__ import annotations

from base64 import b64encode
from hashlib import sha256
from html.parser import HTMLParser
import json
from pathlib import Path

import pytest

from scripts.bicycle_notice_page import render


class Reader(HTMLParser):
    def __init__(self, result):
        super().__init__()
        self.rows = []
        self.articles = []
        self.script = ''
        self.policy = ''
        self.in_script = False
        self.feed(result.decode())
        self.close()

    def handle_starttag(self, tag, attrs):
        item = dict(attrs)
        if tag == "details":
            self.rows.append(item)
        if tag == "article":
            self.articles.append(item["id"])
        if tag == "script":
            self.in_script = True
        if tag == "meta" and 'http-equiv' in item:
            self.policy = item["content"]
        assert 'src' not in item and item.get("href", "#").startswith('#')

    def handle_endtag(self, tag):
        if tag == "script":
            self.in_script = False

    def handle_data(self, data):
        if self.in_script:
            self.script += data


@pytest.fixture
def dossier(tmp_path: Path):
    raw = b'Copyright A & B \n</span></pre><script>alert(1)</script>'
    ref = 'notices/' + sha256(raw).hexdigest() + '.txt'
    (tmp_path / 'notices').mkdir()
    (tmp_path / ref).write_bytes(raw)

    def entry(key, path, nested=False, missing=False):
        return dict(id=key, name=key, version='1.2.3', declared='MIT', origin='Room/source/web/node_modules/' + path,
                    group='mac-web-nested' if nested else 'mac-web', targets=['mac-app'], issues=[],
                    flags=['notice'] if missing else [], notices=[] if missing else [ref])

    rows = [
        entry('next', 'next/package.json'), entry('client-only', 'client-only/package.json', missing=True),
        entry('child-client-only', 'next/dist/compiled/client-only/package.json', True, True),
        entry('child-server-only', 'next/dist/compiled/server-only/package.json', True, True),
        entry('child-font', 'next/dist/compiled/@next/font/package.json', True, True),
        entry('child-unistore', 'next/dist/compiled/unistore/package.json', True, True),
        entry('path', 'path/package.json'), entry('path-more', 'path-more/package.json'),
        entry('semver', 'next/dist/compiled/semver/index.js', True),
        dict(entry('browser', 'test'), origin='Practice.html', group='mac-browser', flags=['review']),
        dict(entry('institution', 'absent'), targets=['standard/ubuntu-amd64'])]
    data = dict(mac_version='1.12.0', schema='autograde.bicycle-review.v1', components=rows)
    (tmp_path / 'review.json').write_text(json.dumps(data))
    return tmp_path


def test_runtime_folder_count_and_missing_notices(dossier):
    result = render(dossier, {'client-only/index.js', 'next/dist/compiled/semver/index.js', 'path-more/license'})
    parsed = Reader(result)
    groups = {r['data-key'].split()[0]:r['data-scope'] for r in parsed.rows}
    assert groups == {'next':'removed', 'path':'removed', 'path-more':'kept', 'browser':'other', 'client-only':'kept',
                      'child-client-only':'removed', 'child-server-only':'removed', 'child-font':'removed',
                      'child-unistore':'removed', 'semver':'kept'}
    assert len(parsed.articles) == 1
    assert sum(r['data-state'] == 'missing' for r in parsed.rows) == 5
    assert [r['data-key'].split()[0] for r in parsed.rows
            if r['data-scope'] == 'kept' and r['data-state'] == 'missing'] == ['client-only']
    assert b'institution' not in result


def test_offline_policy_and_text_escaping(dossier):
    result = render(dossier, set())
    parsed = Reader(result)
    assert b'&lt;script&gt;alert(1)&lt;/script&gt;' in result and result.count(b'<script>') == 1
    assert b'Copyright A &amp; B' in result
    assert "default-src 'none'" in parsed.policy
    assert 'sha256-' + b64encode(sha256(parsed.script.encode()).digest()).decode() in parsed.policy
    assert render(dossier, set()) == result


@pytest.mark.parametrize('bad', ['/', '../outside/file.js', 'next/../s/index', 'next//index', 'next\\index'])
def test_reject_bad_module_path(dossier, bad):
    with pytest.raises(ValueError):
        render(dossier, {bad})


def test_changed_notice_or_parent(dossier):
    next((dossier / 'notices').glob('*.txt')).write_bytes(b'changed')
    with pytest.raises(ValueError, match="differs"):
        render(dossier, set())
    (dossier / 'review.json').write_text('{"mac_version":"1.13.0"}')
    with pytest.raises(ValueError, match="1.12"):
        render(dossier, set())
