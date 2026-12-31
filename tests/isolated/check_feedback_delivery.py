"""Exercise the institutional Python handoff from disk, offline in Chrome."""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
import tempfile
from urllib.parse import unquote, urlsplit
from zipfile import ZipFile
from hashlib import sha256

from playwright.sync_api import expect, sync_playwright


FOLLOWUP = ("followup_retries", "followup_improved", "followup_compared",
            "followup_confirmed", "followup_private_denials")


def local_links(page, root):
    links = page.locator("a[href]").evaluate_all("items => items.map(item => item.href)")
    for link in links:
        parts = urlsplit(link)
        assert parts.scheme == "file" and not parts.netloc, "Nonlocal link"
        target = Path(unquote(parts.path)).resolve(strict=True)
        assert target.is_relative_to(root) and target.is_file(), "Missing or external link"
        if parts.fragment:
            assert target.as_uri() == page.url.split("#")[0]
            assert page.evaluate("id => !!document.getElementById(id)", unquote(parts.fragment))
    return len(links)


def fits(page):
    sizes = page.evaluate("() => [document.documentElement.scrollWidth, innerWidth]")
    assert sizes[0] <= sizes[1], f"Horizontal overflow {sizes}"


def check_reports(page, root, *, followup=False, guided=False):
    followup = followup or guided
    edition, upload, result = map(page.locator, ("#edition", "#report", "#result"))
    for key in ("standard", "google"):
        edition.select_option(key)
        command = page.locator("#command").inner_text()
        assert command.count("--edition " + key) == 2
        assert "--verify-only" in command and "--run --report" in command
        report = root / "checks" / f"{key}.json"
        if followup:
            item = json.loads(report.read_bytes())
            assert item["release"] == ("R10.49.17" if guided else "R10.49.16")
            assert item["schema"] == "autograde.batch-feedback-check.v2"
            assert item["edition"] == key and item["synthetic"] is True and item["production_approved"] is False
            assert all(type(item["metrics"][k]) is int and item["metrics"][k] == 20 for k in FOLLOWUP)
        upload.set_input_files(report)
        expect(result).to_have_attribute("data-state", "ok")
        expect(result).to_contain_text("20명")
        if followup:
            expect(result).to_contain_text("확인")
            expect(result).to_contain_text("코드 비교")
        fits(page)
        edition.select_option("google" if key == "standard" else "standard")
        expect(result).to_have_attribute("data-state", "ready")
        expect(upload).to_have_value("")
        upload.set_input_files(root / "checks" / f"{key}.json")
        expect(result).to_have_attribute("data-state", "warn")
        expect(result).to_contain_text("해당 판")

    source = (root / "checks/standard.json").read_bytes()
    passed = json.loads(source)

    def altered(**changes):
        return json.dumps({**passed, **changes}, sort_keys=True).encode()

    bad = [
        (altered(mode="verify-only"), "파일만"),
        (altered(passed=False, failed_stage="ports"), "18080"),
        (source.replace(b'"passed": true', b'"passed": false, "passed": true'), "형식"),
        (altered(metrics={**passed["metrics"], "acknowledgements": 19}), "형식"),
        (altered(tool_sha256="0" * 64), "형식"),
        (altered(schema="unknown"), "형식"),
        (altered(production_approved=True), "형식"),
        (source[:-8], "형식"),
        (source + b" " * 8193, "형식"),
    ]
    if followup:
        metrics = passed["metrics"]
        prior = {k: v for k, v in metrics.items() if k not in FOLLOWUP}
        bad.extend([
            (altered(schema="autograde.batch-feedback-check.v1"), "형식"),
            (altered(release="R10.49.15"), "형식"),
            (altered(metrics=prior), "형식"),
            (altered(metrics={**metrics, "followup_retries": "20"}), "형식"),
            (altered(metrics={**metrics, "followup_extra": 20}), "형식"),
        ])
        for name in FOLLOWUP:
            bad.append((altered(metrics={**metrics, name: 19}), "형식"))
            bad.append((altered(metrics={k: v for k, v in metrics.items() if k != name}), "형식"))
    if guided:
        # .16 and .17 have the same evidence schema. Test a wrong release
        # independently of the schema, metrics, edition and tool identity.
        bad.append((altered(release="R10.49.16"), "형식"))
    for data, hint in bad:
        # Force a successful reading before each failure. This catches stale
        # positive verdicts even when consecutive warnings have the same text.
        upload.set_input_files(root / "checks/standard.json")
        expect(result).to_have_attribute("data-state", "ok")
        upload.set_input_files({"name": "trial.json", "mimeType": "application/json", "buffer": data})
        expect(result).to_have_attribute("data-state", "warn")
        expect(result).to_contain_text(hint)
        expect(result).not_to_contain_text("시험 통과")
    upload.set_input_files([])
    expect(result).to_have_attribute("data-state", "ready")
    return len(bad) + 2


