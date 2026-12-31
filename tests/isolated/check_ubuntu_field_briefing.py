"""Check trusted field pages offline. Ubuntu fixtures exist only in memory, never as field evidence."""
from argparse import ArgumentParser
from copy import deepcopy
import json
from pathlib import Path
import re
import runpy
import sys
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scripts import classroom_maintenance as kits, field_briefing, python_capacity_review, ubuntu_classroom_4927 as trial


def _checked(path, example=False, *, target=29, arm=None):
    assert path.is_file() and path.stat().st_size <= 2 << 20
    raw = path.read_bytes()
    if example:
        payload, = re.findall(rb"""<script\b(?=[^>]*\bid=['"]examples['"])(?=[^>]*\btype=['"]application/json['"])[^>]*>(.*?)</script>""",
                              raw, re.S)
        entries = json.loads(payload)
        assert isinstance(entries, list) and entries and all(type(row) is dict for row in entries)
        assert raw == field_briefing.render(entries, target=target, ubuntu_arm_bundles=arm)
        return raw, entries
    assert raw == field_briefing.render(target=target, ubuntu_arm_bundles=arm)
    return raw


def _fixture(source, target, arm=None):
    if target == 31:
        # The .31 faculty report is a separate, static handout. Never relabel
        # measurements made with a previous kit as this release's results.
        helpers = runpy.run_path(str(Path(__file__).resolve().parents[1] / "unit/test_ubuntu_classroom_4927.py"))
        def make(platform):
            item = helpers["evidence"](arch=platform)
            item.update(arch="x86_64" if platform == "amd64" else "aarch64",
                        kit_sha256=field_briefing.servers(target)["standard"])
            item["runs"][0]["checks"] = dict.fromkeys(field_briefing.CHECKS, True)
            return item
        x86, aarch64 = make("amd64"), make("arm64")
        return (aarch64, x86) if arm else (x86, aarch64)
    mac = python_capacity_review._load(source)
    assert mac["os"] == "Darwin" and field_briefing.identity(mac, target=target) == ("standard", "arm64", 4)
    # Synthetic input for FileReader only. Keep the original Mac record for the wrong-machine check.
    ubuntu = dict(mac, os="Ubuntu 24.04.5 LTS", arch="x86_64",
                  image_platform="linux/amd64", image_sha256=trial.IMAGES["amd64"])
    return ubuntu, mac


def _bytes(data):
    return json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode()


def _bad(good, wrong_machine, target):
    yield _bytes(wrong_machine)
    yield _bytes(dict(good, kit_sha256=kits.RECEIPT["standard"]))
    yield _bytes(dict(good, kit_sha256=field_briefing.servers(29 if target == 30 else 30)["standard"]))
    yield _bytes(dict(good, kit_sha256=field_briefing.servers(target)["google"]))
    yield _bytes(dict(good, extra="private-marker"))
    yield b'{"passed":false,' + _bytes(good)[1:]
    if target == 31:
        broken = deepcopy(good)
        broken["runs"][0]["web_capacity"]["first_receipt_seconds"] = dict(p95=3, max=3)
        yield _bytes(broken)
    for key, value in (("web_submissions", 39), ("cross_student_denials", 0),
                       ("first_visible_seconds", dict(p95=999, max=1))):
        altered = deepcopy(good)
        altered["runs"][0]["web_capacity"][key] = value
        yield _bytes(altered)


def _scores(page, data):
    expect(page.locator("#results")).to_be_visible()
    metrics = data["runs"][0]["web_capacity"]
    for wave in ("first", "final"):
        for suffix, key in (("95", "p95"), ("Max", "max")):
            seconds = metrics[wave + "_visible_seconds"][key]
            item = page.locator("#" + wave + suffix)
            expect(item).to_be_visible()
            expect(item).to_contain_text(f"{seconds:.3f}")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")


