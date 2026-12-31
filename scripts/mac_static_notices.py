"""Offline notice entry point for pinned Mac static classroom candidates."""
from base64 import b64encode
from hashlib import sha256
from html import escape
import json
from pathlib import Path

ORIGINAL_SHA256 = "6595b2e529d23fbe4f859ac710f2d7c6204981b6d435f055acbc9454281c6e34"
INVENTORY_SHA256 = "fcc18c91fa053b65c4a1338155f25c3341314cd28915ce85813e3dea4dcd1b67"
LIVE_INVENTORY_SHA256 = "a159c96ad3c88b09775f15dbe10a4e31ea4116e3fb2f3ad76b6eb75f4c2d56b5"
SUPPLEMENT = Path(__file__).resolve().parents[1] / "src/autograde/workshops/faculty/studio_notices.json"
SUPPLEMENT_SHA256 = "e21a0edd2a59c036d092af3c136c38dc2999345fabb1ff0e41a1ef5ba004b6de"
EXTRAS = ("bzip2", "hacl", "karamel", "cpython-blake2", "blake2")
PACKAGES = {"react": "19.3.0", "react-dom": "19.3.0", "scheduler": "0.28.0"}

CSS = """*{box-sizing:border-box}
html{color-scheme:light dark;--fg:#173346;--bg:#fff;--sub:#445d69;--line:#cbd9df;--soft:#edf7f3;--key:#08614f}
@media(prefers-color-scheme:dark){html{--bg:#11232d;--fg:#f4f9fb;--sub:#c5d5da;--line:#3c5560;--soft:#123b37;--key:#8ae6d7}}
body{font:16px/1.6 system-ui,sans-serif;color:var(--fg);background:var(--bg);max-width:860px;margin:auto;padding:20px clamp(14px,4vw,38px);word-break:keep-all;overflow-wrap:anywhere}
header,nav,summary{display:flex;flex-wrap:wrap;gap:4px 16px;align-items:center}
header,summary{justify-content:space-between}header,footer{font-size:.92rem;color:var(--sub)}
h1,h2{line-height:1.35;letter-spacing:-.03em}h1{font-size:clamp(1.8rem,5vw,2.4rem);margin:22px 0 0}
h2{font-size:1.26rem;margin:0}p{margin:6px 0 12px}
section,footer{margin-top:26px}nav,footer{padding:12px 0;border-block:1px solid var(--line)}
a,summary{color:var(--key);font-weight:650;text-underline-offset:4px;padding:8px 0}
summary{list-style:none;display:block;cursor:pointer;padding:14px 0}
summary::before{content:"+ ";font-weight:700}details[open]>summary::before{content:"− "}
summary::-webkit-details-marker{display:none}details{border-bottom:1px solid var(--line)}
a:focus-visible,summary:focus-visible{outline:3px solid var(--key);outline-offset:2px}
pre{white-space:pre-wrap;word-break:normal;overflow-wrap:anywhere;font-size:.87rem;margin:10px 0 14px;padding:16px;background:var(--soft)}
code,small{font-size:.84rem;color:var(--sub);word-break:break-all}
aside{padding:14px;background:var(--soft);border-left:4px solid var(--key)}
@media print{html{color-scheme:light}a,nav{display:none}body{font-size:11pt}}"""


def _digest(data):
    return sha256(data).hexdigest()


def _check(ok):
    if not ok:
        raise ValueError("Mac 정적 포털의 검토 원본과 고지 자료를 확인하세요.")


def inventory_pin(release):
    reviewed = {"10.49.4": INVENTORY_SHA256, "10.49.7": LIVE_INVENTORY_SHA256,
                "10.49.8": "805848d59d98bc0cd05f9acd11c6436012352900dd25e3333255fe1730604d99",
                "10.49.14": "0b61d97eaa0a2537374515ef3a07416937878dd651f551d742550add12dcbd21"}
    _check(release in reviewed)
    return reviewed[release]


def _item(record, data):
    return f"""<details><summary>{escape(record['title'])}</summary>
<p>출처 <small>{escape(record['source'])}</small><br>SHA-256 <code>{record['sha256']}</code></p>
<pre><code>{escape(data.decode('utf-8'))}</code></pre>
<a href="{record['file'].removeprefix('notices/')}">원문 파일 열기</a></details>"""


