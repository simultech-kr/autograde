"""Generate a self-contained, offline notice reader for the slim Mac preview."""
from __future__ import annotations

from base64 import b64encode
from collections import Counter
from hashlib import sha256
from html import escape
import json
from pathlib import Path, PurePosixPath
import re

GROUPS = {
    "mac-web": "웹 포털",
    "mac-web-nested": "웹 내장 모듈",
    "mac-browser": "브라우저 실습",
    "mac-native": "Mac 실행 환경",
    "mac-python": "Python 환경",
    "mac-grader": "채점 환경",
}
SCOPES = {"kept": "웹 경로 유지", "removed": "웹 경로 제외", "other": "기타 구성품"}

_STYLE = """
:root{color-scheme:light dark;--bg:#f6f8fb;--fg:#162a40;--dim:#476079;--line:#cbd6e1;
--card:#fff;--brand:#065f66;--tint:#def4ee;--warn:#904300;--warm:#fff0d9}
@media(prefers-color-scheme:dark){:root{--bg:#111922;--fg:#e6edf7;--dim:#aec1d6;--line:#3e5266;
--card:#192634;--brand:#81e3d2;--tint:#123f41;--warn:#ffce8d;--warm:#4c331a}}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--fg);font:16px/1.6 system-ui,sans-serif;overflow-wrap:anywhere}
main{max-width:1040px;margin:auto;padding:36px clamp(14px,4vw,44px)}
h1{font-size:clamp(26px,5vw,38px);letter-spacing:-.045em;margin:6px 0}
small, p, label, output, .path{color:var(--dim);font-size:14px}p{margin:8px 0 16px}
b, a{color:var(--brand)}a{text-underline-offset:3px}
nav{display:grid;grid-template-columns:2fr 1fr 1fr 1fr;gap:12px;margin:20px 0 8px}
input,select{font:inherit;color:var(--fg);border:1px solid var(--line);padding:10px;border-radius:9px;
background:var(--card);width:100%;height:46px;display:block;margin-top:4px}
:focus-visible{outline:3px solid var(--brand);outline-offset:3px}
details{background:var(--card);border:1px solid var(--line);border-radius:12px;margin:9px 0}
details[open]{border-color:var(--brand)}summary{cursor:pointer;padding:14px 18px}
summary::marker{color:var(--brand)}strong{font-size:17px}small{display:block;margin:3px 0 0 19px}
em{font:600 13px/2 system-ui,sans-serif;float:right;background:var(--tint);color:var(--brand);
border-radius:6px;padding:0 8px}.warn{color:var(--warn);background:var(--warm)}
section{padding:0 18px 16px}code{font-size:13px;color:var(--dim)}
pre{font:13px/1.7 ui-monospace,monospace;white-space:pre-wrap;overflow-wrap:anywhere;
background:var(--bg);padding:14px;border-radius:6px}
article{display:none}article:target{display:block}
@media(max-width:700px){nav{grid-template-columns:1fr 1fr}label{min-width:0}
em{float:none;display:table;margin:0 0 4px 19px}summary{padding:12px}small{margin-left:0}}
@media(max-width:380px){nav{grid-template-columns:1fr}}
"""
_SCRIPT = """
'use strict';
const byId = id => document.getElementById(id);
const items = [...document.querySelectorAll('details')];
for (const row of items) {
  row.addEventListener('toggle', () => {
    const box = row.querySelector('section');
    if (!row.open) { box.querySelectorAll('pre').forEach(el => el.remove()); return; }
    if (box.querySelector('pre')) return;
    for (const a of box.querySelectorAll('a')) {
      a.hidden = true;
      box.append(byId(a.hash.slice(1)).querySelector('pre').cloneNode(true));
    }
  });
}
function filter() {
  let n = 0;
  const q = byId('q').value.trim().toLowerCase();
  for (const row of items) {
    row.hidden = !row.dataset.key.includes(q) ||
      ['scope','state','group'].some(k => byId(k).value && byId(k).value !== row.dataset[k]);
    if (!row.hidden) n++;
  }
  byId('count').textContent = n ? n+'개 표시 · 항목을 펼치면 원문을 확인할 수 있습니다.' : '일치하는 항목이 없습니다. 검색어나 필터를 변경하세요.';
}
byId('filters').hidden = false;
byId('filters').addEventListener('input', filter);
filter();
"""


def _folder(value: str) -> str:
    path = PurePosixPath(value)
    if not value or str(path) != value or path.is_absolute() or '..' in path.parts or '\\' in value:
        raise ValueError("Invalid module path")
    return str(path.parent) + "/"


def _owners(rows: list[dict], kept: set[str]) -> Counter:
    counts = Counter()
    prefixes = {}
    for row in rows:
        if row['group'] in ('mac-web', 'mac-web-nested'):
            _, separator, rel = row['origin'].partition('/node_modules/')
            if not separator:
                raise ValueError("Missing web module origin")
            prefix = _folder(rel)
            if prefix in prefixes:
                raise ValueError("Ambiguous web module folder")
            prefixes[prefix] = row['id']
    ordered = sorted(prefixes, key=len, reverse=True)
    for path in kept:
        _folder(path)
        for folder in ordered:
            if path.startswith(folder):
                counts[prefixes[folder]] += 1
                break
    return counts


