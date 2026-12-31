"""Open the pinned .62 classroom pages offline and exercise actual configuration and role downloads."""
from argparse import ArgumentParser
from hashlib import sha256
import json
import os
from pathlib import Path
import sys

from playwright.sync_api import sync_playwright, expect

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[1])]
import check_classroom55_flow as forms
from scripts import build_classroom62 as kit
from scripts.classroom62.pages import standalone_lesson
from scripts.institution_receiving import receive
from scripts.maintenance.qa_run import attempt
from scripts.portal_setup import diagnose
from scripts.qa_files import _cli_path, _read, _require

WIDTHS = (320, 375, 768, 1024, 1366)
STEPS = ("prepare", "install", "launch", "classroom", "operate")
INVITE = forms.PORTAL + "/app/student?course_key=py101-autumn-1"


def navigation(page, folder, captures):
    page.goto((folder / "START.html").as_uri())
    assert page.locator("body").get_attribute("data-target") == "ubuntu-amd64"
    assert not page.locator("button[data-copy]:enabled").count()
    page.locator("#confirmed").check()
    for width in WIDTHS:
        for theme in forms.THEMES:
            page.set_viewport_size(dict(width=width, height=880))
            page.emulate_media(color_scheme=theme)
            previous = None
            for seq, step in enumerate(STEPS):
                page.locator(f'nav a[href="#{step}"]').click()
                expect(page.locator("nav [aria-current]")).to_have_attribute("href", "#" + step)
                expect(page.locator("section:visible")).to_have_id(step)
                page.evaluate("scrollTo(0,0)")
                previous = forms.geometry(page, width, previous)
                assert len(previous) == len(STEPS)
                assert page.locator("nav a").evaluate_all("links=>links.every(a=>a.offsetHeight>=44)")
                if (step, width, theme) in (("prepare",1366,"light"), ("classroom",375,"dark")):
                    captures[step + ".png"] = page.screenshot(animations="disabled")
    page.set_viewport_size(dict(width=1366, height=880))
    page.emulate_media(color_scheme="light")
    page.go_back()
    expect(page.locator("section:visible")).to_have_id("classroom")
    page.go_forward()
    expect(page.locator("section:visible")).to_have_id("operate")
    page.locator('nav a[href="#install"]').click()
    page.locator("#proxy").check()
    for cmd in ("preflight", "setup"):
        assert page.locator("#" + cmd).text_content().endswith(" --existing-proxy")
    page.locator('nav a[href="#launch"]').click()
    assert page.locator("#launch-steps").is_hidden()
    page.check("#fresh")
    assert page.locator("#independent").is_hidden() and page.locator("#existing").is_visible()
    page.uncheck("#confirmed")
    assert not page.locator("button[data-copy]:enabled").count() and not page.is_checked("#fresh")
    page.locator('nav a[href="#prepare"]').click()
    page.check("#confirmed")
    assert page.locator("#grader-step").is_hidden()
    page.check("#missing")
    assert page.locator("#grader-step").is_visible()
    page.reload()
    assert not page.is_checked("#confirmed") and not page.is_checked("#missing")


def handouts(page, folder, edition, captures, *, worksheet=None):
    page.goto((worksheet or folder / "classroom/START.html").as_uri() + "#student")
    expect(page.locator("article:visible")).to_have_id("student")
    modes = ["portal", "google"] if edition == "google" else ["portal"]
    assert page.locator("#method option").evaluate_all("a=>a.map(n=>n.value)") == modes
    for suffix in ("&token=demo", "#secret", "&course_key=elsewhere", "/"):
        page.fill("#portal", INVITE + suffix)
        page.click("#apply")
        assert not page.locator(".route a").count() and page.locator("#portal").get_attribute("aria-invalid")
    page.fill("#portal", INVITE)
    page.fill("#ide", forms.API)
    page.click("#apply")
    proof = page.context.new_page()
    count = 0
    for mode in modes:
        if mode == "google":
            page.select_option("#method", mode)
        for role in ("teacher", "operator", "student"):
            page.locator(f'nav a[href="#{role}"]').click()
            expect(page.locator("article:visible")).to_have_id(role)
            with page.expect_download() as event:
                page.locator("#save").click()
            d = event.value
            assert d.suggested_filename == f"Autograde-{role}-{mode}-{kit.VERSION}.html"
            saved = folder / d.suggested_filename
            d.save_as(saved)
            proof.goto(saved.as_uri())
            expect(proof.locator("article")).to_have_count(1)
            assert proof.locator("article").get_attribute("id") == role
            assert not proof.locator("nav,script,input,button").count()
            if role == "student":
                text = proof.locator("body").inner_text()
                assert proof.locator(".route a").get_attribute("href") == INVITE
                assert forms.API in text and "접수번호만 조회" in text and "자동" in text
                assert not any(k in text for k in ("Autograde-Operate", ".pyz", "관리자 생성", "비공개 채점"))
                assert ("Google 계정으로 계속" in text) == (mode == "google")
                if edition == mode == "google":
                    captures["student.png"] = proof.screenshot(animations="disabled")
            d.delete()
            count += 1
    proof.close()
    page.fill("#portal", forms.PORTAL + "?code=demo")
    assert not page.locator(".route a").count()
    page.click("#save")
    assert page.locator("#portal").get_attribute("aria-invalid") == "true"
    return count


