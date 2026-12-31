"""Review a synthetic handoff for .45 → .46, --portal .47, --portal48 or --portal49.

Run the reviewed template renderer only. No server, installation or backup is opened.
"""
from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
import re
import runpy

from playwright.sync_api import expect, sync_playwright


RENDERER = "1d0626c9f61b331a5fa23eee483c06a5e269d865aa2c5c69d16cbc90e2471c1c"
PORTAL_RENDERER = "761ed83fa910304e340072853bb2e71308eade944b7d238cde0a497009119dbd"
PORTAL_TEMPLATE = "1045e458e6f53896a456081cff3133e829807dda41b8faffc69fbdab2d88e75e"
NEXT_RENDERER = "c801b75c13a87767991c02d7124bd1c9e6016327d31f63e2ee1df817f7651e1b"
NEXT_TEMPLATE = "487d8abc00efa46ad38300723361b19bfd969327d1a5b197c7200878ef627fce"
LAB_RENDERER = "dfa735a2b2178c9e69942e9fc84d859e9737fdabf0290b77c8caa450c33acdb6"
LAB_TEMPLATE = "5139d5bd189a053a9de2391021f3404a7e3b08e796bf67634351f7c95f31db3c"
EDITIONS = {"standard": "표준판", "google": "Google 연동판"}
SIZES = ((1366, 850, "light"), (320, 800, "dark"))
TASKS = ["담당 분반과 기존 성적 확인", "학생이 저장한 풀이 확인", "기존 과제에 재제출", "새 버전의 백업과 복원 점검"]
KEYS = ("assignments", "submission_receipts", "material_objects")


def generate(program, kit, record, edition, folder, renderer):
    report = json.loads(record.read_bytes())
    assert report["edition"] == edition and report["transition"] == program["TRANSITION"]
    assert report["ok"] is report["synthetic"] is report["guided"] is True
    assert report["backup_checks"] == 2 and report["schema"]["data_changed"] is False
    assert report["classroom_sha256"] == renderer
    assert report["maintenance_sha256"] == sha256((kit / "maintain.py").read_bytes()).hexdigest()
    assert report["after"] == sha256((kit / "server" / (edition + ".tar.gz")).read_bytes()).hexdigest()
    counts = program["preservation"](report["preservation"])
    # These are the figures when the server was stopped, before the later test resubmission.
    portal = program["CURRENT"] in ("R10.49.47", "R10.49.48", "R10.49.49")
    if program["CURRENT"] in ("R10.49.48", "R10.49.49"):
        assert report["navigation"]["catalog_served"] is report["navigation"]["readiness_restricted"] is True
    if portal:
        assert report["private_material_and_history_verified"] is report["content_commit_preserved"] is True
    assert [counts[key] for key in KEYS] == [3, 2, int(portal)]
    assert report["post_submission_backup_receipts"] == 3
    template, render = program["TEMPLATE"], program["handoff"]
    page = render(template, edition, counts)
    # An added private field or altered administrative-only count must not enter the page.
    extras = dict(counts, student_key="990001", snapshot_id="private-snapshot", path="/private/backup",
                  teacher="private-faculty", archive="private.tar.gz", reference_closures=54837)
    assert render(template, edition, extras) == page
    assert not re.search(rb"__[A-Z_]+__|[0-9a-f]{64}|990001|private|54837|https?://|file://", page)
    folder.mkdir(mode=0o700)
    path = folder / "handoff.html"
    assert program["write"](path, page) == sha256(page).hexdigest()
    return path, [format(counts[key], ",") for key in KEYS]


