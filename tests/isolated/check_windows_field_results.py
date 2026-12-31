"""Exercise a packaged RESULTS.html offline with synthetic Windows and WSL2 seat records."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import sys

from playwright.sync_api import expect, sync_playwright


def check(html: Path, screenshots: Path | None = None):
    if screenshots:
        screenshots.mkdir(mode=0o700)
    widths = (1366, 768, 375, 320)
    data = html.read_bytes()
    assert b"@@MODEL@@" not in data and b"@@CSP@@" not in data
    report = dict(synthetic=True, production_approved=False, sha256=sha256(data).hexdigest(), widths=widths)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome")
        page = browser.new_page(offline=True, service_workers="block", locale="ko-KR")
        page.set_default_timeout(5000)
        errors, remote = [], []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.on("request", lambda request: remote.append(request.resource_type)
                if not request.url.startswith("file:") else None)
        page.goto(html.as_uri())
        ui = page.locator
        expect(ui("#setup")).to_be_visible()
        policy = ui('meta[http-equiv="Content-Security-Policy"]').get_attribute("content")
        assert "default-src 'none'" in policy and policy.count("sha256-") == 2
        edition = re.search(r"(R[0-9.]+) · 확장 ([0-9.]+)", ui("#edition").inner_text())
        assert edition
        revision, version = edition.groups()
        report.update(extension=version, revision=revision)

        def layouts(view):
            for width in widths:
                page.set_viewport_size({"width": width, "height": 920})
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), (view, width)
                assert page.evaluate("""id => {
                  const box = name => document.querySelector(name).getBoundingClientRect();
                  const header = box('header .wrap'), area = box(id);
                  return Math.abs(header.left-area.left) < 1 && Math.abs(header.right-area.right) < 1;
                }""", "#setup" if view == "setup" else "#desk")
                assert page.evaluate("""[...document.querySelectorAll('button, input, select, .line')].every(
                  n => !n.clientWidth || (n.scrollWidth <= n.clientWidth + 1 &&
                   (n.tagName !== 'BUTTON' || n.getBoundingClientRect().height >= 44)))"""), (view, width)
                page.emulate_media(color_scheme="dark")
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                assert page.evaluate("getComputedStyle(document.documentElement).colorScheme") == 'dark'
                if width != 375:
                    page.emulate_media(color_scheme="light")
                if screenshots and width in (1366, 375):
                    page.set_viewport_size({"width": width, "height": page.evaluate("document.documentElement.scrollHeight")})
                    page.screenshot(path=screenshots / f"{view}-{width}.png")
                page.emulate_media(color_scheme="light")

        expect(ui("#round")).to_have_value(re.compile("^[A-Z]{6}$"))
        page.keyboard.press("Tab")
        expect(ui("#round")).to_be_focused()
        page.keyboard.press("Tab")
        expect(ui("#generate")).to_be_focused()
        page.keyboard.press("Enter")
        expect(ui("#round")).to_be_focused()
        expect(ui("#round")).to_have_value(re.compile("^[A-Z]{6}$"))
        ui("#round").fill("DEMOAA")
        layouts("setup")
        ui("#round").fill("ab12cd")
        ui("#round").press("Enter")
        expect(ui("#round")).to_be_focused()
        expect(ui("#error")).to_contain_text("대문자")
        ui("#round").fill("DEMOAA")
        for bad in ("", "0", "1.8", "121"):
            ui("#count").fill(bad)
            ui("#count").press("Enter")
            expect(ui("#count")).to_be_focused()
            expect(ui("#error")).to_contain_text("1~120")
        ui("#count").fill("6")
        ui("#portal").fill("http://class.example.edu")
        ui("#begin").click()
        expect(ui("#portal")).to_be_focused()
        ui("#portal").fill("https://CLASS.example.edu:443/")
        for bad in ("", "https://class.example.edu/student", "https://user@school.example.edu",
                    "https://api.example.edu?key=unsafe", "https://class.example.edu"):
            ui("#api").fill(bad)
            ui("#begin").click()
            expect(ui("#api")).to_be_focused()
            expect(ui("#setup")).to_be_visible()
        ui("#api").fill("https://class.example.edu:20000/")
        target = sha256(b"DEMOAA\nhttps://class.example.edu\nhttps://class.example.edu:20000").hexdigest()
        ui("#count").press("Enter")
        expect(ui("#heading")).to_be_focused()
        expect(ui("#target")).to_have_text(target[:12])
        assert "class.example.edu" not in ui("#desk").inner_text()
        expect(ui("#code")).to_have_text("DEMOAA")
        expect(ui("#mode")).to_have_text("Windows 네이티브")
        expect(ui("#missing")).to_have_text("6")
        now = page.evaluate("Date.now()")
        probe = dict.fromkeys(["seat", "python", "portal", "api"], "ok")

        v3 = "· v3" in ui("#edition").inner_text()

        def old_row(seat, offset=0, **extra):
            return dict(dict(schema="autograde.ide-seat.v2", revision=revision, extension=version, target=target,
                             platform="windows-native", round="DEMOAA", seat=seat,
                             started=now - 240000 + offset, finished=now - 180000 + offset,
                             before=probe, submitted=True, faculty=True, between=probe, isolated=True, after=probe), **extra)

        def row(seat, offset=0, **extra):
            value = old_row(seat, offset, **extra)
            if v3:
                if "schema" not in extra:
                    value["schema"] = "autograde.ide-seat.v3"
                value["approved"] = True if value["before"] == probe else None
                active = value["after"] == probe
                for step in ("normalRestore", "checkpoint", "interrupted", "freshStart", "restart",
                             "secondIsolation", "postB", "restored", "final"):
                    default = probe if step in ("restart", "postB", "final") else True
                    value.setdefault(step, default if active else None)
                    active = active and value[step] == default
            return value

        def load(*rows):
            payloads = [
                {"name": f"private-name-{i}.json", "mimeType": "application/json",
                 "buffer": (entry if isinstance(entry, bytes) else
                            (json.dumps(entry, separators=(",", ":")) + "\n").encode())}
                for i, entry in enumerate(rows)
            ]
            with page.expect_file_chooser() as chooser:
                ui("#import").press("Enter")
            assert chooser.value.is_multiple()
            chooser.value.set_files(payloads)
            expect(ui("#transfer")).to_have_text(re.compile("^반영 "))
            expect(ui("#import")).to_be_enabled()
            assert "private-name" not in ui("body").inner_text()
            return ui("#transfer").inner_text()

        if v3:
            assert "v2 기록 제외 1건" in load(old_row(1))
            assert "시각 확인 필요 1건" in load(old_row(1, schema="autograde.ide-seat.v3"))
            expect(ui("#missing")).to_have_text("6")
            assert "반영 1건" in load(row(1, -180000, restored=False))
            expect(ui('[data-seat="1"]')).to_contain_text("중단 직전 저장본 복원 미확인")
            expect(ui("#pass")).to_have_text("0")
            report.update(v2_not_promoted=True, restoration_observation_required=True)
        pending = row(2, between=dict(probe, seat="session_pending"), isolated=None, after=None)
        failed = row(3, submitted=False, faculty=None, between=None, isolated=None, after=None)
        exposed = row(4, isolated=False, after=None)
        network = row(5, before=dict(probe, portal="tls_expired", api="not_found"),
                      submitted=None, faculty=None, between=None, isolated=None, after=None)
        wrong = sha256(b"DEMOAA\nhttps://class.example.edu\nhttps://other.example.edu:20000").hexdigest()
        assert "기관 주소 불일치 1건" in load(row(1, -90000, target=wrong))
        expect(ui("#pass")).to_have_text("0")
        expect(ui('[data-seat="1"]')).to_have_attribute("data-state", "issue")
        assert "시각 확인 필요 2건" in load(row(1, schema="autograde.ide-seat.v1"), row(1, faculty=None))
        faculty = row(3, -90000, faculty=False, between=None, isolated=None, after=None)
        assert "반영 1건" in load(faculty)
        expect(ui('[data-seat="3"]')).to_have_attribute("data-state", "issue")
        expect(ui('[data-seat="3"]')).to_contain_text("교수자")
        first = load(row(1), pending, failed, exposed, network, row(1))
        assert "반영 5건" in first and "중복 제외 1건" in first
        expect(ui("#issue")).to_have_text("4")
        expect(ui("#missing")).to_have_text("1")
        expect(ui("#pass")).to_have_text("1")
        expect(ui('[data-seat="3"]')).to_contain_text("재제출")
        expect(ui('[data-seat="4"]')).to_contain_text("격리")
        ui('[data-seat="2"] button').press("Enter")
        expect(ui("#seat-2")).to_be_visible()
        for part in ("자동 점검", "담당자 확인", "session_pending", "미실시", "직접 삭제"):
            expect(ui("#seat-2")).to_contain_text(part)
        layouts("results")
        assert ui(".print-tip").bounding_box()["width"] >= ui("#seats").bounding_box()["width"] - 1
        ui('[data-seat="2"] button').press("Space")
        expect(ui("#seat-2")).to_be_hidden()
        ui('[data-seat="5"] button').click()
        expect(ui("#seat-5")).to_contain_text("인증서")
        expect(ui("#seat-5")).to_contain_text("/v1/healthz")
        for kind, size in (("pass", 1), ("issue", 4), ("missing", 1)):
            ui(f'[data-filter="{kind}"]').click()
            expect(ui("#seats > li:visible")).to_have_count(size)
        page.emulate_media(media="print")
        expect(ui("#seats > li:visible")).to_have_count(6)
        expect(ui("div.tools")).to_be_hidden()
        expect(ui(".print-tip")).to_be_hidden()
        assert page.pdf(prefer_css_page_size=True).startswith(b"%PDF")
        page.emulate_media(media="screen")
        expect(ui("#seats > li:visible")).to_have_count(1)
        other = load(row(6, platform="wsl2"), row(6, round="DEMOBB"), row(7))
        assert "반영 0건" in other and "범위 제외 3건" in other
        expect(ui('[data-filter="missing"]')).to_have_attribute("aria-pressed", "true")
        expect(ui("#seats > li:visible")).to_have_count(1)
        ui('[data-filter="issue"]').click()
        expect(ui("#seat-5")).to_be_visible()
        duplicate = json.dumps(row(6)).replace('"seat": 6', '"seat": 2, "seat": 6').encode()
        malformed = load(b"{", b" " * 8193, duplicate, row(6, revision="R1"),
                         row(6, extension="0.0.0"), row(6, test="<b>private-test</b>"),
                         row(6, submitted=False), row(6, before=dict(probe, python="invalid-field")),
                         row(6, offset=-36000000), row(6, offset=3600000))
        assert "반영 0건" in malformed and "시각 확인 필요 10건" in malformed
        assert "private-test" not in ui("body").inner_text()
        expect(ui("#missing")).to_have_text("1")
        older = load(row(2, -120000))
        assert "이전 기록 제외 1건" in older
        expect(ui('[data-seat="2"]')).to_have_attribute("data-state", "issue")
        assert "중복 제외 1건" in load(dict(reversed(list(pending.items()))))
        # A newer pass that overlaps a failure cannot erase the disputed result.
        load(row(2, 1000))
        expect(ui('[data-seat="2"]')).to_contain_text("겹칩니다")
        load(row(2, 1000))
        expect(ui('[data-seat="2"]')).to_have_attribute("data-state", "issue")
        load(row(2, 90000), row(3, 90000), row(4, 90000), row(5, 90000), row(6))
        expect(ui("#pass")).to_have_text("6")
        expect(ui("#decision")).to_have_attribute("data-status", "pass")
        # Same time and same answers but different targets cannot count as a duplicate.
        assert "기관 주소 불일치 1건" in load(row(1, target=wrong))
        expect(ui("#pass")).to_have_text("5")
        expect(ui("#decision")).to_have_attribute("data-status", "issue")
        load(row(1, 65000, target=wrong, after=dict(probe, seat="session_pending")))
        expect(ui('[data-seat="1"]')).to_have_attribute("data-state", "issue")
        page.emulate_media(media="print")
        expect(ui('[data-seat="1"] .print-only')).to_be_visible()
        expect(ui('[data-seat="1"] .print-only')).to_contain_text("기관 주소 불일치")
        page.emulate_media(media="screen")
        load(row(1, 130000))
        expect(ui("#pass")).to_have_text("6")
        load(row(1, 65000, target=wrong))
        expect(ui("#pass")).to_have_text("6")
        expect(ui('[data-filter="issue"]')).to_have_attribute("aria-pressed", "true")
        ui('[data-filter="issue"]').click()
        expect(ui("#empty")).to_be_visible()
        page.once("dialog", lambda dialog: dialog.dismiss())
        ui("#change").click()
        expect(ui("#desk")).to_be_visible()
        page.once("dialog", lambda dialog: dialog.accept())
        ui("#change").click()
        expect(ui("#setup")).to_be_visible()
        ui("#platform").select_option("wsl2")
        ui("#count").fill("120")
        ui("#begin").click()
        expect(ui("#mode")).to_have_text("WSL2")
        expect(ui("#missing")).to_have_text("120")
        assert "반영 120건" in load(*(row(i, platform="wsl2") for i in range(1, 121)))
        expect(ui("#pass")).to_have_text("120")
        discrepancy = {"restored": False} if v3 else {"isolated": False, "after": None}
        at_end = row(120, platform="wsl2", **discrepancy)
        load(at_end, row(120, platform="wsl2"))
        expect(ui("#pass")).to_have_text("119")
        expect(ui('[data-seat="120"]')).to_contain_text("겹칩니다")
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        page.evaluate("""() => { const future = Date.now() + 9 * 3600000; Date.now = () => future;
                          window.dispatchEvent(new Event('beforeprint')); }""")
        expect(ui("#pass")).to_have_text("0")
        expect(ui('[data-seat="1"]')).to_contain_text("만료")
        page.reload()
        expect(ui("#setup")).to_be_visible()
        expect(ui("#seats > li")).to_have_count(0)
        assert page.evaluate("!localStorage.length && !sessionStorage.length")
        assert not remote and not errors, (remote, errors)
        report.update(institution_match=True, faculty_check=True, round_address_fingerprint=True,
                      target_change_suspends_prior_pass=True, mismatched_seat_printed=True,
                      margins_aligned=True,
                      network_requests=0, old_report_refused=True)
        report.update(chrome=browser.version, windows_seats=6, wsl2_seats=120, keyboard=True,
                      stale_and_conflict=True, rejected_files=15, themes=["light", "dark"],
                      print_all=True, external_requests=len(remote))
        browser.close()
    return report


if __name__ == "__main__":
    if not __debug__ or not sys.flags.isolated or sys.version_info[:2] != (3, 12):
        raise RuntimeError("Use Python 3.12 -IB")
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("html", type=Path, help="Packaged RESULTS.html")
    parser.add_argument("--screenshots", type=Path, help="Optional new folder for synthetic screenshots")
    args = parser.parse_args()
    print(json.dumps(check(args.html.resolve(strict=True), args.screenshots), indent=2))
