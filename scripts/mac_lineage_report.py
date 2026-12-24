"""Create an offline review of nine open items in the pinned full Mac Python trials."""
from __future__ import annotations

import argparse
from base64 import b64encode
from hashlib import sha256
from html import escape
import json
import os
from pathlib import Path
import re
import sys
from urllib.parse import urlsplit
from zipfile import BadZipFile

if __package__:
    from . import check_mac_trial_recheck as tool, mac_babel_lineage as babel, mac_lab_lineage as classroom
    from .installation_review import kit
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    try:
        import check_mac_trial_recheck as tool
        import mac_babel_lineage as babel
        import mac_lab_lineage as classroom
        from installation_review import kit
    finally:
        sys.path.pop(0)


VERSIONS = {125: "babel-packages", 256: "Stackframe", 260: "musl", 261: "LLVM compiler-rt"}
NOTICES = {65: "client-only", 134: "client-only", 221: "server-only", 239: "unistore", 253: "fontkit"}
EMPTY = sha256(b"").hexdigest()
FILES = {
    "client-only": {"package.json": "4d6342705767832f299b9a59c28e4275bcf02db19472732f93f67d979441df8f",
                    "index.js": EMPTY, "error.js": "7d211552731db17e1ff8635eea0970ef57ecc91b04b95536b9fa5abbfafaec26"},
    "server-only": {"package.json": "e4b0cc01e2e0349c51c694fa97d8a642eb8322521ca1444b20bd1842594b4339",
                    "empty.js": EMPTY, "index.js": "2c4720b71eb03e5f75a83d43e6fd83c0446aa172a58a4d6ffbd74ecad72ba7b5"},
    "unistore": {"package.json": "e87b50fb2eb256e59fa61d95ff0fb4e93529edcbc261eafca05d8b78abd8d612",
                 "unistore.js": "07778c2ade6946d68cf6ea692ee2fef915cb8c18019ef2158507e32fbf2d2a1c"},
    "fontkit": {"index.js": "46d99b59b83287d148de5655cbaab3408e46d05a8b636db5f5fc65cd1c0caf4f"},
}
MISSING = "해당 버전의 저작권 표기와 고지 원문을 배포처에 요청하세요."
TOOLCHAIN = "실제 링크한 라이브러리의 수정 이력과 빌드 명세를 확인하세요."
ACTIONS = {
    125: "Next.js 제작자에게 번들 식별자와 하위 의존성 명세를 요청하세요.",
    256: "Pyodide 이식본의 변경 이력과 독립 버전 부여 여부를 확인하세요.",
    260: TOOLCHAIN, 261: TOOLCHAIN, 65: MISSING, 134: MISSING, 221: MISSING,
    239: "해당 버전 배포 당시의 고지문을 요청하세요. 생성 서식의 연도와 저작자를 추정하지 마세요.",
    253: "나중에 추가된 고지문이 2.0.2와 제3자 코드에 적용되는 범위를 확인하세요.",
}
HOSTS = {"raw.githubusercontent.com", "api.github.com", "github.com", "registry.npmjs.org",
         "chromium.googlesource.com"}


def _check(ok):
    if not ok:
        raise ValueError("Mac 전체 설치본과 같은 버전의 구성 명세 보완본을 확인하세요. 지원 버전은 "
                         + ", ".join(babel.RELEASES) + "입니다.")


def _notice_evidence(web, catalog, number):
    name = NOTICES[number]
    row = catalog["components"][number - 1]
    info = catalog["supplement"]["notice_references"]
    entry, = [e for e in (*info["entries"], *info["unlinked"]) if e["catalog_row"] == number]
    _check(entry["review_required"] is True and entry["name"] == row["name"] == name
           and entry["version"] == row["version"] and row["license"] == "MIT")
    base = web / ("node_modules" if number == 65 else "node_modules/next/dist/compiled")
    folder = kit.regular_path(base / ("@next/font/dist/fontkit" if number == 253 else name))
    _check(folder.is_dir() and {p.name for p in folder.iterdir()} == FILES[name].keys())
    for filename, pin in FILES[name].items():
        _check(tool.digest(kit._read(folder / filename, 1 << 20)) == pin)
    return dict(summary=row["evidence"]["note"], references=row["evidence"]["sources"],
                files=FILES[name], declaration=row["license"], scope=row["evidence"]["scope"],
                evidence_file=entry.get("file"), evidence_file_sha256=info["files"].get(entry.get("file")))