def check_gallery(page, *, guided=False):
    count = 9 if guided else 7
    expect(page.locator("nav a")).to_have_count(count)
    expect(page.locator("#p4")).to_contain_text("확인했어요")
    if guided:
        expect(page.locator("#p5")).to_contain_text("입력 비교")
        expect(page.locator("#p5 .outputs span")).to_have_text(["입력 A · 40분 → 500원", "입력 B · 41분 → 500원"])
        expect(page.locator("#p6 pre code")).to_have_text("if extra_minutes % 10 != 0:\n    blocks += 1")
        expect(page.locator("#p6 .outputs span")).to_have_text(["입력 A · 40분 → 500원", "입력 B · 41분 → 1,000원"])
        expect(page.locator("#p6")).to_contain_text("제출 전 확인하기")
    for text in ("피드백 이후 변화", "60점에서 100점", "테스트 3과 4", "재제출 대기"):
        expect(page.locator(f"#p{count - 1}")).to_contain_text(text)
    for text in ("코드 비교", "나머지"):
        expect(page.locator(f"#p{count}")).to_contain_text(text)
    assert page.locator("section img").evaluate_all("""(images, count) =>
        images.every(i => i.src.startsWith('data:image/png;base64,') && i.alt.trim()) &&
        new Set(images.map(i => i.src)).size === count""", count)
    for width in (1366, 768, 375, 320):
        page.set_viewport_size({"width": width, "height": 768})
        fits(page)
        for index in range(1, count + 1):
            selector = f"#p{index}"
            page.locator(f'nav a[href="{selector}"]').click()
            assert urlsplit(page.url).fragment == selector[1:]
            expect(page.locator(selector + " h2")).to_be_in_viewport()
            expect(page.locator(selector + " img")).to_be_visible()


def check_workshop(page, root):
    """Open the three-learner exercise and wait for real offline Python grading."""
    link = page.locator("a.primary")
    expect(link).to_have_attribute("href", "faculty/workshop.html")
    with page.context.expect_page() as opened:
        link.click()
    workshop = opened.value
    workshop.wait_for_url((root / "faculty/workshop.html").as_uri())
    workshop.set_viewport_size({"width": 1280, "height": 720})
    assert not workshop.evaluate("navigator.onLine")
    expect(workshop.locator("#teach")).to_be_visible(timeout=60_000)
    expect(workshop.locator("#test-3")).to_have_attribute("aria-pressed", "true")
    expect(workshop.locator("#preview")).to_be_disabled()
    for key in "ABC":
        expect(workshop.locator(f"#seat-{key}")).not_to_be_checked()
    for key in "ABC":
        role = workshop.locator(f"#role-{key}")
        role.click()
        expect(role).to_have_attribute("aria-pressed", "true")
        expect(workshop.locator("#learner")).to_be_visible()
        expect(workshop.locator("#latest")).to_contain_text(re.compile(r"(?<!\d)60\s*점"))
        expect(workshop.locator("#best")).to_have_text("—")
        expect(workshop.locator("#passed")).to_have_text("3 / 5")
        expect(workshop.locator("#outcomes details")).to_have_count(5)
        fits(workshop)
    workshop.close()