def _exercise(page, root, entries, good, wrong_machine, width, target, arm=None):
    if target == 31:
        # Exercise both paths on the same runtime template. Synthetic room
        # records stay in memory and cannot be mistaken for real evidence.
        viewer = field_briefing.render(target=31, ubuntu_arm_bundles=arm)
        for candidate in (wrong_machine, good):
            page.goto("about:blank")
            html = viewer.replace(b'id="examples">[]', b'id="examples">[' + _bytes(candidate) + b']')
            page.set_content(html.decode())
            if candidate is wrong_machine:
                expect(page.locator("#results")).to_be_hidden()
                expect(page.locator("#mode")).to_contain_text("시험 조건 확인 필요")
            else:
                _scores(page, good)
    else:
        page.goto((root / "REPORT.html").as_uri())
    edition = page.locator("#edition")
    expect(page.locator("#results")).to_be_visible()
    for row in entries:
        for key, value in zip(("edition", "machine", "workers"), field_briefing.identity(row, target=target)):
            field = page.locator("#" + key)
            if field.input_value() != str(value):
                field.select_option(str(value))
            expect(field).to_have_value(str(value))
        _scores(page, row)
    page.goto((root / "START.html").as_uri())
    results, message, upload = (page.locator("#" + key) for key in ("results", "message", "load"))
    expect(results).to_be_hidden()
    expect(upload).to_be_enabled()
    edition.select_option("standard")
    expect(page.locator("#command")).to_contain_text(f"autograde-test-{target}-standard-")

    def load(raw):
        upload.set_input_files({"name": "report.json", "mimeType": "application/json", "buffer": raw})

    raw = _bytes(good)
    if target == 31:
        expected = arm or field_briefing.ubuntu.BUNDLES
        bundle = "ubuntu-arm64.zip" if arm else "ubuntu-amd64.zip"
        expect(page.locator("#bundle")).to_contain_text(expected["standard"])
        expect(page.locator("#command")).to_contain_text(bundle)
        workers = page.locator("#workers")
        workers.select_option("8")
        page.locator("#install").check()
        command = page.locator("#command").text_content()
        assert "--workers 8" in command and "--install-grader" in command
        load(raw)
        expect(message).to_contain_text("작업자 4개")
        expect(workers).to_have_value("8")
        expect(results).to_be_hidden()
        assert page.locator("#command").text_content() == command
        matching = deepcopy(good)
        matching["runs"][0]["web_capacity"]["workers"] = 8
        load(_bytes(matching))
        _scores(page, matching)
        workers.select_option("4")
        expect(page.locator("#install")).not_to_be_checked()
        expect(results).to_be_hidden()
    if width == 1366:
        for invalid in _bad(good, wrong_machine, target):
            load(raw)
            _scores(page, good)
            load(invalid)
            expect(results).to_be_hidden()
            expect(message).to_be_visible()
            expect(message).to_have_text(re.compile(r"\S"))
            expect(page.locator("body")).not_to_contain_text("private-marker")
    load(raw)
    _scores(page, good)
    verdicts = set()
    for limit in ("0", "15", "30", "60"):
        page.locator("#limit").select_option(limit)
        verdicts.add(page.locator("#verdict").inner_text().strip())
    assert len(verdicts) >= 2 and "" not in verdicts
    observations = page.locator("#observations input")
    expect(observations).to_have_count(3)
    for item in observations.all():
        item.check()
    expect(page.locator("#observations input:checked")).to_have_count(3)
    expect(page.locator("button#print")).to_be_enabled()
    if width == 1366:
        page.emulate_media(media="print")
        expect(results).to_be_visible()
        expect(page.locator("button#print")).to_be_hidden()
        assert re.search(rb"/Type /Page\b", page.pdf(prefer_css_page_size=True))
        page.emulate_media(media="screen")
    edition.select_option("google")
    if target == 31:
        expect(page.locator("#bundle")).to_contain_text(expected["google"])
        expect(page.locator("#mode")).to_contain_text("결과 미선택")
    expect(results).to_be_hidden()
    expect(page.locator("#observations input:checked")).to_have_count(0)
    expect(page.locator("#command")).to_contain_text(f"autograde-test-{target}-google-")
    google = dict(good, kit_sha256=field_briefing.servers(target)["google"])
    load(_bytes(google))
    _scores(page, google)
    page.locator("#clear").click()
    expect(results).to_be_hidden()
    expect(upload).to_be_enabled()
    assert not upload.input_value() and page.evaluate("!localStorage.length && !sessionStorage.length")


def check(desk, example=None, source=None, target=29, arm=None):
    if not __debug__:
        raise RuntimeError("Run the check without Python optimization.")
    good, wrong_machine = _fixture(source, target, arm)
    if target == 31:
        entries = []
    else:
        example_bytes, entries = _checked(example, True, target=target)
    with TemporaryDirectory() as private, sync_playwright() as pw:
        root = Path(private).resolve()
        (root / "START.html").write_bytes(_checked(desk, target=target, arm=arm))
        if target != 31:
            (root / "REPORT.html").write_bytes(example_bytes)
        with pw.chromium.launch(channel="chrome", chromium_sandbox=True) as chrome:
            for width, theme in ((1366, "light"), (768, "dark"), (375, "light"), (320, "dark")):
                context = chrome.new_context(viewport={"width": width, "height": 860}, offline=True, locale="ko-KR",
                                             service_workers="block", color_scheme=theme, accept_downloads=False)
                errors = []
                context.on("request", lambda r: errors.append("network") if r.url.startswith(("http:", "https:")) else None)
                context.on("weberror", lambda _: errors.append("script"))
                try:
                    page = context.new_page()
                    page.on("console", lambda m: errors.append("console") if m.type == "error" else None)
                    _exercise(page, root, entries, good, wrong_machine, width, target, arm)
                    assert not errors and not context.cookies(), errors
                    print(f"PASS · offline Chrome {width}px {theme} · in-memory UI fixtures only")
                finally:
                    context.close()


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--target", type=int, choices=(29, 30, 31), default=29)
    parser.add_argument("--desk", type=Path, required=True)
    parser.add_argument("--example", type=Path)
    parser.add_argument("--source", type=Path)
    parser.add_argument("--arm", nargs=2, metavar=("STANDARD_SHA256", "GOOGLE_SHA256"))
    args = parser.parse_args()
    if args.target == 31:
        if args.example or args.source:
            parser.error(".31 accepts only --desk and optional --arm pins")
        if args.arm:
            args.arm = dict(zip(("standard", "google"), args.arm))
    elif not args.example or not args.source or args.arm:
        parser.error("Provide --example and --source for an earlier release")
    check(**vars(args))
