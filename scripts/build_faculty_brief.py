"""Print an editable offline A4 handout, using the same reviewed trials as the demo."""
from __future__ import annotations

from argparse import ArgumentParser
from pathlib import Path
from tempfile import TemporaryDirectory
import os
import re
import sys

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts import build_performance_room, build_teaching_demo, field_briefing

NAME = "Autograde-Python-Faculty-R10.49.39"


def handout(folders, *, target=39):
    if target == 41:
        from scripts import build_draft_room as release
    elif target == 40:
        from scripts import build_transfer_room as release
    elif target == 39:
        release = build_performance_room
    else:
        raise ValueError("안내문의 서버 버전을 확인하세요.")
    records = release.load_measurements(folders)
    selected = [r for r in records if field_briefing.identity(r, target=target) == ("standard", "aarch64", 4)]
    waits = build_teaching_demo.class_waits(selected, target=target)
    runs = [r["runs"][0]["web_capacity"] for r in selected]

    def maximum(stage):
        # Print the exact millisecond value stored by the portal benchmark.
        value = max(row[stage] for row in waits.values())
        return f"{value:.3f}"

    preparation = {
        39: "예제와 비공개 테스트, 배점, 힌트를 입력합니다. 정답과 부분 정답으로 채점 결과를 검증한 뒤 분반에 공개합니다.",
        40: "이전 과제를 새 분반에 복사합니다. 공개 범위와 마감일, 예제와 배점을 확인하고 정답과 부분 정답으로 검증합니다.",
        41: "‘과제 관리 → 이전 과제 가져오기’에서 교수자용 ZIP을 올립니다. 마감일과 공개 범위를 확인하고 비공개 초안을 검증한 뒤 공개합니다.",
    }[target]
    values = {"version": release.VERSION, "preparation": preparation,
              "total": sum(t["submissions"] for t in runs), "checked": sum(t["portal_results"] for t in runs),
              "samples": len(runs), "receipt": maximum("receipt"), "visible": maximum("visible")}
    if target == 41:
        over = any(row["visible"] > 30 for row in waits.values())
        values.update(status="over" if over else "within", verdict="초과" if over else "이내")
    template = "faculty_brief_4941.html" if target == 41 else "faculty_brief.html"
    page = Path(__file__).with_name(template).read_text(encoding="utf-8")
    for key, value in values.items():
        marker = f"@@{key}@@"
        if page.count(marker) != 1:
            raise ValueError("안내문 수치와 서식을 확인하세요.")
        page = page.replace(marker, str(value))
    if "@@" in page:
        raise ValueError("안내문에 필요한 실측 결과가 없습니다.")
    return page


def build(folders, destination, *, target=39):
    from playwright.sync_api import sync_playwright
    page_source = handout(folders, target=target)
    name = f"Autograde-Python-Faculty-R10.49.{target}"
    destination = destination.absolute()
    if destination.parent.resolve(strict=True) != destination.parent or os.path.lexists(destination):
        raise ValueError("새 폴더를 지정하세요.")
    with TemporaryDirectory(dir=destination.parent) as tmp, sync_playwright() as browser_api:
        release = Path(tmp) / "handout"
        release.mkdir()
        (release / (name + ".html")).write_text(page_source, encoding="utf-8")
        browser = browser_api.chromium.launch(channel="chrome", chromium_sandbox=True)
        try:
            page = browser.new_page(offline=True, service_workers="block", locale="ko-KR")
            urls = []
            page.on("request", lambda req: urls.append(req.url))
            page.set_content(page_source)
            for width in (320, 768, 1366):
                page.set_viewport_size({"width": width, "height": 900})
                if not page.evaluate("document.documentElement.scrollWidth <= innerWidth"):
                    raise ValueError("화면에서 가로로 잘리는 내용이 있습니다.")
            page.emulate_media(media="print")
            page.evaluate("document.fonts.ready")
            payload = page.pdf(prefer_css_page_size=True, print_background=True, tagged=True)
            if urls or len(re.findall(rb"/Type /Page\b", payload)) != 1:
                raise ValueError("안내문은 외부 자료 없이 한 쪽으로 출력되어야 합니다.")
            (release / (name + ".pdf")).write_bytes(payload)
        finally:
            browser.close()
        if os.path.lexists(destination):
            raise FileExistsError(destination)
        release.rename(destination)


if __name__ == "__main__":
    os.umask(0o077)
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--records", type=Path, action="append", required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--target", type=int, choices=(39, 40, 41), default=39)
    args = parser.parse_args()
    build(args.records, args.output, target=args.target)
