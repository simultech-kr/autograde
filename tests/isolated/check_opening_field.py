"""오프라인 현장 점검의 진단 파일, 유효시간과 이전 기록 분리를 합성 자료로 확인한다."""
from hashlib import sha256
from itertools import product
import json
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

from scripts.build_history_site import MANIFESTS
from tests.isolated.check_inspection_browser import EDITIONS, PLATFORMS, _compact, _report, _ticket
from tests.unit.test_opening_readiness import example


def _diagnostic(page, edition, case):
    row = example()
    row["installation"]["fingerprint"] = MANIFESTS[edition][:16] if case != "wrong" else "0" * 16
    age = {"before": 60_000, "expired": 301_000}.get(case, 0)
    when = page.evaluate("ms => new Date(Date.now() - ms).toISOString()", age)
    row["observed_at"] = when
    data = row["readiness"]
    data["checked_at"] = when
    cards = {card["id"]: card for card in data["checks"]}
    for card in cards.values():
        card["checked_at"] = when
    if case == "pending":
        data.update(state="not_checked", checked_at=None, fresh_for_seconds=0)
    elif case == "basic":
        cards["validation"]["reasons"] = ["image_only"]
    elif case == "warning":
        data.update(state="attention")
        cards["external"].update(state="warning", reasons=["certificate_expiring"])
        cards["backup"].update(state="unknown")
    page.locator("#diagnostic").set_input_files(dict(
        name="operations.json", mimeType="application/json", buffer=json.dumps(row).encode()))
    message = page.locator("#opsMessage")
    expect(message).to_have_attribute("data-tone", "good" if case == "ready" else "issue")
    expected = {"wrong": "지문", "warning": "조치", "basic": "조치", "ready": "7가지"}.get(case, "5분")
    expect(message).to_contain_text(expected)
    count = 7 if case in ("basic", "warning", "ready") else 0
    expect(page.locator("#verifications li")).to_have_count(count)
    assert not any(value in page.locator("#adminProof").inner_text()
                   for value in ("9988776655", "secret.invalid", "private:", MANIFESTS[edition][:16]))
    return when


def _blocked(page):
    expect(page.locator("#readinessPair input[type=checkbox]:enabled")).to_have_count(0)
    expect(page.locator("#readinessPair input:checked")).to_have_count(0)
    expect(page.locator("#verdict")).not_to_have_attribute("data-tone", "good")


def _review(page, report, checked, total):
    with page.expect_download() as pending:
        page.locator("#saveReview").click()
    raw = pending.value.path().read_bytes()
    row = json.loads(raw)
    assert row["edition"] == report["edition"] and len(row["selected"]) == total
    assert row["proof"] == dict(receipt=report["ticket"], checkedAt=report["checked_at"],
                                target=report["target"], readinessAt=checked, checksPassed=True, complete=True)
    assert not any(value in raw for value in (b"9988776655", b"secret.invalid", b"private:", b"diagnostic_id"))
    return raw


