"""Exercise the offline operator viewer against synthetic status files in Chrome."""
from argparse import ArgumentParser
from hashlib import sha256
import json
import os
from pathlib import Path
import sys

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scripts.portal_setup import diagnose, operator_page


WIDTHS = (320, 375, 460, 461, 670, 671, 940, 941, 1280)
TOP = ("status", "backup", "rehearse", "restore")
SIDE = ("report", "save", "practice", "recover")
PRIVATE = "test-do-not-display-private-value"


def sample(area=None, version="R10.49.51"):
    payload = {scope: dict.fromkeys(diagnose.ROUTES, True) for scope in diagnose.AREAS}
    if area:
        payload[area]["api_route"] = False
    alive = dict(running=True, http_server="uvicorn-asgi", processes=dict(portal=11, web=12))
    def execute(action):
        if action == "status":
            return dict(ok=True, result=alive)
        assert action == "check"
        return dict(ok=area is None, result=payload)

    outcome = diagnose.run(Path("/trial"), {}, execute)
    return dict(schema="autograde.operations.v1", release=version, action="status",
                production_approved=False, **outcome)


def alignment(page, width):
    assert page.evaluate("document.documentElement.scrollWidth") == width
    assert page.locator("aside").is_visible() == (width > 940)
    for menu, expected in (("header", TOP), ("aside", SIDE)):
        links = page.locator(menu + " nav a")
        assert links.evaluate_all("links=>links.map(a=>a.hash.slice(1))") == list(expected)
        if menu == "aside" and width <= 940:
            continue
        boxes = links.evaluate_all("links=>links.map(a=>a.getBoundingClientRect().toJSON())")
        assert len({box["y" if menu == "header" else "x"] for box in boxes}) == 1
        assert all(box["width"] >= 44 and box["height"] >= 44 for box in boxes)
        if menu == "header" and width > 940:
            assert boxes[0]["x"] == page.locator("main").bounding_box()["x"]


def navigation(page, url, width, js):
    alignment(page, width)
    page.keyboard.press("Tab")
    expect(page.locator(".skip")).to_be_focused()
    page.keyboard.press("Enter")
    expect(page.locator("main")).to_be_focused()
    for menu in (["header", "aside"] if width > 940 else ["header"]):
        for idx in (1, 2, 3, 0):
            item = page.locator(menu + " nav a").nth(idx)
            item.focus()
            page.keyboard.press("Enter")
            anchor = item.get_attribute("href")
            expect(page).to_have_url(url + anchor)
            expect(page.locator(anchor)).to_be_in_viewport()
            if js:
                for panel, ids in (("header", TOP), ("aside", SIDE)):
                    expect(page.locator(panel + ' nav a[aria-current="location"]')).to_have_attribute(
                        "href", "#" + ids[idx])


def check_file(page, value, expected):
    raw = value if isinstance(value, bytes) else json.dumps(value, ensure_ascii=False).encode()
    page.locator("#file").set_input_files(dict(name=PRIVATE+".json", mimeType="application/json", buffer=raw))
    expect(page.locator("#summary")).to_contain_text(expected)
    assert PRIVATE not in page.locator("body").inner_text()
    assert page.locator("#file").input_value() == ""


def reports(page, path, version):
    with page.expect_file_chooser() as opened:
        page.locator("#choose").click()
    valid = sample(version=version)
    valid["message"] = valid["checks"][0]["label"] = "<img src='https://" + PRIVATE + "'>"
    valid["checks"][1]["message"] = PRIVATE
    saved = path / "synthetic-status.json"
    saved.write_text(json.dumps(valid, ensure_ascii=False))
    try:
        opened.value.set_files(saved)
        expect(page.locator("#summary")).to_contain_text("접속 경로 통과")
    finally:
        saved.unlink()
    expect(page.locator("#total")).to_have_text("16 / 16")
    assert PRIVATE not in page.locator("body").inner_text()
    assert not page.locator("img").count()
    errors = [b"{}", b"{", b"\xff", b"A"*65537, b"", json.dumps(valid).replace(
        '"action":', '"action":"restore", "action":').encode(),
        valid | {"action": "restore"}, valid | {"release": "R10.49.51" if version == "R10.49.52" else "R10.49.52"},
        valid | {"production_approved": True}, valid | {"internal": {"next": True}},
        valid | {"ok": 1}, valid | {"ok": False}, valid | {"code": "other"},
        valid | {"checks": valid["checks"][:-1]}, valid | {"checks": valid["checks"][:8]*2},
        valid | {"https": valid["https"] | {"api": 1}},
        valid | {"https": valid["https"] | {"api": False}},
        valid | {"internal": valid["internal"] | {PRIVATE: True}}]
    for error in errors:
        page.locator("#sample").click()
        expect(page.locator("#total")).to_have_text("15 / 16")
        check_file(page, error, "점검표를 열 수 없습니다")
        expect(page.locator("#details")).to_be_hidden()
        expect(page.locator("#grid .row")).to_have_count(0)
    for code in ("stopped", "control_unavailable", "server_changed", "integrity", "__proto__"):
        data = dict(schema=valid["schema"], release=valid["release"], production_approved=False,
                    code=code, action="status", ok=False, message=PRIVATE)
        check_file(page, data, "판정 보류")
        expect(page.locator("#details")).to_be_hidden()
    check_file(page, sample("internal", version), "내부 서비스 조치 필요")
    expect(page.locator("#local")).to_have_text("7 / 8")
    expect(page.locator("#remote")).to_have_text("8 / 8")
    page.locator("#clear").click()
    expect(page.locator("#choose")).to_be_focused()
    return len(errors)


