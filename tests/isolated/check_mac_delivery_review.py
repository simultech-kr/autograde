"""Offline Chrome receiving check for the exact pilot handoff and review ZIP."""
from __future__ import annotations

import argparse
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from playwright.sync_api import expect, sync_playwright


REVIEW = "659ca7d1e7856ce22e392e2bda1718e600491720dba10c29903b434e100d3ed5"
PROFESSOR = "db4b411812c13ad00427a90a0184ff765c86a95ea456b99ef80c14a9a75c3b60"


def verified(path, pin):
    data = path.read_bytes()
    if sha256(data).hexdigest() != pin:
        raise ValueError("시험 파일의 버전과 SHA-256을 확인하세요.")
    return BytesIO(data)


def verify(root, files, evidence):
    failures = []
    widths = [320, 375, 768, 1366]
    report = json.loads((root / "delivery.json").read_bytes())
    assert len(report["items"]) == 9 and not report["production_approved"]
    assert len(report["files"]) == 3 and report["files"][0]["sha256"] == PROFESSOR
    for path, pin in report["evidence"].items():
        assert sha256((root / path).read_bytes()).hexdigest() == pin
    damaged = root.parent / "changed.zip"
    data = bytearray(files[-1].read_bytes())
    data[len(data) // 2] ^= 1
    damaged.write_bytes(data)
    partial = root.parent / "partial.zip"
    partial.write_bytes(data[:1024])
    with sync_playwright() as pw, pw.chromium.launch(channel="chrome") as browser, browser.new_context(
            offline=True, accept_downloads=True, locale="ko-KR", service_workers="block") as ctx:
        def inspect(page):
            page.on("pageerror", lambda e: failures.append(str(e)[:80]))
            page.on("console", lambda m: failures.append(m.text[:100]) if m.type == "error" else None)
        ctx.on("page", inspect)
        ctx.on("request", lambda r: failures.append("external") if not r.url.startswith(root.as_uri() + "/") else None)
        page = ctx.new_page()
        page.goto((root / "START.html").as_uri())
        status, save, picker = page.locator("#status"), page.locator("#save"), page.locator("#file")
        expect(save).to_be_hidden()
        expect(page.locator("article")).to_have_count(9)
        for path, expected in zip(files, report["files"], strict=True):
            picker.set_input_files(path)
            expect(status).to_have_attribute("data-state", "ok", timeout=15000)
            with page.expect_download() as event:
                save.click()
            receipt = json.loads(event.value.path().read_bytes())
            assert receipt["file"] == expected["name"] and receipt["sha256"] == expected["sha256"]
            assert receipt["bytes"] == path.stat().st_size == expected["bytes"] and receipt["matched"]
            assert receipt["evaluation_only"] and not any(receipt[k] for k in (
                "production_approved", "license_review_complete", "publisher_verified"))
            assert "private-" not in json.dumps(receipt)
        for width in widths:
            page.set_viewport_size({"width": width, "height": 940})
            page.emulate_media(color_scheme="dark" if width < 400 else "light")
            page.screenshot(path=evidence / f"screen-{width}.png")
            for key, n in [("version", 4), ("notice", 5), ("all", 9)]:
                page.locator(f'[data-filter="{key}"]').click()
                expect(page.locator("article:visible")).to_have_count(n)
                page.locator("details").evaluate_all("els=>els.forEach(x=>x.open=true)")
                assert page.evaluate("document.documentElement.scrollWidth<=innerWidth"), width
                page.locator("details").evaluate_all("els=>els.forEach(x=>x.open=false)")
            page.evaluate("scrollTo(0,0)")
        for path, message in [(damaged, "내용이 다릅니다"), (partial, "크기가 다릅니다")]:
            picker.set_input_files(path)
            expect(status).to_contain_text(message)
            expect(save).to_be_hidden()
        # Hold the successful read until a subsequent file has already failed.
        page.evaluate("""() => {
          const read=File.prototype.arrayBuffer;
          File.prototype.arrayBuffer=function(){
             File.prototype.arrayBuffer=read;
             return new Promise(resolve=>{window.finish=()=>resolve(read.call(this));});
          };
        }""")
        picker.set_input_files(files[-1])
        expect(status).to_have_attribute("data-state", "busy")
        picker.set_input_files(partial)
        page.evaluate("window.finish()")
        page.wait_for_timeout(250)
        expect(status).to_contain_text("크기가 다릅니다")
        expect(save).to_be_hidden()
        page.evaluate("""() => {
          const read=File.prototype.arrayBuffer;
          File.prototype.arrayBuffer=function(){
            File.prototype.arrayBuffer=read;return Promise.reject(Error("test"));
          };
        }""")
        picker.set_input_files(files[-1])
        expect(status).to_contain_text("파일을 확인할 수 없습니다")
        expect(save).to_be_hidden()
        picker.set_input_files(files[-1])
        expect(status).to_have_attribute("data-state", "ok")
        for link in page.locator('a[target="_blank"]').all():
            with ctx.expect_page() as event:
                link.click()
            other = event.value
            other.wait_for_load_state("load")
            assert other.url == (root / link.get_attribute("href")).as_uri()
            assert other.title() and len(other.locator("body").inner_text()) > 100
            other.close()
        for link in page.locator('a[download]').all():
            with page.expect_download() as event:
                link.click()
            assert event.value.path().read_bytes() == (root / link.get_attribute("href")).read_bytes()
        assert not failures, failures
        return dict(passed=True, offline_chrome=browser.version, widths=widths,
                    recipient_files=3, saved_receipts=3, matched_links=6, external_requests=0,
                    same_size_change_rejected=True, truncated_rejected=True, stale_result_discarded=True,
                    retry_after_read_failure=True, review_sha256=REVIEW, professor_sha256=PROFESSOR,
                    production_approved=False, license_review_complete=False)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for option in ("professor", "review", "evidence"):
        parser.add_argument("--" + option, type=Path, required=True)
    args = parser.parse_args()
    args.evidence.mkdir(mode=0o700, exist_ok=False)
    with TemporaryDirectory() as temp:
        base = Path(temp).resolve()
        root = base / "review"
        with ZipFile(verified(args.review, REVIEW)) as z:
            z.extractall(root)
        paths = [args.professor]
        with ZipFile(verified(args.professor, PROFESSOR)) as z:
            for number, name in enumerate(sorted(k for k in z.namelist() if k.endswith(".zip"))):
                path = base / f"private-{number}.zip"
                path.write_bytes(z.read(name))
                paths.append(path)
        result = verify(root, paths, args.evidence)
    (args.evidence / "browser.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result))


if __name__ == "__main__":
    main()