def _exercise(page, field, edition, platform, capture):
    page.clock.install()
    page.goto(field + "?platform=" + platform + "#" + edition)
    page.locator("input[value=live]").check()
    report = _report(_ticket(page, edition, "live"), edition, platform)
    page.locator("#reportFile").set_input_files(dict(
        name="inspection.json", mimeType="application/json", buffer=(_compact(report) + "\n").encode()))
    expect(page.locator("#beginWindow")).to_be_enabled()
    for key in ("fileStatus", "packageStatus", "portalStatus", "internalStatus", "httpsStatus"):
        expect(page.locator("#" + key)).to_have_attribute("data-tone", "good")
    picker = page.locator("#diagnostic")
    expect(picker).to_be_disabled()
    boxes = page.locator("#tasks input[type=checkbox]")
    total = boxes.count()
    assert total == (12 if edition == "standard" else 13)
    for index in range(total - 2):
        boxes.nth(index).check()
    _blocked(page)
    page.locator("#beginWindow").click()
    expect(picker).to_be_enabled()
    expect(page.locator("#windowText")).to_contain_text("남음")
    _blocked(page)
    for case in ("before", "pending", "expired", "wrong", "basic", "warning"):
        _diagnostic(page, edition, case)
        _blocked(page)
        if case == "basic":
            expect(page.locator("#verifications")).to_contain_text("예제 채점")
    problems = page.locator("#verifications li[data-tone=issue]")
    expect(problems).to_have_count(2)
    expect(problems.first).to_contain_text("인증서 만료가 임박")
    expect(problems.last).to_contain_text("백업")
    image = page.locator("#adminProof").screenshot(animations="disabled") if capture else None

    for width, theme in product((320, 390, 768, 1280), ("light", "dark")):
        page.set_viewport_size(dict(width=width, height=960))
        page.emulate_media(color_scheme=theme)
        assert page.evaluate("""() => document.documentElement.scrollWidth <= innerWidth &&
              [...document.querySelectorAll("#verifications li, #adminProof .picker")].every(el => {
                  const rect = el.getBoundingClientRect();
                  return rect.width && rect.left >= 0 && rect.right <= innerWidth && el.scrollWidth <= el.clientWidth + 1;
              })""")
    checked = _diagnostic(page, edition, "ready")
    expect(page.locator("#verifications li[data-tone=good]")).to_have_count(7)
    expect(boxes.last).to_be_disabled()
    boxes.nth(total - 2).check()
    boxes.last.check()
    expect(page.locator("#verdict")).to_have_attribute("data-tone", "good")
    raw = _review(page, report, checked, total)

    page.clock.fast_forward(301_000)
    expect(page.locator("#windowText")).to_contain_text("만료")
    expect(picker).to_be_disabled()
    expect(page.locator("#beginWindow")).to_be_enabled()
    _blocked(page)
    expect(page.locator("#tasks input:checked")).to_have_count(total - 2)
    page.clock.fast_forward(601_000)
    expect(page.locator("#reportReference")).to_contain_text("만료")
    expect(page.locator("#beginWindow")).to_be_disabled()
    expect(page.locator("#saveReview")).to_be_disabled()
    expect(page.locator("#tasks input:checked")).to_have_count(0)
    page.locator("#fileReview").set_input_files(dict(
        name="prior.json", mimeType="application/json", buffer=raw))
    expect(page.locator("#reference")).to_be_visible()
    expect(page.locator("#priorItems li")).to_have_count(total)
    expect(page.locator("#tasks input:checked, #tasks input:enabled")).to_have_count(0)
    expect(page.locator("#saveReview")).to_be_disabled()
    _blocked(page)
    for target in ("unavailable", "invalid", edition):
        page.evaluate("v => location.hash = v", target)
        page.wait_for_function("v => location.hash === '#' + v", arg=target)
        if target != edition:
            expect(page.locator("#chooseSite")).to_be_visible()
            expect(page.locator("#tasks input[type=checkbox]")).to_have_count(0)
    expect(page.locator("#tasks input[type=checkbox]")).to_have_count(total)
    expect(page.locator("#diagnostic")).to_be_disabled()
    expect(page.locator("#tasks input:checked, #tasks input:enabled")).to_have_count(0)
    expect(page.locator("#reference")).not_to_be_visible()
    return image


def check(folder: Path, screenshot: Path | None = None) -> dict:
    field = (folder.resolve(strict=True) / "site/START.html").as_uri()
    events, image = [], None
    profiles = 0
    with sync_playwright() as pw, pw.chromium.launch(channel="chrome", chromium_sandbox=True) as browser:
        version = browser.version
        for edition, platform in product(EDITIONS, PLATFORMS):
            context = browser.new_context(offline=True, service_workers="block", accept_downloads=True,
                                          reduced_motion="reduce", locale="ko-KR",
                                          viewport=dict(width=1280, height=960))
            context.set_default_timeout(5000)
            context.on("request", lambda r: events.append("resource") if
                       r.url.split("?")[0] != field and not r.url.startswith("blob:") else None)
            context.on("weberror", lambda _: events.append("error"))
            context.on("console", lambda m: events.append("console") if m.type == "error" else None)
            page = context.new_page()
            page.on("websocket", lambda _: events.append("socket"))
            image = _exercise(page, field, edition, platform, screenshot is not None and not profiles) or image
            assert page.evaluate("""async () => !localStorage.length && !sessionStorage.length &&
                !(await indexedDB.databases()).length && !(await caches.keys()).length""")
            assert len(context.pages) == 1 and not context.cookies()
            context.close()
            profiles += 1
    assert not events, events
    if screenshot:
        assert image
        with screenshot.open("xb") as stream:
            stream.write(image)
    return dict(passed=True, chrome=version, profiles=profiles, synthetic=True, offline=True,
                layouts=profiles * 8, invalid_route_recoveries=profiles, rejected=profiles * 6, reviews=profiles, references=profiles,
                five_minute_expiries=profiles, fifteen_minute_expiries=profiles,
                external_requests=0, client_storage_empty=True, production_approved=False,
                screenshot_sha256=sha256(image).hexdigest() if image else None)