def _page(report, result):
    style = b64encode(sha256(CSS.encode()).digest()).decode()
    def group(key):
        return "".join(_item(item, result[item["file"]]) for item in report[key])
    return f"""<!doctype html>
<html lang="ko"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; base-uri 'none'; form-action 'none'; style-src 'sha256-{style}'">
<title>오픈소스 고지 · Autograde Mac {report["release"]}</title><style>{CSS}</style></head>
<body id="top"><header><strong>Autograde</strong><span>Mac {report["release"]} · 내부 평가판</span></header>
<main><h1>오픈소스 고지</h1>
<p>정적 포털과 브라우저 Python 실습에 사용한 고지를 확인할 수 있습니다. 항목을 펼치면 원문과 검증값이 표시됩니다.</p>
<nav aria-label="고지 목차"><a href="#portal">정적 포털</a><a href="#python">Python 실습</a><a href="#history">공통 구성요소와 원본</a></nav>
<section id="portal"><h2>정적 포털 · 3개 패키지</h2>
<p>이 Mac에서 교수자·학생 화면을 표시하는 JavaScript에 포함된 패키지입니다. Next.js 서버 없이 실행하며 빌드에 쓴 esbuild는 포함하지 않습니다.</p>
{group("packages")}
<p><a href="static-portal.json">고지와 파일별 검증값</a> · <a href="static-inventory.json">정적 포털 빌드 명세</a></p></section>
<section id="python"><h2>브라우저 Python 실습 · 추가 고지 5건</h2>
<p>브라우저에서 실행하는 Python 자료의 기본 고지에 다음 원문을 추가했습니다. 제목의 버전은 각 원문의 기준입니다. 앱에 내장된 Python 실행기의 버전은 별도로 확인하세요.</p>
{group("supplemental")}</section>
<section id="history"><h2>공통 구성요소와 원본 고지</h2>
<p>이 앱은 10.49.2 경량판의 실행기와 수업 도구를 바탕으로 만들었습니다. 내장 Python과 Nginx, 채점기, 브라우저 실습의 기본 고지는 기존 문서에서 확인하세요.</p>
<aside>기존 문서는 당시 Next.js와 웹 의존성도 포함합니다. 이번 정적 포털의 실행 파일을 확인할 때는 위의 정적 포털 빌드 명세를 사용하세요.</aside>
<p><a href="original-10.49.2.html">10.49.2 원본 고지 열기</a> · <a href="classroom-runtime.json">기존 경량판 웹 명세</a> · <a href="Autograde-Python.cdx.json">기존 전체판 구성 명세</a></p>
<p>이 자료는 정적 포털과 추가 고지의 범위를 기록합니다. 전체 제품의 배포 검토는 진행 중입니다.</p></section>
</main><footer><a href="#top">맨 위로</a> · 문서를 닫으면 실습을 계속할 수 있습니다.</footer></body></html>
""".encode()


def documents(old_start: bytes, inventory: dict, files: dict[str, bytes], *, release="10.49.4") -> dict[str, bytes]:
    """Return additions and the new START page. Keep all other 10.49.2 notices in place."""
    _check(_digest(old_start) == ORIGINAL_SHA256)
    manifest = files.get("inventory.json", b"")
    pin = inventory_pin(release)
    _check(_digest(manifest) == pin and json.loads(manifest) == inventory)
    _check(set(files) == set(inventory["files"]) | {"inventory.json"})
    _check(all(_digest(files[path]) == digest for path, digest in inventory["files"].items()))
    _check(set(inventory["packages"]) == set(PACKAGES))
    raw = SUPPLEMENT.read_bytes()
    _check(_digest(raw) == SUPPLEMENT_SHA256)
    result = {"notices/original-10.49.2.html": old_start, "notices/static-inventory.json": manifest}
    report = dict(schema="autograde.mac-static-notices.v1", release=release,
                  profile="static-classroom", production_approved=False, license_review_complete=False,
                  inventory_sha256=pin, original_notice_sha256=ORIGINAL_SHA256,
                  original_release="10.49.2", supplemental_sha256=SUPPLEMENT_SHA256,
                  files=inventory["files"], packages=[], supplemental=[])

    def add(key, title, text, source, category, **fields):
        name = f"notices/static/{key}.txt"
        result[name] = text
        report[category].append(dict(key=key, title=title, file=name, source=source,
                                     sha256=_digest(text), bytes=len(text), **fields))

    for name, version in PACKAGES.items():
        package = inventory["packages"][name]
        _check(package["version"] == version and package["spdx"] == "MIT")
        add(name, f"{name} {version} · MIT", files[package["license"]],
            f"https://registry.npmjs.org/{name}/-/{name}-{version}.tgz", "packages",
            version=version, spdx="MIT", tree_sha256=package["tree_sha256"])
    for key, item in zip(EXTRAS, json.loads(raw), strict=True):
        add(key, item["title"], item["text"].encode(), item["url"], "supplemental")
    result["notices/static-portal.json"] = (json.dumps(report, ensure_ascii=False, sort_keys=True,
                                                       indent=2) + "\n").encode()
    result["notices/START.html"] = _page(report, result)
    return result
