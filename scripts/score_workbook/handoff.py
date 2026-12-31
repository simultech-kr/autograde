"""Build the teacher-only demo and separate public exercise files for one class."""
from __future__ import annotations

import argparse
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

if __name__ == "__main__":
    base = Path(__file__).resolve().parents[2]
    sys.path[:0] = [str(base), str(base / "src")]

from scripts import build_teaching_meeting as meeting
from scripts.score_workbook import build as chooser

MEETING = "cd150457c2d2cf2e35f86716b391124bc3767fdcee2d9b4af190cdcb5cf795f7"
PICKS = (("count", 75), ("streak", 80), ("best", 4))
BASE = "Autograde-Python-" + "_".join(f"{k}-{v}" for k, v in PICKS)
PUBLIC = BASE + "-student.html"
STARTER = BASE + "-starter.zip"
PRIVATE = BASE + "-instructor.zip"
INSTRUCTOR_PIN = "da9eae00e3848ac32766549f33124277dc299f841d5b18ac5c714badc006352a"
STARTER_PIN = "c46d16e50da79bbbb6ea2355f657df8a5cf8c35ff35db9a21f74011c3ab634c7"


def landing(data):
    text = data.decode()
    text = chooser.once(text, '↗</span></a></div>\n    <small>다른 과제를 만들려면 기준 점수나 반영 개수를 바꾸세요. '
                       '‘수업용 파일 받기’에서 교수자용 ZIP과 학생 연습 파일을 따로 받을 수 있습니다.</small>',
                       '↗</span></a><a id="open-pack" href="workshop.html#class-example" target="_blank" '
                       'rel="noopener">세 문제 묶기 <span aria-hidden="true">↗</span></a></div>\n'
                       '    <small>‘세 문제 묶기’에서 75점, 80점, 상위 4개를 기준으로 만든 연습장을 미리 볼 수 있습니다. '
                       '원하는 문제와 조건만 골라 학생용 파일을 받으세요.</small>')
    return text.encode()


def teacher_kit(old, chooser_html):
    if sha256(old).hexdigest() != MEETING:
        raise ValueError("승인된 교수자 시연 ZIP을 사용하세요.")
    with ZipFile(BytesIO(old)) as archive:
        files = {name: archive.read(meeting.NAME + "/" + name)
                 for name in meeting.FILES - {"SHA256SUMS"}}
    files["START.html"] = landing(files["START.html"])
    files["workshop.html"] = chooser_html
    files["SHA256SUMS"] = meeting._sums(files)
    return files


def public_html(payload):
    model = chooser.shell(payload)
    lessons = []
    for kind, value in PICKS:
        row, = [entry for entry in payload["rows"] if (entry["kind"], entry["value"]) == (kind, value)]
        lesson, = json.loads(row["studentJson"])
        if set(lesson) != {"id", "title", "topic", "task", "cases", "starter"} or any(
                set(case) != {"name", "input", "output"} for case in lesson["cases"]):
            raise ValueError("공개할 수 있는 항목을 확인하세요.")
        if len(lesson["cases"]) != 3 or "return -1" not in lesson["starter"]:
            raise ValueError("학생용 시작 코드와 공개 예제가 필요합니다.")
        lessons.append(lesson)
    return (model["before"] + chooser.faculty._serialize(lessons) + model["tail"] + model["footer"]).encode()


def exports(landing_page, payload):
    """Use real Chromium downloads so the ready-made files match the choices on screen."""
    from playwright.sync_api import expect, sync_playwright

    result, errors = {}, []
    with sync_playwright() as api:
        browser = api.chromium.launch(channel="chrome", headless=True)
        context = browser.new_context(offline=True, accept_downloads=True, service_workers="block")
        try:
            context.on("weberror", lambda error: errors.append("script"))
            context.on("console", lambda message: errors.append("console") if message.type == "error" else None)
            context.on("request", lambda request: errors.append("external")
                       if not request.url.startswith(("file:", "blob:", "about:", "data:")) else None)
            page = context.new_page()
            page.goto(landing_page.as_uri())
            with page.expect_popup() as popup:
                page.locator("#open-pack").click()
            window = popup.value
            expect(window.locator("#modal")).to_be_visible()
            for kind, value in PICKS:
                expect(window.locator("#include-" + kind)).to_be_checked()
                expect(window.locator("#value-" + kind)).to_have_value(str(value))
            for button, name in (("html", PUBLIC), ("starter", STARTER), ("instructor", PRIVATE)):
                with window.expect_download() as event:
                    window.locator("#pack-" + button).click()
                if event.value.suggested_filename != name:
                    raise ValueError("예제 파일 이름을 확인하세요.")
                result[name] = event.value.path().read_bytes()
            if errors or context.cookies():
                raise ValueError("오프라인 시연을 실행할 수 없습니다.")
        finally:
            context.close()
            browser.close()
    if (result[PUBLIC] != public_html(payload)
            or sha256(result[STARTER]).hexdigest() != STARTER_PIN
            or sha256(result[PRIVATE]).hexdigest() != INSTRUCTOR_PIN):
        raise ValueError("승인한 교재와 브라우저 내보내기 결과가 다릅니다.")
    return result


def write_demo(folder, files):
    root = folder / meeting.NAME
    root.mkdir(mode=0o700)
    target = root.with_suffix(".zip")
    with ZipFile(target, "x") as archive:
        for name, data in sorted(files.items()):
            (root / name).write_bytes(data)
            item = ZipInfo(meeting.NAME + "/" + name)
            item.create_system = 3
            item.external_attr = 0o100600 << 16
            archive.writestr(item, data, compress_type=ZIP_DEFLATED)
    with ZipFile(target) as archive:
        if any(archive.read(meeting.NAME + "/" + n) != raw for n, raw in files.items()):
            raise ValueError("교수자용 시연 파일이 달라졌습니다.")
    return root / "START.html"


def build(previous, lab, target):
    target = target.absolute()
    if target.parent.resolve(strict=True) != target.parent or os.path.lexists(target):
        raise ValueError("실제 경로에 새 폴더를 지정하세요.")
    payload = chooser.faculty.collect(lab)
    previous = previous.absolute()
    if (previous.resolve(strict=True) != previous or not previous.is_file()
            or previous.stat().st_size > 32 << 20 or previous.stat().st_nlink != 1):
        raise ValueError("검토한 교수자 ZIP 원본을 지정하세요.")
    original = previous.read_bytes()
    files = teacher_kit(original, chooser.render(payload))
    with TemporaryDirectory(dir=target.parent) as temp:
        folder = Path(temp) / "handoff"
        folder.mkdir(mode=0o700)
        for name in ("faculty", "student"):
            (folder / name).mkdir(mode=0o700)
        start = write_demo(folder / "faculty", files)
        for name, data in exports(start, payload).items():
            destination = "faculty" if name == PRIVATE else "student"
            (folder / destination / name).write_bytes(data)
        sums = "".join(sha256(p.read_bytes()).hexdigest() + "  " + p.relative_to(folder).as_posix() + "\n"
                       for p in sorted(folder.rglob("*")) if p.is_file())
        (folder / "SHA256SUMS").write_text(sums, encoding="ascii")
        if os.path.lexists(target):
            raise FileExistsError("출력 폴더가 생겨 중단했습니다.")
        folder.rename(target)
        return sums


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--meeting", type=Path, required=True)
    parser.add_argument("--lab", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    options = parser.parse_args()
    print(build(options.meeting, options.lab, options.output))