def check(root, screenshots, *, faculty=False, followup=False, guided=False):
    followup = followup or guided
    root = root.resolve(strict=True)
    screenshots = screenshots.resolve()
    if not __debug__ or screenshots.is_relative_to(root):
        raise ValueError("Run without -O and write screenshots outside the handoff.")
    screenshots.mkdir(parents=True, exist_ok=True)
    errors = []
    with sync_playwright() as pw, pw.chromium.launch(channel="chrome") as chrome, chrome.new_context(
        offline=True, service_workers="block", locale="ko-KR"
    ) as ctx:
        ctx.on("weberror", lambda _: errors.append("script"))
        ctx.on("console", lambda msg: errors.append("console") if msg.type == "error" else None)
        ctx.on("request", lambda req: errors.append("external") if not req.url.startswith(
            (root.as_uri() + "/", "data:", "blob:")) else None)
        page = ctx.new_page()
        page.goto((root / "START.html").as_uri())
        if followup:
            expect(page.locator("body")).to_contain_text("피드백 이후 변화")
        if faculty:
            expect(page.locator("#report, #result, #command, script, a[href^='operations/']")).to_have_count(0)
            expect(page.locator("footer")).to_contain_text("교수자 전용")
        else:
            expect(page.locator("#result")).to_have_attribute("data-state", "ready")
        links = local_links(page, root)
        assert links == (6 if faculty else 12) + (int(guided) if faculty else 2 * int(guided))
        if guided and not faculty:
            page.locator('a[href="check-files.html"]').click()
            expect(page.locator("#pick")).to_be_enabled()
            assert local_links(page, root) == 2
            page.locator('a[href="START.html"]').click()
            expect(page.locator("#result")).to_have_attribute("data-state", "ready")
        for theme in ("light", "dark"):
            page.emulate_media(color_scheme=theme)
            for width in (1366, 768, 375, 320):
                page.set_viewport_size({"width": width, "height": 768})
                page.evaluate("window.scrollTo(0, 0)")
                fits(page)
                if theme == "light" and width in (1366, 375):
                    height = page.evaluate("document.documentElement.scrollHeight")
                    page.set_viewport_size({"width": width, "height": height})
                    page.screenshot(path=screenshots / f"start-{width}.png")
                    page.set_viewport_size({"width": width, "height": 768})
                if not faculty:
                    page.locator("summary").first.click()
                    expect(page.locator('a[href$="Feedback-Check.pyz"]')).to_be_visible()
                    fits(page)
                    page.locator("summary").first.click()
        rejected = 0 if faculty else check_reports(page, root, followup=followup, guided=guided)
        page.locator('a[href="faculty/feedback.html"]').click()
        page.wait_for_url((root / "faculty/feedback.html").as_uri())
        local_links(page, root)
        captures = 9 if guided else 7 if followup else 5
        expect(page.locator("section img")).to_have_count(captures)
        page.wait_for_function("Array.from(document.images).every(img => img.complete && img.naturalWidth > 0)")
        fits(page)
        if followup:
            check_gallery(page, guided=guided)
        page.locator('a[href="../START.html"]').click()
        if not faculty:
            expect(page.locator("#result")).to_have_attribute("data-state", "ready")
        if guided:
            check_workshop(page, root)
        with ctx.expect_page() as opened:
            page.locator('a[href="faculty/instructor-only/START.html"]' if guided else "a.primary").click()
        lesson = opened.value
        lesson.wait_for_url((root / "faculty/instructor-only/START.html").as_uri())
        lesson.set_viewport_size({"width": 1366, "height": 880})
        lesson.locator("#submit").click()
        expect(lesson.locator("#current")).to_have_text("60점", timeout=20000)
        expect(lesson.locator("#cases details[open] .io pre")).to_have_text(["31","500","0"])
        lesson.locator("#revise").click()
        lesson.locator("#submit").click()
        expect(lesson.locator("#current")).to_have_text("100점", timeout=20000)
        expect(lesson.locator("#previous")).to_have_text("60점")
        expect(lesson.locator("#status")).to_contain_text("+40점")
        lesson.locator("#compare").click()
        expect(lesson.locator("#diff .plus")).to_contain_text("(extra_minutes + 9) // 10")
        lesson.close()
        assert not errors, errors
        return dict(chrome=chrome.version, layouts=8, reports=0 if faculty else 2, rejected=rejected,
                    links=links, captures=captures, offline_grades=[60,100],
                    **({"workshop_grades": [60, 60, 60]} if guided else {}))


def check_faculty(root, screenshots, *, followup=False, guided=False):
    version = "R10.49.17" if guided else "R10.49.16" if followup else "R10.49.15"
    with tempfile.TemporaryDirectory() as td, ZipFile(
            root / f"Autograde-Python-Demo-{version}-Instructor-Only.zip") as archive:
        names = archive.namelist()
        allowed = {"README.md", "SHA256SUMS", "START.html"}
        allowed.update(p.relative_to(root).as_posix() for p in (root / "faculty").rglob("*") if p.is_file())
        assert set(names) == allowed and len(names) == len(allowed)
        checks = archive.read("SHA256SUMS").decode("ascii").splitlines()
        assert len(checks) == len(names) - 1
        for line in checks:
            digest, path = line.split("  ")
            assert digest == sha256(archive.read(path)).hexdigest()
        archive.extractall(td)
        return check(Path(td), screenshots / "faculty", faculty=True, followup=followup, guided=guided)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--screenshots", type=Path, required=True)
    release = parser.add_mutually_exclusive_group()
    release.add_argument("--followup", action="store_true", help="Check the R10.49.16 handoff and v2 evidence")
    release.add_argument("--guided", action="store_true", help="Check the R10.49.17 workshop, walkthrough and v2 evidence")
    args = parser.parse_args()
    options = dict(followup=args.followup, guided=args.guided)
    print(json.dumps(dict(institution=check(args.root, args.screenshots, **options),
                          faculty=check_faculty(args.root, args.screenshots, **options)), sort_keys=True))