def operations(page, folder):
    page.goto((folder / "server/OPERATE.html").as_uri())
    page.click("#sample")
    expect(page.locator("#details")).to_be_visible()
    page.click("#clear")
    both = {group: dict.fromkeys(diagnose.ROUTES, True) for group in ("internal", "https")}
    checks = [dict(code=f"{scope}_{key}", status="pass") for scope in both for key in both[scope]]
    for version in (kit.VERSION, kit.base.VERSION):
        sample = dict(schema="autograde.operations.v1", release=version, action="status", checks=checks,
                      ok=True, code="ready", production_approved=False, **both)
        page.set_input_files("#file", dict(name="status.json", mimeType="application/json",
                                            buffer=json.dumps(sample).encode()))
        issue = "false" if version == kit.VERSION else "true"
        expect(page.locator("#summary strong")).to_contain_text(
            "저장한 점검표 · 접속 경로 통과" if version == kit.VERSION else "점검표를 열 수 없습니다")
        expect(page.locator("#summary")).to_have_attribute("data-issue", issue)
        assert page.locator("#details").is_visible() == (version == kit.VERSION)
    page.locator('a[href="../START.html#operate"]').first.click()
    expect(page.locator("section:visible")).to_have_id("operate")


def main():
    parser = ArgumentParser(allow_abbrev=False)
    for name in ("media", "output"):
        parser.add_argument("--" + name, type=_cli_path, required=True)
    args = parser.parse_args()
    _require(__debug__ and sys.flags.isolated and sys.dont_write_bytecode and os.getuid() == os.geteuid() != 0,
             "Run Python 3.12 -IB as a regular user")
    errors, captures, records = [], {}, []
    with attempt(args.output, args.media) as (work, report):
        with sync_playwright() as engine:
            browser = engine.chromium.launch(channel="chrome")
            context = browser.new_context(offline=True, accept_downloads=True, locale="ko-KR")
            context.on("weberror", lambda error: errors.append("page"))
            context.on("request", lambda r: errors.append("network") if r.url.startswith(("http:", "https:")) else None)
            context.on("console", lambda msg: errors.append("console") if msg.type == "error" else None)
            page = context.new_page()
            page.set_default_timeout(4000)
            for target in kit.TARGETS:
                for edition in kit.EDITIONS:
                    src = work / f"{target}-{edition}"
                    src.mkdir(mode=0o700)
                    files = kit.assemble(args.media, target, edition)
                    row = kit.describe(target, edition, files)
                    kit.approved_bytes(row)
                    for key, raw in files.items():
                        if key.endswith((".html",".md")):
                            out = src / key
                            out.parent.mkdir(mode=0o700, exist_ok=True)
                            receive._write(out, raw)
                            assert sha256(_read(out, 1 << 20)).hexdigest() == row["members"][key]
                    del files, raw
                    if target == "ubuntu-amd64" and edition == "standard":
                        navigation(page, src, captures)
                    page.set_viewport_size(dict(width=1366, height=844))
                    views = forms.settings(page, src, row, work)
                    count = handouts(page, src, edition, captures)
                    operations(page, src)
                    assert not errors, errors
                    records.append(dict(zip_sha256=row["sha256"], target=target, edition=edition, widths=views,
                                        downloaded_profiles=2, role_exports=count, rejected_previous_status=True))
                    print(target, edition, "passed", flush=True)
            worksheet = HERE.parents[1] / "docs/guide/first-class-62.html"
            body = _read(worksheet, 1 << 20)
            assert body == standalone_lesson()
            for width in WIDTHS:
                page.set_viewport_size(dict(width=width, height=840))
                page.goto(worksheet.as_uri() + "#student")
                expect(page.locator("article:visible")).to_have_id("student")
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            exports = handouts(page, work, "google", {}, worksheet=worksheet)
            assert exports == 6
            report.update(worksheet_sha256=sha256(body).hexdigest(), worksheet_exports=exports)
            context.close()
            browser.close()
        assert len(records) == 6 and not errors and len(captures) == 3
        proofs = {}
        for name, blob in captures.items():
            receive._write(args.output / name, blob)
            assert _read(args.output / name, 2 << 20) == blob
            proofs[name] = sha256(blob).hexdigest()
        report.update(passed=True, release=kit.VERSION, production_approved=False, offline=True, chrome=browser.version,
                      synthetic=True, external_requests=0, page_errors=0, widths=WIDTHS, themes=forms.THEMES,
                      navigation_views=len(WIDTHS) * len(forms.THEMES) * len(STEPS), profiles=records, images=proofs,
                      temporary_file_bytes=sum(p.stat().st_size for p in work.rglob("*") if p.is_file()))


if __name__ == "__main__":
    os.umask(0o077)
    main()
