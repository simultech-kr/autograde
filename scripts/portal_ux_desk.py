"""R10.49.50 offline visit desk. Keep the released .49 scripts byte-exact."""
from datetime import datetime
import json
from pathlib import Path
import re


def _one(page, source, target):
    if page.count(source) != 1:
        raise ValueError("현장 점검 화면의 구성 요소를 확인하세요. " + source[:44])
    return page.replace(source, target)


def render(page: str, sample_times) -> str:
    if ("version: 'R10.49.50'" not in page or "doc.version !== 'R10.49.50'" not in page
            or "R10.49.49" in page):
        raise ValueError("R10.49.50 전용 점검표를 확인하세요.")
    times = tuple(sample_times)
    if len(times) not in (0, 4) or len(set(times)) != len(times):
        raise ValueError("예시 기록 네 건의 시각이 필요합니다.")
    for stamp in times:
        if not re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d{1,6})?\+00:00", stamp):
            raise ValueError("예시 시각은 UTC 형식이어야 합니다.")
        datetime.fromisoformat(stamp)

    def read(ext):
        return Path(__file__).with_suffix("." + ext).read_text(encoding="utf-8")

    css, js = read("css"), read("js")
    if "</style" in css.lower() or "</script" in js.lower():
        raise ValueError("점검 화면의 스타일과 스크립트를 확인하세요.")
    # The approved example list belongs to this particular field ZIP.
    pattern = r"const samples = new Set\(\[[^\]]*\]\.map\(item => Date\.parse\(item\)\)\);"
    page, count = re.subn(pattern, "const samples = new Set(" + json.dumps(times) +
                          ".map(item => Date.parse(item)));", page)
    if count != 1:
        raise ValueError("이전 예시의 시험 시각을 교체하지 못했습니다.")
    # Move navigation out of the collapsed dashboard. It remains accessible
    # from the full checklist, also when browser JavaScript has been disabled.
    start = '<nav aria-label="실습실 점검 순서">'
    if page.count(start) != 1 or page.count("</nav>") != 1:
        raise ValueError("점검 순서 링크를 확인하세요.")
    nav = page[page.index(start):page.index("</nav>") + 6]
    page = _one(page, nav, "")
    nav = nav.replace("<nav ", '<nav id="visit-nav" ')
    page = _one(page, "</header>", "</header>\n" + nav)
    page = page.replace("#readiness nav", "#visit-nav")
    edits = {
        "panel.querySelectorAll('nav a')": "element('visit-nav').querySelectorAll('a')",
        "</style>": css + "\n</style>",
        "let request = 0;": "let request = 0;\n" + js,
        "  function updateReview() {": "  visitDesk.addChecks(scenarios);\n  function updateReview() {",
        '<div class="evidence">': read("html") + '\n  <div class="evidence">',
        "    longest = value;": "    longest = value;\n    imported.checked = false;",
        "    current.disabled = samples.has(Date.parse(stamp));":
            "    current.disabled = samples.has(Date.parse(stamp));\n    visitDesk.measured(stamp, current.disabled);",
        "  revision++;\n  unsaved = false;": "  revision++;\n  visitDesk.reset();\n  unsaved = false;",
        "  unsaved = !reset.disabled;": "  unsaved = !reset.disabled;\n  visitDesk.edited();",
        "  const local = new Date(doc.saved_utc).toLocaleString('ko-KR');":
            "  const local = visitDesk.time(doc.saved_utc);",
        "  origin.textContent = '불러온 기록": "  visitDesk.saved(doc.saved_utc, true);\n  origin.textContent = '불러온 기록",
        "    link.click();": "    link.click();\n    visitDesk.saved(record.saved_utc, false);",
        "이 버전의 점검표 저장으로 받은 원본 JSON을 선택하세요.":
            "R10.49.50에서 ‘점검표 저장’으로 받은 원본 JSON을 선택하세요. 모의 수업 기록은 3단계에서 엽니다.",
        "  <p id=\"field-tip\">": "  <p id=\"field-tip\">분반 전환 시험을 위해 같은 교수자가 담당하는 두 시험 분반을 준비하세요. ",
    }
    for source, target in edits.items():
        page = _one(page, source, target)
    for section in ("check-title", "run-title", "results-title"):
        page = _one(page, f'<h2 id="{section}">', f'<h2 tabindex="-1" id="{section}">')
    return page
