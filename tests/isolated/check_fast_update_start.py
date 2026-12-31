"""Exercise a pinned offline guide in Chrome (.46, --portal .47, --portal48 or --portal49)."""
from argparse import ArgumentParser
from base64 import b64encode
from hashlib import sha256
import json
from pathlib import Path
import re
from subprocess import run
import sys
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright


SOURCE = Path(__file__).resolve().parents[2] / "scripts/fast_update/START.html"
REVIEWED = "ee522b94df18ce3d539748638f539945c29844859a71ac25747db61d67249650"
PORTAL_REVIEWED = "baf9dc2f4efce405d7e52827b029d85693405edb8c84d71221e557219d8bb5cc"
PORTAL_MANUAL = "d55ebaf09a729030ea5e191ddcd31ae9ea48af3561a8965be210d2c3f944f83b"
NEXT_REVIEWED = "dac601f07e90bb407db33159505a402d2d210e4bc533312af6146f260a7cec9c"
NEXT_MANUAL = "f0628c5f0fbc012c0490da5d75889581b48c2c9bc54a74b87634d10cc00d456f"
LAB_REVIEWED = "26b92afc6461c97fa814c6fd0fcd9f058122dc2abd956a9967d3b36a8705344d"
LAB_MANUAL = "89a6373479ee9c6ec1541324e4c4264a7cce8a3f41e15434e04f68bdf4b27646"
SIZES = ((1366, 850, "light"), (375, 812, "light"), (320, 800, "dark"))
COMMANDS = ("verify", "plan", "stop", "backup", "apply", "recover", "google", "start", "finish")


def bash_commands(blocks, destination, previous):
    """Only run the pinned, reviewed page's commands and intercept every Python call."""
    assert tuple(blocks) == COMMANDS
    for block in blocks.values():
        run(["bash", "-n"], text=True, input=block, check=True, env={"PATH": "/usr/bin:/bin"})
    sample_root = "/서버 경로/Autograde 기관"
    vault, pin, newvault = f"/시험 폴더/백업 {previous}", "a" * 64, f"/시험 폴더/백업 {previous + 1}"
    app, profile = sample_root + "/source/scripts/deploy/deploy.py", sample_root + "/deployment.json"

    def action(name):
        return ["-B", app, name, "--profile", profile]

    def maintain(name):
        return ["-ISB", "maintain.py", "--root", sample_root, name]

    def classroom(name, folder):
        return ["-ISB", "classroom.py", name, "--root", sample_root, "--vault", folder]

    expected = [
        maintain("upgrade-plan"), action("stop"), action("status"), classroom("prepare", vault),
        [*classroom("apply", vault), "--plan-sha256", pin], maintain("recover-upgrade"), maintain("upgrade-plan"),
        action("check-google"), action("start"), action("status"), action("check"),
        action("stop"), classroom("backup", newvault),
    ]
    shell = 'python3.12() { printf "%s\\0" "$@"; printf "\\0"; }\n'
    with TemporaryDirectory(dir=destination) as mock:
        (Path(mock) / "example").write_bytes(b"offline")
        (Path(mock) / "SHA256SUMS").write_text(sha256(b"offline").hexdigest() + "  example\n")
        common = dict(text=True, cwd=mock, env={"PATH": "/usr/bin:/bin"}, capture_output=True)
        verify = ["bash", "--noprofile", "--norc", "-c", blocks["verify"]]
        assert run(verify, check=True, **common).stdout.strip() == "example: OK"
        (Path(mock) / "example").write_bytes(b"changed")
        assert run(verify, **common).returncode != 0
        mapped = shell + "\n".join(blocks[k] for k in COMMANDS[1:])
        args = ["bash", "--noprofile", "--norc", "-c"]
        result = run([*args, mapped], input="\n".join((sample_root, vault, pin, newvault)) + "\n",
                     check=True, **common)
        assert result.stdout == "".join("\0".join(command) + "\0\0" for command in expected)
        # A blank response must not trigger a switch.
        blank = shell + 'root="/test"\nvault="/example"\n' + blocks["apply"]
        failure = run([*args, blank], input="\n", **common)
        assert failure.returncode != 0 and not failure.stdout
    return len(expected)


