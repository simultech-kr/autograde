"""Offline rehearsal, account verification and operator help for the .55 classroom kit."""
from html import escape
from pathlib import Path
import re

from scripts import station_one_guide as shared

VERSION = "R10.49.55"
HERE = Path(__file__).resolve().parent / "station_guide55"


def _asset(name):
    return (HERE / name).read_text(encoding="utf-8")


def _replace(template, anchor, content):
    # Stop if the shared guide changes. Never silently ship an older path or omit a check.
    if template.count(anchor) != 1:
        raise ValueError("공통 시험 안내의 구성과 연결 지점을 확인하세요.")
    return template.replace(anchor, content)


def _diagnostics(guidance):
    if not isinstance(guidance, dict) or not guidance:
        raise ValueError("오류별 해결 방법을 지정하세요.")
    rows = []
    for code, message in guidance.items():
        if (not isinstance(code, str) or not re.fullmatch("[a-z][a-z0-9_]{0,63}", code)
                or not isinstance(message, str) or not message.strip() or not message.isprintable()):
            raise ValueError("오류 코드와 해결 방법을 확인하세요.")
        rows.append(f'<details><summary><code>{code}</code></summary><p>{escape(message)}</p></details>')
    return _replace(_asset("help.html"), "__ISSUES__", "\n".join(sorted(rows)))


def render(records, result_pins, guidance) -> bytes:
    """Build one self-contained page. The operator cannot enter or alter shell arguments."""
    entries = shared._catalog(records, version=VERSION)
    if (not isinstance(result_pins, dict) or result_pins.keys() != set(shared.PROFILES)
            or not all(isinstance(pin, str) and re.fullmatch("[0-9a-f]{64}", pin) for pin in result_pins.values())
            or len(set(result_pins.values())) != len(entries)
            or set(result_pins.values()).intersection(shared.RESULT_PINS.values())):
        raise ValueError("이 버전의 설치판과 CPU별 기준 결과 지문을 지정하세요.")
    profiles = {"/".join(k): shared._options(entries[k], version=VERSION, result_pins=result_pins)
                for k in shared.PROFILES}
    page, css, js = shared._templates()
    page = _replace(page, "~/media" + shared.VERSION.split(".")[-1], "~/media" + VERSION.split(".")[-1])
    panel = '</section>\n<section id="action"'
    page = _replace(page, panel,
                    '<div class="local"><button type="button" id="help-open" aria-haspopup="dialog">'
                    '오류 코드별 해결 방법</button></div>\n' + panel)
    page = _replace(page, "</main>", _diagnostics(guidance) + "</main>")
    page = _replace(page, "<h3>확인할 점수</h3>", _asset("checks.html") + "<h3>확인할 점수</h3>")
    # Inspect the very bytes verified by the strict normalized fingerprint, never a second file read.
    js = _replace(js, "return ['pass','기준 결과 일치",
                  "if(!accountChecks(JSON.parse(text),profile))return invalid;\n"
                  " return ['pass','기준 결과 일치 · 로그인 쿠키 분리 · 관리자 이력 복원 · 일반 교수자의 관리자 이력 조회 차단(403)")
    return shared._bundle(profiles, VERSION, page, css + _asset("help.css"), js + _asset("help.js"))