def _assemble(root, docs, stats):
    release = stats["release"]
    _check(release in babel.RELEASES and stats["review_items"] == 9 and stats["unknown_versions"] == 4
           and stats["production_approved"] is False and stats["license_review_complete"] is False)
    filename = f"Autograde-review-{release}-supplement.json"
    _check(filename in docs and tool.digest(docs[tool.CATALOG]) == stats["catalog_sha256"])
    catalog, review = (json.loads(docs[key]) for key in (tool.CATALOG, filename))
    _check(review["release"] == catalog["release"] == release and review["catalog_sha256"] == stats["catalog_sha256"])
    expected = {**VERSIONS, **NOTICES}
    rows = {r["catalog_row"]: r for r in review["items"]}
    _check(len(review["items"]) == len(expected) and rows.keys() == expected.keys())
    web = root / tool.versions.ROOT
    lab = classroom.inspect_lab(kit._read(root / classroom.lab.LAB, 8 << 20))
    bundle = babel.inspect_babel(web, catalog)
    items = []
    for number, name in expected.items():
        row, source = rows[number], catalog["components"][number - 1]
        version = number in VERSIONS
        reason = "version_unknown" if version else ("declaration_only" if number in (239, 253) else "notice_missing")
        _check(row["name"] == name == source["name"] and row["source"] == source["source"]
               and row["reasons"] == [reason] and (not source["version"]) == version)
        evidence = (bundle if number == 125 else lab[name]) if version else _notice_evidence(web, catalog, number)
        items.append(dict(**row, version=source["version"] or None, review_required=True,
                          action=ACTIONS[number], evidence=evidence))
    return dict(schema="autograde.mac-lineage-review.v1", release=release, evaluation_only=True,
                production_approved=False, license_review_complete=False, components=stats["components"],
                unknown_versions=4, notice_reviews=5, catalog_sha256=stats["catalog_sha256"],
                sbom_sha256=stats["sbom_sha256"], original_sbom_sha256=stats["original_sbom_sha256"],
                original_catalog_sha256=catalog["supplement"]["catalog_sha256"], items=items)


def _link(ref):
    url = ref["url"]
    parts = urlsplit(url)
    _check(parts.scheme == "https" and parts.netloc in HOSTS and url.isascii() and "\\" not in url
           and all(32 < ord(c) < 127 for c in url) and re.fullmatch("[a-f0-9]{64}", ref["sha256"]))
    label = ref.get("name") or parts.path.rsplit("/", 1)[-1]
    if "version" in ref:
        label += " " + ref["version"]
    return (f'<li><a href="{escape(url)}" target="_blank" rel="noopener noreferrer">{escape(label)}</a>'
            f' <small>{escape(parts.netloc)}</small><code>{ref["sha256"]}</code></li>')


def _entry(item):
    number, evidence = item["catalog_row"], item["evidence"]
    layer = "웹 설치본" if number == 65 else "학생 실습실" if number > 253 else "Next.js 내장"
    tag = {"version_unknown": "버전 미확인", "notice_missing": "고지 원문 미확인",
           "declaration_only": "선언만 확인"}[item["reasons"][0]]
    title = escape(item["name"] + (" " + item["version"] if item["version"] else ""))
    links = [*evidence["references"], *evidence.get("direct_dependencies", [])]
    facts = "".join(_link(ref) for ref in links)
    return f"""<article id="item-{number}">
<div class="row"><h3>{title}</h3><span>{layer} · 목록 {number} · {tag}</span></div>
<p>{escape(evidence["summary"])}</p>
<p class="action"><strong>확인할 일</strong>　{escape(item["action"])}</p>
<details><summary>설치 위치와 출처 {len(links)}건</summary><code>{escape(item["source"])}</code>
<ol>{facts}</ol></details></article>"""


