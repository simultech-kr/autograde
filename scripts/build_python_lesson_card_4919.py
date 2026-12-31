"""Render the single-page teaching handout with only the reviewed mock student's screen."""
from argparse import ArgumentParser
from base64 import b64encode
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import sys
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
try:
    from build_python_feedback_demo import CAPTURES, checked
finally:
    sys.path.pop(0)


PAGES = {
    "START.html": ("START.html", "797bbc2dc04aadbfad694020b1f60ba4804d967325a10886217a68bdc3214ef5"),
    "9-steps.html": ("faculty/live-guide.html", "641b8067a91328b425d203f80e989edc4eadcde6d5bd2917730bee1d6d901263"),
}


def faculty_kit(delivery, lesson):
    """Only include the two reviewed, offline instructor pages and this printout."""
    contents = {name: checked(delivery / source, pin) for name, (source, pin) in PAGES.items()}
    contents["Lesson.pdf"] = lesson
    output = BytesIO()
    with ZipFile(output, "w") as archive:
        for name in ("START.html", "Lesson.pdf", "9-steps.html"):
            entry = ZipInfo(name)
            entry.create_system = 3
            entry.external_attr = 0o100600 << 16
            archive.writestr(entry, contents[name], compress_type=ZIP_DEFLATED)
    return output.getvalue()


def main():
    from playwright.sync_api import sync_playwright
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--screens", required=True, type=Path)
    parser.add_argument("--delivery", type=Path, help="Also package the reviewed R10.49.19 faculty pages")
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    name, pin = CAPTURES["student"]
    image = checked(args.screens / (name + ".png"), pin)
    template = (HERE / "faculty_tryout/python-lesson-card-4919.html").read_text(encoding="utf-8")
    if template.count("@@STUDENT@@") != 1:
        parser.error("모의 수업 화면 위치를 확인하세요.")
    source = template.replace("@@STUDENT@@", "data:image/png;base64," + b64encode(image).decode("ascii"))
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome")
        page = browser.new_page(offline=True)
        requests = []
        page.on("request", lambda req: requests.append(req.url))
        page.set_content(source)
        page.evaluate("() => document.fonts.ready")
        if page.evaluate("document.images[0].naturalWidth") != 658:
            parser.error("학생 피드백 화면을 확인하세요.")
        for width in (320, 375, 768, 1366):
            page.set_viewport_size({"width": width, "height": 768})
            if page.evaluate("document.documentElement.scrollWidth > innerWidth"):
                parser.error(f"{width}px 화면에서 가로 스크롤이 발생합니다.")
        page.emulate_media(media="print")
        height = page.locator("main").bounding_box()["height"]
        print(f"Height {height}px of 1122px, requests {len(requests)}")
        if requests or height > 1122:
            parser.error("한 장의 오프라인 인쇄 범위를 확인하세요.")
        pdf = page.pdf(format="A4", print_background=True, prefer_css_page_size=True, tagged=True)
        browser.close()
    files = {"Lesson-R10.49.19.html": source.encode("utf-8"), "Lesson-R10.49.19.pdf": pdf}
    if args.delivery:
        files["Faculty-R10.49.19.zip"] = faculty_kit(args.delivery, pdf)
    args.output_dir.mkdir(mode=0o700)
    for name, data in files.items():
        with (args.output_dir / f"Autograde-Python-{name}").open("xb") as target:
            target.write(data)
        print(sha256(data).hexdigest(), target.name)


if __name__ == "__main__":
    main()