def no_overflow(page):
    assert page.evaluate("""() => {
        const wide = document.documentElement.scrollWidth > document.documentElement.clientWidth;
        const clipped = [...document.querySelectorAll('pre, .box, .card, nav, .actions')]
            .some(node => node.scrollWidth > node.clientWidth + 1);
        return !wide && !clipped;
    }""")


def capture(page, dest, width, name):
    page.screenshot(path=dest / f"{name}-{width}.png", animations="disabled")


def check_sheet(page, dest, width, count):
    page.get_by_role("link", name="교수자 점검표").click()
    expect(page.locator("#sheet")).to_be_in_viewport()
    progress, items = page.locator("#progress"), page.locator("#items input")
    expect(items).to_have_count(count)
    expect(progress).to_have_text(f"0 / {count}개 확인")
    expect(page.locator("#reset")).to_be_disabled()
    items.first.focus()
    page.keyboard.press("Space")
    expect(progress).to_have_text(f"1 / {count}개 확인")
    page.locator("#items label b").nth(1).click()
    expect(progress).to_have_text(f"2 / {count}개 확인")
    page.locator("#sheet").evaluate("x => { x.scrollIntoView(); window.scrollBy(0,-16); }")
    page.mouse.move(0, 0)
    capture(page, dest, width, "sheet")
    for n in range(2, count):
        items.nth(n).check()
    expect(progress).to_have_text(f"{count} / {count}개 확인")
    assert progress.get_attribute("data-done") is not None
    items.last.uncheck()
    expect(progress).to_have_text(f"{count - 1} / {count}개 확인")
    assert progress.get_attribute("data-done") is None
    # Capture the print intent without opening a system print dialog.
    page.locator("#print").click()
    assert page.evaluate("window.checklistPrint") is True
    assert not page.evaluate("document.body.classList.contains('checklist')")
    page.locator("#reset").click()
    expect(progress).to_have_text(f"0 / {count}개 확인")
    expect(page.locator("#items input:checked")).to_have_count(0)
    items.last.check()
    page.reload()
    expect(page.locator("#items input:checked")).to_have_count(0)
    assert page.evaluate("localStorage.length === 0 && sessionStorage.length === 0 && !document.cookie")


def print_check(page, checks):
    page.goto(page.url.split("#")[0])
    page.emulate_media(media="print", color_scheme="light")
    root = page.locator("body")
    page.locator("details").first.evaluate("x => { x.open = true; }")
    result = {}
    for name, count in (("guide", 4), ("checklist", 1)):
        root.evaluate("(x, name) => x.classList.toggle('checklist', name === 'checklist')", name)
        assert page.locator("#apply").is_visible() == (name == "guide")
        assert not page.locator("button:visible").count()
        expect(page.locator("#items input:visible")).to_have_count(checks)
        pdf = page.pdf(prefer_css_page_size=True)
        result[name] = len(re.findall(rb"/Type */Page\b", pdf))
        assert result[name] == count, result
        assert page.locator("details[open]").count() == 1
    return result