CSS = """
*{box-sizing:border-box}
html{color-scheme:light dark;--bg:#fff;--ink:#14283a;--sub:#44596a;--line:#ccd8dc;--accent:#006655;--soft:#eaf7f3;--warn:#904308}
@media screen and (prefers-color-scheme:dark){
html{--bg:#0f1d28;--ink:#edf5fa;--sub:#bdd0dc;--line:#354b5a;--accent:#79e6cf;--soft:#143831;--warn:#ffd295}}
body{margin:auto;padding:0 clamp(16px,5vw,44px) 36px;max-width:940px;background:var(--bg);color:var(--ink);
font:16px/1.6 system-ui,sans-serif;word-break:keep-all;overflow-wrap:anywhere}
.row,header,nav{display:flex;justify-content:space-between;align-items:baseline;flex-wrap:wrap;gap:4px 16px}
header{padding:20px 0;border-bottom:1px solid var(--line)}header span{color:var(--warn);font-weight:650}
nav{justify-content:start;padding:15px 18px;background:var(--soft);gap:12px 30px;margin-top:18px}
h1,h2,h3{line-height:1.3;letter-spacing:-.025em;margin:0}
h1{margin:26px 0 10px;font-size:clamp(1.65rem,5vw,2.25rem)}
h2{font-size:1.32rem;border-bottom:2px solid var(--accent);margin:32px 0 0;padding-bottom:10px}
h3{font-size:1.1rem}p{margin:6px 0}article{padding:18px 0 9px;border-bottom:1px solid var(--line)}
article:last-of-type{border:0}.row span,small,footer,.muted{color:var(--sub);font-size:.91rem}
strong,summary,a{color:var(--accent)}a{text-underline-offset:4px}nav a{font-weight:650}
summary{min-height:38px;padding:6px 0;font-weight:600;cursor:pointer;font-size:.92rem}
:focus-visible{outline:3px solid var(--accent);outline-offset:3px}
code{display:block;white-space:normal;word-break:break-all;font:.85rem/1.5 ui-monospace,monospace;color:var(--sub)}
ol{padding-left:1.7em}li{margin:12px 0}footer{padding-top:12px;border-top:1px solid var(--line)}
@page{size:A4;margin:16mm}
@media print{body{padding:0;font:10.5pt/1.42 system-ui,sans-serif}h1{font-size:19pt;margin-top:13px}
header,article{padding:10px 0}h2{margin-top:15px}h3{font-size:12pt}nav,details,.online{display:none}
#notices{break-before:page}article,footer{break-inside:avoid}html{color-scheme:light}}
"""


def _render(info, digest):
    release = info["release"]
    _check(release in babel.RELEASES)

    def entries(section):
        return "".join(_entry(r) for r in info["items"] if r["catalog_row"] in section)

    style_hash = b64encode(sha256(CSS.encode()).digest()).decode()
    return f"""<!doctype html>
<html lang="ko"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; base-uri 'none'; form-action 'none'; style-src 'sha256-{style_hash}'">
<meta name="referrer" content="no-referrer">
<title>구성요소 검토 · Autograde Python Mac {release}</title><style>{CSS}</style></head>
<body><header><strong>Autograde Python　Mac {release}</strong><span>기관 검토용 · 배포 승인 전</span></header>
<main><h1>배포 전에 확인할 구성요소 9건</h1>
<p>Mac 시연 앱 전체 설치본과 같은 버전의 구성 명세 보완본을 대조했습니다. 보완본에 기록된 구성요소 {info["components"]}건 중
아래 9건에 대해 공급자의 자료와 담당자의 검토가 더 필요합니다.</p>
<nav aria-label="검토 항목"><a href="#versions">버전 미확인 4건</a>
<a href="#notices">고지 검토 5건</a><a href="evidence.json" download>근거 자료 저장 (JSON)</a></nav>
<p class="muted online">이 문서는 오프라인에서 읽을 수 있습니다. 출처를 선택하면 외부 사이트가 열리거나 원본 압축 파일이 내려옵니다.</p>
<section id="versions"><h2>01　버전 미확인 4건</h2>
<p class="muted">참고한 소스와 빌드 도구의 버전은 설치된 구성요소의 독립 버전으로 기록하지 않았습니다.</p>
{entries(VERSIONS)}</section>
<section id="notices"><h2>02　고지 검토 5건</h2>
<p class="muted">설치 위치별로 집계했습니다. client-only는 웹 설치본과 Next.js 안에 같은 파일이 각각 들어 있습니다.</p>
{entries(NOTICES)}</section></main>
<footer>검토 범위는 Mac {release}의 구성 명세와 해당 파일입니다. 다른 운영체제, 기관 서버, 전체 하위 의존성은 별도 검토가 필요합니다.
<p>근거 자료 파일의 SHA-256</p><code>{digest}</code></footer></body></html>"""


def build(installed, supplement, output):
    root, folder, target = map(kit.regular_path, (installed, supplement, output))
    _check(root.is_dir() and folder.is_dir() and target.parent.is_dir() and not target.exists()
           and not target.is_relative_to(root) and not target.is_relative_to(folder))
    docs, stats = tool.build(root)
    tool.deliver(docs, root, folder, True)
    info = _assemble(root, docs, stats)
    payload = json.dumps(info, sort_keys=True, ensure_ascii=False, indent=2, allow_nan=False).encode() + b"\n"
    digest = tool.digest(payload)
    files = {"evidence.json": payload, "START.html": _render(info, digest).encode()}
    tool.deliver(files, root, target, False)
    return {name: tool.digest(data) for name, data in files.items()}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ("installed", "supplement", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    args = parser.parse_args()
    os.umask(0o077)
    try:
        print(json.dumps(build(args.installed, args.supplement, args.output), sort_keys=True))
    except (OSError, ValueError, KeyError, RuntimeError, BadZipFile) as exc:
        parser.error(str(exc))
