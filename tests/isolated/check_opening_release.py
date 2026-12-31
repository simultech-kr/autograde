"""Follow the offline route from the pinned professor demo to both Python tools."""
import argparse
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import runpy
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import build_opening_release as kit, inspect_teaching_runtime as runtime, build_mac_live_lesson as mac
    from scripts.build_scheduled_classroom import PRACTICE, read
finally:
    sys.path.pop(0)
prior = runpy.run_path(str(Path(__file__).with_name("check_scheduled_classroom.py")))


def teacher(page, path):
    page.wait_for_load_state("load")
    page.wait_for_function("typeof document.getElementById('open')?.onclick === 'function'", timeout=8000)
    with page.expect_file_chooser(timeout=7000) as opened:
        page.locator("#open").click()
    opened.value.set_files(path)
    expect(page.locator("#title")).to_have_value("실습 01 · 정수 덧셈")
    page.locator("#studio-check").click()
    page.locator("#studio-start").click()
    expect(page.locator("#studio-message")).to_have_attribute("data-outcome", "ok", timeout=30000)
    expect(page.locator(".trial-metrics strong")).to_have_text(["100점", "70점", "0점"])
    page.locator("#studio-close").click()
    expect(page.locator("#student-export")).to_be_disabled()
    assert page.evaluate("!sessionStorage.length && !localStorage.length")


def mac_links(page, context, root):
    for name in ("mac/" + mac.MAC, mac.IMPORT):
        with page.expect_download() as saved:
            page.locator(f'#live a[download][href="{name}"]').click()
        assert saved.value.suggested_filename == Path(name).name
        assert saved.value.path().read_bytes() == (root / name).read_bytes()
    with context.expect_page() as opened:
        page.locator("#settlement a").click()
    sample = opened.value
    sample.wait_for_load_state()
    assert sample.evaluate("window.opener === null")
    folder = root / "settlement"
    assert sample.url == (folder / "START.html").as_uri()
    checks = runpy.run_path(str(Path(__file__).with_name("check_faculty_semester_samples.py")))
    checks["links"](sample, folder)
    latest, last = checks["records"](folder / "latest", "latest")
    best, recent = checks["records"](folder / "best", "best")
    assert latest == last == recent and latest != best
    with TemporaryDirectory() as evidence:
        for policy, other in (("best", "latest"), ("latest", "best")):
            checks["verify"](sample, folder, policy, other, Path(evidence))
    sample.close()
    print("Mac 설치 및 출제 ZIP 원본 일치 · 정산 2개 기준 확인 · 섞인 원본 2건 거부")


def browse(root, screenshot, *, mac_kit=False):
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome")
        context = browser.new_context(offline=True, service_workers="block")
        page = context.new_page()
        faults = []
        context.on("request", lambda r: faults.append(r.url) if r.url.startswith("http") else None)
        context.on("weberror", lambda event: faults.append(str(event.error)))
        page.on("dialog", lambda event: event.accept())
        page.goto((root / "START.html").as_uri())
        for link in page.locator("[src],[srcset],[href]").all():
            name = next(link.get_attribute(k) for k in ("src", "srcset", "href") if link.get_attribute(k))
            assert (root / name).resolve().is_relative_to(root) and (root / name).is_file(), name
        if screenshot:
            assert not screenshot.exists()
            page.set_viewport_size({"width": 1366, "height": 900})
            page.set_viewport_size({"width": 1366, "height": page.evaluate("document.documentElement.scrollHeight")})
            page.screenshot(path=screenshot)
        for mode in ("light", "dark"):
            page.emulate_media(color_scheme=mode)
            for width in (320, 375, 768, 1366):
                page.set_viewport_size({"width": width, "height": 900})
                page.locator("details").evaluate_all("items=>items.forEach(item=>item.open=true)")
                for step in ("wait", "first", "next", "report"):
                    page.locator(f"label[for={step}]").click()
                    expect(page.locator("article:visible")).to_have_count(1)
                    expect(page.locator("article." + step)).to_be_visible()
                    for image in page.locator("article:visible img").all():
                        image.evaluate("node => node.decode()")
                    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
        if mac_kit:
            mac_links(page, context, root)
        with page.expect_download() as download:
            page.locator(f'a[download][href="{PRACTICE}"]').click()
        assert download.value.path().read_bytes() == (root / PRACTICE).read_bytes()
        with context.expect_page() as practice:
            page.locator(".hero a").first.click()
        lab = practice.value
        expect(lab.locator("#source")).to_have_value("# 계산식을 완성하세요.\nx, y = map(int, input().split())\n")
        assert lab.evaluate("window.opener === null")
        prior["exercise"](lab)
        answer = lab.locator("#source").input_value()
        with context.expect_page() as editor:
            page.locator(".hero a").last.click()
        tab = editor.value
        tab.on("dialog", lambda event: event.accept())
        tab.wait_for_load_state()
        assert tab.evaluate("window.opener === null")
        teacher(tab, root / "instructor-only/Autograde-Instructor-Python.zip")
        expect(lab.locator("#source")).to_have_value(answer)
        expect(page.locator("article.report")).to_be_visible()
        assert not faults, faults
        print(f"Chrome {browser.version} · 32 단계 화면 · 학생 ZIP · 직접 입력 3 → -3 · 모의 채점 100/70/0 · HTTP 0건")
        browser.close()


def unpack(root, files):
    for name, data in files.items():
        dest = root / name
        assert dest.resolve().is_relative_to(root)
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(data)


def check(folder, screenshot, release=kit.RELEASE, mac_zip=None):
    if not __debug__:
        raise RuntimeError("Run with assertions enabled")
    with TemporaryDirectory() as temp:
        root = Path(temp).resolve()
        if mac_zip:
            assert release == mac.RELEASE and mac_zip.name == mac.DEMO
            raw = read(mac_zip, "5fcdd4fb9967e1b2081f6f01e52dbe5371b0426baa41bb69dd8fb503710def46", 160)
            with ZipFile(BytesIO(raw)) as archive:
                files = {k: archive.read(k) for k in archive.namelist() if k != "SHA256SUMS"}
            prior["inspect_archive"](mac_zip, files)
            with ZipFile(BytesIO(runtime._read(folder, "teaching", release))) as teaching:
                for key in teaching.namelist():
                    if key not in ("SHA256SUMS", "START.html"):
                        assert files[key] == teaching.read(key), key
            assert files[PRACTICE] == runtime._read(folder, "student", release)
            assert sha256(files["mac/" + mac.MAC]).hexdigest() == (
                "9532f21a2609630272a5baf8c1b57eef71b00c5f074428be502cf8dfefcc6f8d")
            unpack(root, files)
            return browse(root, screenshot, mac_kit=True)
        for role in ("teaching", "institution"):
            raw = runtime._read(folder, role, release)
            with ZipFile(BytesIO(raw)) as archive:
                files = {k: archive.read(k) for k in archive.namelist() if k != "SHA256SUMS"}
            prior["inspect_archive"](folder / runtime.APPROVED_EDITIONS[release][role][0], files)
            if role == "teaching":
                assert files[PRACTICE] == runtime._read(folder, "student", release)
                unpack(root, files)
        browse(root, screenshot)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--handoff", type=Path, required=True)
    parser.add_argument("--screenshot", type=Path)
    parser.add_argument("--mac-zip", type=Path)
    parser.add_argument("--release", choices=("R10.49.6", kit.RELEASE), default=kit.RELEASE)
    args = parser.parse_args()
    check(args.handoff, args.screenshot, args.release, args.mac_zip)