def _choice(key: str, title: str, options: dict[str, str]) -> str:
    parts = ''.join(f'<option value="{value}">{escape(text)}</option>' for value, text in options.items())
    return f'<label>{title}<select id="{key}"><option value="">전체</option>{parts}</select></label>'


def render(review: Path, kept: set[str]) -> bytes:
    """Read an already verified 1.12 delivery review. Never infer absence of embedded code."""
    data = json.loads((review / "review.json").read_bytes())
    if data['mac_version'] != '1.12.0' or data['schema'] != 'autograde.bicycle-review.v1':
        raise ValueError("Expected the Mac 1.12 review")
    rows = [r for r in data['components'] if 'mac-app' in r['targets']]
    if not rows:
        raise ValueError("No Mac review entries")
    counts = _owners(rows, kept)
    texts, cards = {}, []
    states = {"missing": "원문 미확인", "review": "추가 검토", "text": "원문 수록"}
    totals = Counter()
    for row in sorted(rows, key=lambda r: (r['name'].casefold(), r['origin'])):
        group, key = row['group'], row['id']
        scope = ('kept' if counts[key] else 'removed') if group.startswith('mac-web') else 'other'
        state = 'missing' if not row['notices'] else 'review' if row['flags'] else 'text'
        totals[scope] += 1
        totals[state] += 1
        refs = []
        for n, rel in enumerate(row['notices'], start=1):
            m = re.fullmatch(r'notices/([a-f0-9]{64})[.]txt', rel)
            if not m:
                raise ValueError("Unexpected notice path")
            pin = m[1]
            if pin not in texts:
                path = review / rel
                raw = path.read_bytes()
                if path.is_symlink() or not raw.strip() or sha256(raw).hexdigest() != pin:
                    raise ValueError("Notice file differs from inventory")
                texts[pin] = escape(raw.decode('utf-8'), quote=False)
            refs.append(f'<a href="#t{pin}">원문 {n}</a> ')
        name = escape(row['name'])
        version = escape(row['version'] or '버전 미확인')
        origin = escape(row['origin'])
        declared = escape(row['declared'] or '표기 미확인')
        status = SCOPES[scope] + (f' {counts[key]}개 파일' if scope == 'kept' else '')
        query = escape(' '.join(row[k] for k in ('id','name','version','origin','declared')).lower())
        note = ' · '.join(escape(msg) for msg in row['issues'])
        if state == 'missing':
            note = '해당 버전의 고지 원문을 확인하지 못했습니다. 표기된 라이선스만으로 검토를 마칠 수 없습니다.'
        badge = '' if state == 'text' else ' class="warn"'
        cards.append(f"""<details data-group="{group}" data-key="{query}" data-scope="{scope}" data-state="{state}">
<summary><em{badge}>{states[state]}</em><strong>{name}</strong> {version}
<small>{GROUPS[group]} · {status} · {declared}</small></summary>
<section><code>{escape(key)} · {origin}</code><p>{note}</p>{''.join(refs)}</section></details>""")
    articles = ''.join(f'<article id="t{pin}"><a href="#top">목록으로</a><pre><span>{s}</span></pre></article>'
                       for pin, s in texts.items())
    pin = b64encode(sha256(_SCRIPT.encode()).digest()).decode()
    return f"""<!doctype html><html lang="ko"><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'sha256-{pin}'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>오픈소스 고지 · Autograde Python</title><style>{_STYLE}[hidden]{{display:none!important}}</style>
<main id="top"><b>Autograde Python · Mac 1.13.0</b><h1>오픈소스 고지</h1>
<p>Mac 1.12 검토 목록 {len(rows)}건을 기준으로 고지 원문을 보존했습니다. 같은 구성품도 설치 위치에 따라 여러 번 표시됩니다.
1.13의 웹 모듈 폴더를 대조해 {totals['kept']}건은 경로 유지, {totals['removed']}건은 경로 제외로 표시했습니다.
하위 모듈 파일은 가장 가까운 모듈에만 집계합니다. 다른 파일 안에 포함된 코드까지 판정하지 않습니다.</p>
<p><b>검토 중</b> · 원문 미확인 {totals['missing']}건이 있습니다. 이 목록은 전체 구성품이나 재배포 승인을 보증하지 않습니다.</p>
<nav id="filters" aria-label="고지 검색" hidden><label>구성품 검색<input id="q" type="search" placeholder="이름, 버전, 경로, 라이선스"></label>
{_choice('scope','웹 경로',SCOPES)}{_choice('state','고지 상태',states)}{_choice('group','구성 유형',GROUPS)}</nav>
<output id="count" aria-live="polite"></output>{''.join(cards)}{articles}</main><script>{_SCRIPT}</script></html>""".encode()
