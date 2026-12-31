"""Version-specific installation desk assets, reusing the reviewed ZIP writer and layout."""
from hashlib import sha256
import json
import re

from scripts import build_portal_desk as original
from scripts.build_gradebook_delivery import _private
from scripts.build_web_maintenance import replace_once
from scripts.field_review import desk_site
from scripts.qa_files import _read, _require

ERROR = "설치 도우미의 버전, 인수·중단·현장 점검 도구와 출력 경로를 확인하세요."
TEMPLATES = {
    "start.html": "868cd2a4d831c928e82231808421b059979d56407555a24115bc1bcee2dd69fd",
    "start.py": "6373b7038a14eb56c3961f0d047130b6ec43310e2368b5070cb8c02d0dd14325",
    "desk.css": "d2826ebf5482b18efe4d0c6693c291d0bdb44d2b00753e38e8215df17a717782",
    "desk.js": "3c59476ca0ed5e2b54d6423c4b61762d48277bf723abc27fe6d33078151ebb18",
}


def _config(before, after, manifests, counts):
    editions = {"standard", "google"}
    _require(before != after and set(manifests) == {before, after} and set(counts) == editions, ERROR)
    installed = {}
    for version, rows in manifests.items():
        _require(re.fullmatch("[0-9a-f]{12}", version) and rows.keys() == editions, ERROR)
        for edition, pin in rows.items():
            _require(re.fullmatch("[0-9a-f]{64}", pin) and pin[:16] not in installed, ERROR)
            installed[pin[:16]] = dict(edition=edition, version=version)
    _require(all(type(n) is int and n > 0 for n in counts.values()), ERROR)
    return dict(to=after, installed=installed, counts=counts)


def _javascript(body, guard, before, config):
    guard = replace_once(guard, "@RELEASE@", json.dumps(config, sort_keys=True))
    body = replace_once(body, "  function configure() {", guard + "\n  function configure() {\n"
                        "    const eligible = matchInstallation();")
    body = replace_once(body, "const ready = !!key && !!os;", "const ready = !!key && !!os && eligible;")
    body = replace_once(body, '    $("manifest").hidden = !receive || !key;',
                        '    $("manifest").hidden = !receive || !key || !eligible;')
    body = replace_once(body, '    $("hint").textContent =',
        '    if (!eligible) $("prompt").textContent = $("matched").textContent;\n'
        '    $("prepare").hidden = !eligible;\n'
        '    $("after").hidden = !eligible;\n'
        '    $("hint").textContent =')
    body = replace_once(body, '    $("notice").textContent = job.notice;',
        '    $("notice").textContent = job.notice + (os === "ubuntu" ? '
        '" Ubuntu는 인수 자료 준비만 검증했습니다. 설치와 갱신은 시험 장비에서만 진행하세요." : "");')
    body = replace_once(body, '(key === "standard" ? "499" : "500")', 'release.counts[key]')
    body = replace_once(body, "현장 점검 도구 2판", "현장 점검과 수업 확인")
    body = replace_once(body, "두 좌석 교대와 수업 준비", "두 좌석 교대, 보고서 작성과 코드 접수, 점검 이력")
    body = replace_once(body, "abc69d6ee0b9 → e0d6c0c18db4", before + " → " + config["to"])
    return replace_once(body, "Autograde-Portal-Maintenance-" + original.VERSION,
                        "Autograde-Portal-Maintenance-" + config["to"])


def bind(*, before, after, manifests, counts, packages, site_page):
    """Give each edition pair private template bindings without changing the older release."""
    config = _config(before, after, manifests, counts)
    engine = _private(original, "fc13c7a349289d6e95030541ebbda04972b281dc64002c1b11c0a405171ebf5e")
    site = _private(desk_site, "0badc6beb5788d4178b5f9b423e687d8804c6ff1bbd0e7a7fc1910ffeb9c7bc1")
    _require(packages.keys() == original.KITS.keys() and all(
        folder.endswith("-" + after) and re.fullmatch("[0-9a-f]{64}", pin)
        for folder, pin, _ in packages.values()), ERROR)
    engine.VERSION = after
    engine.FOLDER = "Autograde-Portal-Desk-" + after
    engine.KITS = dict(packages)
    engine.ERROR = site.ERROR = ERROR
    site.PIN = site_page
    engine.adapt = site.adapt

    def template(path, limit):
        # Only adapt templates. Re-read generated files verbatim when verifying a ZIP.
        raw = _read(path, limit)
        if path.parent != engine.ASSETS or path.name not in TEMPLATES:
            return raw
        _require(sha256(raw).hexdigest() == TEMPLATES[path.name], ERROR)
        body = raw.decode()
        if path.name == "start.py":
            return replace_once(body, original.VERSION, after).encode()
        extra = _read(path.with_name("identify" + path.suffix), 8192).decode()
        if path.name == "start.html":
            end = '      </section>\n      <section class="panel" id="prepare">'
            body = replace_once(body, "지문과 경로는 터미널에만 입력하세요.",
                                "도구·발행자 지문과 경로는 터미널에만 입력하세요.")
            body = replace_once(body, end, extra + end)
        elif path.name == "desk.css":
            body += "\n" + extra
        else:
            body = _javascript(body, extra, before, config)
        result = body.encode()
        _require(len(result) <= limit, ERROR)
        return result

    engine._read = template
    return engine