def examine(browser, path, label, values, width, height, theme, *, previous):
    url = path.as_uri()
    portal = previous >= 46
    transition = f"R10.49.{previous} → R10.49.{previous + 1}"
    tasks = ["포털 메뉴와 키보드 이동", *TASKS] if portal else TASKS
    events = []
    with browser.new_context(offline=True, locale="ko-KR", service_workers="block", color_scheme=theme,
                             viewport={"width": width, "height": height}) as context:
        context.on("request", lambda req: events.append("unexpected URL") if req.url != url else None)
        page = context.new_page()
        page.set_default_timeout(4000)
        page.on("pageerror", lambda _: events.append("page error"))
        page.on("console", lambda msg: events.append("console error") if msg.type == "error" else None)
        page.goto(url)
        at = page.locator
        expect(at("header span")).to_have_text(f"교수자 확인서 · {label} · {transition}")
        expect(at(".tag")).to_have_text("백업 대조 완료 · 수업 재개 전")
        expect(at("h1")).to_have_text("기존 수업 기록을 확인했습니다")
        expect(at("dt")).to_have_text(["과제", "제출 접수", "Git 강의자료" if portal else "자료 객체"])
        if portal:
            expect(at("main")).to_contain_text("학생별 배포 파일과 시험지는 따로 확인하세요.")
        if previous >= 47:
            expect(at("ol")).to_contain_text("준비 상태 점검")
            expect(at("ol")).to_contain_text("교수자·학생 포털")
        if previous == 48:
            expect(at("ol")).to_contain_text("채점 상태와 결과")
        expect(at("dd")).to_have_text(values)
        expect(at("label b")).to_have_text(tasks)
        if portal:
            for item in ("상단과 왼쪽 메뉴", "본문으로 이동", "과제명과 이동 경로", "배포 자료",
                         "Python 코드를 실행", "한 번 재제출", "이전 최고점"):
                expect(at("ol")).to_contain_text(item)
        expect(at("main")).to_contain_text("서버는 자동으로 시작되지 않았습니다")
        expect(at("footer")).to_contain_text("확인 표시는 새로 열면 초기화됩니다")
        expect(at("script, [href], [src], [action], iframe, object, embed, form")).to_have_count(0)
        assert "default-src 'none'" in at('meta[http-equiv="Content-Security-Policy"]').get_attribute("content")
        assert page.evaluate("""() => document.documentElement.scrollWidth <= innerWidth &&
            [...document.querySelectorAll('header, footer, dl, dl div, li, label, label span')]
            .every(el => el.scrollWidth <= el.clientWidth + 1)""")
        checks = page.get_by_role("checkbox")
        expect(checks).to_have_count(len(tasks))
        expect(at(":checked")).to_have_count(0)
        page.screenshot(path=path.parent / f"handoff-{width}.png", full_page=True)
        for index, task in enumerate(tasks):
            checkbox = page.get_by_role("checkbox", name=task)
            if index % 2:
                at("label b").nth(index).click()
            else:
                checkbox.focus()
                page.keyboard.press("Space")
            expect(checkbox).to_be_checked()
            expect(at(":checked")).to_have_count(index + 1)
        pdf = page.pdf(format="A4", print_background=True, display_header_footer=False)
        assert len(re.findall(rb"/Type */Page\b", pdf)) == 1
        assert b"file://" not in pdf and b"/URI" not in pdf
        assert not context.cookies() and page.evaluate("localStorage.length === 0 && sessionStorage.length === 0")
        page.close()
        fresh = context.new_page()
        fresh.goto(url)
        expect(fresh.get_by_role("checkbox")).to_have_count(len(tasks))
        expect(fresh.locator(":checked")).to_have_count(0)
        assert context.storage_state(indexed_db=True) == {"cookies": [], "origins": []}
        assert not events, events
    return dict(width=width, theme=theme, a4_pages=1, checks=len(tasks), cleared_on_reopen=True,
                external_requests=0, links=0, cookies=0, persisted_entries=0)


def check(kit, records, output, *, portal=False, portal48=False, portal49=False):
    script = kit / "classroom.py"
    previous = 48 if portal49 else 47 if portal48 else 46 if portal else 45
    portal = previous >= 46
    renderer, template = {45: (RENDERER, None), 46: (PORTAL_RENDERER, PORTAL_TEMPLATE),
                          47: (NEXT_RENDERER, NEXT_TEMPLATE), 48: (LAB_RENDERER, LAB_TEMPLATE)}[previous]
    if not __debug__ or sha256(script.read_bytes()).hexdigest() != renderer:
        raise SystemExit("Use the reviewed classroom.py for the selected version and enable assertions.")
    program = runpy.run_path(str(script))
    if portal:
        assert (program["PREVIOUS"], program["CURRENT"]) == (f"R10.49.{previous}", f"R10.49.{previous + 1}")
        assert sha256(program["TEMPLATE"].encode()).hexdigest() == template
    output.mkdir(mode=0o700)
    report = dict(synthetic=True, classroom_sha256=renderer, installation_used=False, editions={})
    if portal:
        report.update(transition=program["TRANSITION"], template_sha256=template)
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="chrome", chromium_sandbox=True)
        try:
            report["chrome"] = browser.version
            for edition, label in EDITIONS.items():
                record = records / f"invoke-{edition}.json"
                page, values = generate(program, kit, record, edition, output / edition, renderer)
                layouts = [examine(browser, page, label, values, *size, previous=previous)
                           for size in SIZES]
                report["editions"][edition] = dict(handoff_sha256=sha256(page.read_bytes()).hexdigest(),
                                                  input_sha256=sha256(record.read_bytes()).hexdigest(),
                                                  counts=dict(zip(KEYS, map(int, values))), layouts=layouts)
        finally:
            browser.close()
    report["ok"] = True
    result = json.dumps(report, ensure_ascii=False, indent=2)
    (output / "report.json").write_text(result + "\n", encoding="utf-8")
    print(result)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    for flag in ("kit", "records", "output"):
        parser.add_argument("--" + flag, type=Path, required=True)
    versions = parser.add_mutually_exclusive_group()
    versions.add_argument("--portal", action="store_true", help="Review the R10.49.46 → R10.49.47 handoff.")
    versions.add_argument("--portal48", action="store_true", help="Review the R10.49.47 → R10.49.48 handoff.")
    versions.add_argument("--portal49", action="store_true", help="Review the R10.49.48 → R10.49.49 handoff.")
    args = parser.parse_args()
    check(args.kit.resolve(), args.records.resolve(), args.output.resolve(), portal=args.portal,
          portal48=args.portal48, portal49=args.portal49)