def check(html, dest, portal=False, *, portal48=False, portal49=False):
    if not __debug__ or sha256(SOURCE.read_bytes()).hexdigest() != REVIEWED:
        raise SystemExit("This check requires assertions and the reviewed R10.49.46 START.html.")
    raw = html.read_bytes()
    previous = 48 if portal49 else 47 if portal48 else 46 if portal else 45
    portal = previous >= 46
    reviewed, manual_hash = {45: (REVIEWED, None), 46: (PORTAL_REVIEWED, PORTAL_MANUAL),
                             47: (NEXT_REVIEWED, NEXT_MANUAL), 48: (LAB_REVIEWED, LAB_MANUAL)}[previous]
    checks = 7 if portal else 6
    if sha256(raw).hexdigest() != reviewed:
        raise SystemExit("Use the reviewed START.html for the selected version.")
    if portal:
        transition = f"R10.49.{previous} → R10.49.{previous + 1}"
        sys.path.insert(0, str(SOURCE.parents[2]))
        try:
            from scripts.portal_update import guide, next_guide, lab_guide
            render = {46: guide, 47: next_guide, 48: lab_guide}[previous].render
        finally:
            sys.path.pop(0)
        assert raw == render("START.html").encode()
        manual = render("README.md")
        assert sha256(manual.encode()).hexdigest() == manual_hash
        if html.with_name("README.md").is_file():
            assert html.with_name("README.md").read_bytes() == manual.encode()
        for text in (raw.decode(), manual):
            assert transition in text and f".{previous - 1}" not in text and "채점기를 갱신" not in text
            assert f"Autograde-Portal-Update-R10.49.{previous + 1}.zip" in text
            if previous >= 47:
                assert "준비 상태 점검" in text and "교수자·학생 포털" in text
            if portal49:
                assert "채점 상태" in text and "기존 Nginx 설정" in text and "공용 IP" in text
        assert f".{previous} 백업을 .{previous + 1}에 직접 복원하지 마세요" in manual
        if portal49:
            for notice in ("첫 1분", "1초마다", "3초마다", "15초", "Docker 이미지를 교체하지 않습니다",
                           "이미 분리한 설정도 담당자가 직접 검토", "/student/api/register", "/student/api/activate",
                           "Autograde-Portal-Lab-Proxy-R10.49.48.zip"):
                assert notice in manual
    for tag in ("script", "style"):
        block = raw.split(f"<{tag}>".encode())[1].split(f"</{tag}>".encode())[0]
        assert f"{tag}-src 'sha256-".encode() + b64encode(sha256(block).digest()) + b"'" in raw
    errors = []
    dest.mkdir(exist_ok=False)
    report = {"sha256": reviewed, "layouts": SIZES, "external_requests": 0, "persistent_storage": False,
              "clipboard_test": "simulated success and denied, no system clipboard access", "installation_used": False}
    if portal:
        report.update(checks=checks, transition=transition, manual_sha256=manual_hash)
    url = html.resolve().as_uri()
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome", chromium_sandbox=True)
        try:
            report["chrome"] = browser.version
            for width, height, theme in (*SIZES, (320, 800, "light")):
                active = (width, height, theme) in SIZES
                context = browser.new_context(offline=True, locale="ko-KR", java_script_enabled=active,
                                              viewport=dict(width=width, height=height), color_scheme=theme)
                context.on("request", lambda req: errors.append("External request") if req.url.split("#")[0] != url else None)
                if active:
                    context.add_init_script("""
                    Object.defineProperty(navigator, 'clipboard', {value: {writeText: async text => {
                      if (window.denied) throw new Error("Denied");
                      window.copied = text;
                    }}});
                    window.print = () => {window.checklistPrint = document.body.classList.contains("checklist");};
                    """)
                page = context.new_page()
                page.on("pageerror", lambda error: errors.append(str(error)))
                page.on("console", lambda msg: errors.append(msg.text) if msg.type == "error" else None)
                page.goto(url)
                expect(page.locator("h1")).to_have_text("수업 포털 업데이트" if portal else "Python 수업 서버 업데이트")
                expect(page.locator("#items")).to_contain_text("작성 중인 코드")
                if portal:
                    expect(page.locator(".lead")).to_contain_text("기존 수업·자료·성적")
                    expect(page.locator(".lead")).to_contain_text("채점 상태" if portal49 else "채점기는 그대로")
                    expect(page.locator("#prepare .pass")).to_contain_text(
                        f"설치판이 R10.49.{previous}, 대상이 R10.49.{previous + 1}")
                    if previous >= 47:
                        expect(page.locator("#items")).to_contain_text("준비 상태 점검")
                        expect(page.locator("#items")).to_contain_text("교수자·학생 포털")
                    if portal49:
                        expect(page.locator("#items")).to_contain_text("채점 상태")
                        expect(page.locator("#resume")).to_contain_text("기존 Nginx 설정은 바뀌지 않습니다")
                    for item in ("상단과 왼쪽 메뉴", "본문으로 이동", "과제명과 이동 경로", "배포 자료",
                                 "Python 코드를 실행", "한 번만 재제출", "이전 최고점"):
                        expect(page.locator("#items")).to_contain_text(item)
                expect(page.locator("nav a")).to_have_count(3)
                expect(page.locator("#prepare")).to_contain_text("학생에게 전달하지 마세요")
                for pin in ("plan_sha256", "backup_sha256", "closure_sha256"):
                    expect(page.locator("#preserve .pass")).to_contain_text(pin)
                expect(page.locator("#preserve .warning")).to_contain_text("확인서만 전달")
                no_overflow(page)
                if not active:
                    expect(page.locator("button:visible")).to_have_count(0)
                    expect(page.locator("pre")).to_have_count(len(COMMANDS))
                    page.locator("details").first.locator("summary").click()
                    expect(page.locator("#recover")).to_be_visible()
                    expect(page.locator("#items input")).to_have_count(checks)
                    report["javascript_disabled"] = "commands and checklist visible"
                    context.close()
                    continue
                capture(page, dest, width, "start")
                for anchor in ("preserve", "resume", "prepare"):
                    page.locator(f'nav a[href="#{anchor}"]').click()
                    expect(page.locator(f"#{anchor}")).to_be_in_viewport()
                    expect(page.locator("nav [aria-current]")).to_have_attribute("href", "#" + anchor)
                    if anchor == "preserve":
                        capture(page, dest, width, "preserve")
                page.locator("details summary").first.click()
                page.locator("details summary").last.click()
                no_overflow(page)
                blocks = {}
                for code in page.locator("pre code").all():
                    key = code.get_attribute("id")
                    blocks[key] = code.text_content()
                    button = page.locator(f".box:has(#{key})").get_by_role("button")
                    button.click()
                    assert page.evaluate("window.copied") == blocks[key]
                if width == 1366:
                    report["command_blocks"] = list(blocks)
                    report["mock_python_argv_checks"] = bash_commands(blocks, dest, previous)
                page.evaluate("window.denied = true")
                page.get_by_role("button", name="백업 준비 · 버전 유지 명령 복사").click()
                expect(page.locator("#notice")).to_contain_text("선택했습니다")
                assert page.evaluate("getSelection().toString()") == blocks["backup"]
                page.reload()
                check_sheet(page, dest, width, checks)
                if width == 1366:
                    report["a4_pages"] = print_check(page, checks)
                assert not context.cookies()
                context.close()
            assert not errors, errors
        finally:
            browser.close()
    text = json.dumps(report, ensure_ascii=False, indent=2)
    (dest / "check.json").write_text(text + "\n", encoding="utf-8")
    print(text)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("html", type=Path)
    parser.add_argument("output", type=Path)
    versions = parser.add_mutually_exclusive_group()
    versions.add_argument("--portal", action="store_true", help="Review the R10.49.46 → R10.49.47 portal guide.")
    versions.add_argument("--portal48", action="store_true", help="Review the R10.49.47 → R10.49.48 portal guide.")
    versions.add_argument("--portal49", action="store_true", help="Review the R10.49.48 → R10.49.49 portal guide.")
    args = parser.parse_args()
    check(args.html, args.output, args.portal, portal48=args.portal48, portal49=args.portal49)
