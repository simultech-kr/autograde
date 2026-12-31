"""Verify the contents and navigation of the faculty-only R10.49.20 delivery offline."""
from argparse import ArgumentParser
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from playwright.sync_api import expect, sync_playwright

REVIEWED = "2a1be02f15859aec3ed282a8eadcdc0506d349454af851c791f6798c5707d710"


def check(archive, output):
    # Only open our reviewed synthetic pages in the local browser.
    with archive.open("rb") as package:
        raw = package.read(56 << 20)
        if package.read(1) or sha256(raw).hexdigest() != REVIEWED:
            raise ValueError("검토한 교수자 ZIP과 일치하지 않습니다.")
    output.mkdir(mode=0o700)
    with TemporaryDirectory() as temp, sync_playwright() as api:
        home = Path(temp) / "수업 자료"
        home.mkdir()
        with ZipFile(BytesIO(raw)) as z:
            for item in z.infolist():
                name = item.filename
                assert name and "\\" not in name and ":" not in name
                path = home / name
                assert path.resolve().is_relative_to(home) and name == path.relative_to(home).as_posix()
                path.parent.mkdir(parents=True, exist_ok=True)
                with path.open("xb") as dest:
                    dest.write(z.read(item))
        files = {f.relative_to(home).as_posix(): sha256(f.read_bytes()).hexdigest()
                 for f in home.rglob("*") if f.is_file()}
        sums = (home / "SHA256SUMS").read_text().splitlines()
        assert len(files) == len(sums) + 1 and all(f"{files[f]}  {f}" in sums for f in files if f != "SHA256SUMS")
        student = {"faculty/student/Autograde-Bicycle.zip", "faculty/student/Autograde-Cafe.zip"}
        assert {f for f in files if f.startswith("faculty/student/")} == student
        browser = api.chromium.launch(channel="chrome")
        ctx = browser.new_context(offline=True, locale="ko-KR", service_workers="block", accept_downloads=True)
        errors = []
        ctx.on("request", lambda req: errors.append("network") if req.url.startswith(("http:", "https:")) else None)
        p = ctx.new_page()
        p.set_default_timeout(7000)
        p.on("console", lambda msg: errors.append(msg.text[:150]) if msg.type == "error" else None)
        p.on("pageerror", lambda exc: errors.append(str(exc)[:150]))
        start = (home / "START.html").as_uri()
        p.goto(start)
        links = p.locator("a").evaluate_all("els=>els.map(e=>e.getAttribute('href'))")
        assert all(link in files for link in links)
        assert set(p.locator("#handout a").evaluate_all("els=>els.map(e=>e.getAttribute('href'))")) == student

        def layout(name, theme, width):
            assert p.evaluate("document.documentElement.scrollWidth <= innerWidth"), (name, theme, width)
            if (theme, width) in {("light", 1366), ("dark", 375), ("light", 320)}:
                p.screenshot(path=output / f"{name}-{width}.png", full_page=True, animations="disabled")

        def choose(key):
            button = p.locator(f'nav [aria-controls="{key}"]')
            button.click()
            expect(button).to_have_attribute("aria-pressed", "true")
            expect(p.locator("main section:visible")).to_have_count(1)
            expect(p.locator("#" + key)).to_be_visible()

        for theme in ("dark", "light"):
            p.emulate_media(color_scheme=theme)
            for width in (320, 375, 768, 1024, 1366):
                p.set_viewport_size({"width": width, "height": 900})
                for version, current, previous in [(1, "60점", "없음"), (2, "100점", "60점"), (3, "60점", "100점")]:
                    p.locator(f'button[data-version="{version}"]').click()
                    expect(p.locator("#grade")).to_have_text(current)
                    expect(p.locator("#best")).to_have_text(previous)
                    expect(p.locator("[data-version][aria-pressed=true]")).to_have_count(1)
                layout("lesson", theme, width)
                choose("handout")
                layout("handout", theme, width)
                choose("checks")
                layout("checks", theme, width)
                p.go_back()
                expect(p.locator("#handout")).to_be_visible()
                choose("lesson")
                p.locator('a[href="review.html"]').click()
                expect(p.locator("img")).to_have_count(3)
                p.wait_for_function("Array.from(document.images).every(img=>img.complete && img.naturalWidth>0)")
                layout("review", theme, width)
                p.locator("header a").click()
                expect(p.locator("#lesson")).to_be_visible()

        downloads = p.locator("a[download]").evaluate_all("links=>links.map(l=>l.getAttribute('href'))")
        assert len(downloads) == 7 and student.issubset(downloads)
        for href in downloads:
            link = p.locator(f'a[href="{href}"]')
            choose(link.evaluate("l=>l.closest('section').id"))
            if not link.is_visible():
                p.locator("#lesson summary").click()
            with p.expect_download() as pending:
                link.click()
            out = pending.value
            assert out.suggested_filename == Path(href).name and not out.failure()
            assert sha256(out.path().read_bytes()).hexdigest() == files[href]
        p.locator('footer a[href="SHA256SUMS"]').click()
        expect(p.locator("body")).to_contain_text(files["START.html"])
        for href in set(links) - set(downloads) - {"SHA256SUMS"}:
            p.goto(start)
            link = p.locator(f'a[href="{href}"]')
            choose(link.evaluate("l=>l.closest('section').id"))
            link.click()
            p.wait_for_url((home / href).as_uri(), wait_until="load")
            expect(p.locator("body")).to_be_visible()
            assert p.title() and len(p.locator("body").inner_text()) > 80
        assert not errors, errors[:3]
        browser.close()
        print(f"PASS · {len(sums)} files, 5 widths × 2 themes × 4 screens, {len(links)} links, "
              f"{len(downloads)} downloads, 2 student ZIPs only, zero external requests")


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--zip", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    check(args.zip, args.output)