def main():
    p = ArgumentParser(description=__doc__, allow_abbrev=False)
    p.add_argument("--folder", type=Path, required=True)
    p.add_argument("--release", type=int, choices=(51, 52, 53, 54), default=51)
    p.add_argument("--output", type=Path, required=True)
    args = p.parse_args()
    folder, output = args.folder.resolve(strict=True), args.output.absolute()
    if not __debug__ or output.parent.resolve(strict=True) != output.parent or output.is_relative_to(folder):
        p.error("Use assertions and a fresh folder outside the kit.")
    os.umask(0o077)
    file = folder / "OPERATE.html"
    raw = file.read_bytes()
    edition = f"R10.49.{args.release}"
    assert raw == operator_page.render(edition)
    pin = sha256(raw).hexdigest()
    assert pin + "  OPERATE.html" in (folder / "SHA256SUMS").read_text().splitlines()
    url = file.as_uri()
    errors = []
    output.mkdir(mode=0o700)
    count = invalid = 0
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome", chromium_sandbox=True)
        version = browser.version
        for width in WIDTHS:
            for scheme in ("light", "dark"):
                for js in (True, False):
                    with browser.new_context(locale="ko-KR", offline=True, color_scheme=scheme,
                                             java_script_enabled=js, viewport={"width": width, "height": 900}) as ctx:
                        page = ctx.new_page()
                        page.on("pageerror", lambda error: errors.append(str(error)))
                        page.on("request", lambda req: errors.append("unexpected request") if req.url.split("#")[0] != url else None)
                        page.on("console", lambda msg: errors.append(msg.text) if msg.type == "error" else None)
                        page.goto(url)
                        for href in page.locator("a").evaluate_all("links=>links.map(a=>a.getAttribute('href'))"):
                            if href.startswith("#"):
                                assert page.locator(href).count() == 1
                            else:
                                assert href in {"README.md", "SHA256SUMS"} and (folder / href).is_file()
                        navigation(page, url, width, js)
                        expect(page.locator("#viewer")).to_be_visible(visible=js)
                        if not js:
                            expect(page.locator("noscript p")).to_be_visible()
                        else:
                            if (width, scheme) == (1280, "light"):
                                invalid = reports(page, output, edition)
                            check_file(page, sample("https", edition), "저장한 점검표 · HTTPS 조치 필요")
                            expect(page.locator("#remote")).to_have_text("7 / 8")
                            expect(page.locator("#todo")).to_contain_text("/v1/")
                            page.locator("#matrix summary").click()
                            expect(page.locator(".row")).to_have_count(9)
                            expect(page.get_by_role("cell")).to_have_count(16)
                            expect(page.locator(".failed")).to_have_count(1)
                            alignment(page, width)
                            if (width, scheme) in ((1280, "light"), (320, "dark")):
                                page.evaluate("window.scrollTo(0,0)")
                                page.screenshot(path=output / f"operator-{width}.png")
                        count += 1
                        assert not errors, errors[:1]
        browser.close()
    assert count == 36 and invalid
    report = dict(checks=count, widths=WIDTHS, invalid_cases=invalid, chrome=version, synthetic=True,
                  production_approved=False, external_requests=0, html_sha256=pin, keyboard=True,
                  synchronized_navigation=True, service_probes=False, restored=False, report_matrix=True)
    (output / "report.json").write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
    print(f"Verified {count} views and {invalid} invalid report cases")


if __name__ == "__main__":
    main()
