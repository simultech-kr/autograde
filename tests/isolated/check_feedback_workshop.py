"""Exercise the standalone faculty workshop in actual offline Chrome.

Use a SHA-256 received independently from the reviewed build. Supply a new
screenshot directory. Only the verified page is copied to the scratch folder.
No account, server, real roster, extension or remote browser is involved.
"""
from __future__ import annotations

import argparse
from hashlib import sha256 as digest
import json
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory
from urllib.parse import unquote, urlsplit

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts.prepare_offline_classroom import Stop, local
finally:
    sys.path.pop(0)


HINT = "31분과 41분을 비교하세요. 남은 1분은 어떤 구간에 들어갈까요?"
DRAFT_B = "# 학생 B의 임시 코드\nprint(12345)"
PARTIAL = "blocks = extra_minutes // 10"
FIXED = "blocks = (extra_minutes + 9) // 10"
MARKS = re.compile(r"(?<!\d)(?:63|125|[23],?000)(?!\d)|PRIVATE_HIDDEN")
WAIT = 60_000
VIEWPORTS = ((1366, 880), (1280, 720), (768, 880), (375, 880), (320, 880))
# Observe the actual runner without replacing its scoring or worker methods.
FRAMES = """() => {
  if (window !== window.top) return;
  const jobs = window.workshopFrames = [];
  window.workshopPeak = 0;
  new MutationObserver(mutations => {
    for (const m of mutations) for (const el of m.addedNodes)
      if (el.nodeName === 'IFRAME') jobs.push(el.getAttribute('sandbox'));
    window.workshopPeak = Math.max(window.workshopPeak,document.querySelectorAll("iframe").length);
  }).observe(document, {childList:true,subtree:true});
}"""


def _verified(page: Path, expected: str) -> bytes:
    if not __debug__:
        raise ValueError("검사 중에는 Python 최적화 옵션을 끄세요.")
    if not re.fullmatch("[0-9a-f]{64}", expected):
        raise ValueError("별도로 확인한 SHA-256 검증값을 입력하세요.")
    raw = local(page, 32 << 20)
    if digest(raw).hexdigest() != expected:
        raise ValueError("시연 파일의 SHA-256 검증값이 다릅니다.")
    return raw


def _no_storage(page):
    assert page.evaluate("""() => {
        try {return !localStorage.length && !sessionStorage.length}
        catch (e) {return e.name === 'SecurityError'}
    }""")
    assert not page.context.cookies()


def _no_frames(page, minimum):
    expect(page.locator("iframe")).to_have_count(0, timeout=WAIT)
    jobs = page.evaluate("window.workshopFrames")
    assert len(jobs) >= minimum and all(mode == "allow-scripts" for mode in jobs), jobs
    assert page.evaluate("window.workshopPeak") <= 2
    return len(jobs)


def _ready(page):
    assert not page.evaluate("navigator.onLine")
    expect(page.locator("#teach:not([hidden])")).to_be_visible(timeout=WAIT)
    for key in "ABC":
        expect(page.locator(f"#seat-{key}")).not_to_be_checked()
    expect(page.locator("#preview")).to_be_disabled()
    assert HINT not in page.locator("#message").input_value()
    return _no_frames(page, 5)


def _score(page, latest, best=None):
    expect(page.locator("#latest")).to_contain_text(re.compile(fr"(?<!\d){latest}\s*점"), timeout=WAIT)
    expect(page.locator("#best")).to_have_text("—" if best is None else f"{best}점")
    expect(page.locator("#passed")).to_have_text(f"{latest // 20} / 5")
    expect(page.locator("#outcomes details")).to_have_count(5)
    # Case titles and hints are allowed, private raw examples are not.
    assert not MARKS.search(page.locator("#outcomes").text_content())


def _role(page, key):
    page.locator(f"#role-{key}").click()
    if key == "teacher":
        expect(page.locator("#learner")).to_be_hidden()
        page.locator("#tab-follow").click()
        expect(page.locator("#follow")).to_be_visible()
    else:
        expect(page.locator("#learner")).to_be_visible()
        expect(page.locator("#teach")).to_be_hidden()
        expect(page.locator("#follow")).to_be_hidden()


def _capture(page, output, name, *, dialog):
    # Capture one native viewport. Stitched full-page output on Chrome 159
    # can repeat the first tile and omit everything below the fold.
    viewport = page.viewport_size
    width = viewport["width"]
    try:
        if not dialog and width == 1280:
            # Keep the projector viewport at 720px. Growing it would switch
            # the CSS out of the compact layout before the screenshot.
            page.evaluate("window.scrollTo(0, 0)")
        elif not dialog:
            height = page.evaluate("document.documentElement.scrollHeight")
            page.set_viewport_size({"width": width, "height": height})
            page.evaluate("window.scrollTo(0, 0)")
            assert page.evaluate("document.documentElement.scrollHeight <= innerHeight")
        page.screenshot(path=output / f"{name}-{width}.png")
    finally:
        page.set_viewport_size(viewport)


def _layouts(page, output, name, *, dialog=False):
    colors = set()
    for theme in ("light", "dark"):
        page.emulate_media(color_scheme=theme)
        colors.add(page.evaluate("getComputedStyle(document.body).backgroundColor"))
        for width, height in VIEWPORTS:
            page.set_viewport_size({"width": width, "height": height})
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), (name, theme, width)
            if width == 1280 and name in {"teach", "student", "result"}:
                primary = "#preview" if name == "teach" else "#submit"
                assert page.locator(primary).evaluate(
                    "element => element.getBoundingClientRect().bottom + scrollY <= innerHeight"
                ), (name, theme, "primary action below projector viewport")
            assert page.locator("button:visible, summary:visible, .seat:visible").evaluate_all(
                "items => items.every(item => item.getBoundingClientRect().height >= 44)"
            ), (name, theme, width, "touch target")
            if dialog:
                assert page.locator("dialog[open]").evaluate("d => d.scrollWidth <= d.clientWidth + 1")
            if (theme, width) in (("light", 1366), ("light", 1280), ("dark", 375)):
                _capture(page, output, name, dialog=dialog)
    assert len(colors) == 2, "밝은 화면과 어두운 화면이 같습니다."
    page.emulate_media(color_scheme="light")
    page.set_viewport_size({"width": 1366, "height": 880})
    return len(colors) * len(VIEWPORTS)


def _publish(page, output):
    get = page.locator
    get("#tab-follow").click()
    expect(get("#total")).to_have_text("0")
    get("#next").click()
    expect(get("#teach")).to_be_visible()
    get("#test-1").click()
    for key in "ABC":
        expect(get(f"#seat-{key}")).to_be_disabled()
    get("#test-3").click()
    suggestion = get("#message").input_value()
    assert suggestion.strip()
    get("#seat-A").check()
    get("#seat-C").check()
    get("#message").fill("    ")
    expect(get("#preview")).to_be_disabled()
    get("#message").fill("가" * 1001)
    expect(get("#preview")).to_be_disabled()
    expect(get("#message")).to_have_attribute("aria-invalid", "true")
    get("#message").fill(HINT)
    get("#suggest").click()
    expect(get("#suggest-dialog")).to_be_visible()
    page.keyboard.press("Escape")
    expect(get("#message")).to_have_value(HINT)
    get("#suggest").click()
    get("#confirm-suggestion").click()
    expect(get("#message")).to_have_value(suggestion)
    get("#message").fill(HINT)
    get("#test-4").click()
    expect(get("#seat-A")).not_to_be_checked()
    expect(get("#preview")).to_be_disabled()
    assert not MARKS.search(get("#examples").text_content())
    get("#test-3").click()
    expect(get("#seat-A")).to_be_checked()
    expect(get("#message")).to_have_value(HINT)
    get("#preview").click()
    preview = get("#confirm-note")
    expect(preview).to_be_visible()
    expect(preview).to_contain_text(HINT)
    expect(preview).to_contain_text("C")
    get("#correct").click()
    expect(preview).to_be_hidden()
    expect(get("#message")).to_have_value(HINT)
    get("#seat-C").uncheck()
    get("#seat-B").check()
    get("#preview").click()
    expect(preview).to_contain_text(HINT)
    for key in "AB":
        expect(preview).to_contain_text(key)
    assert not re.search(r"학생\s*C", preview.inner_text())
    views = _layouts(page, output, "preview", dialog=True)
    page.keyboard.press("Escape")
    expect(preview).to_be_hidden()
    expect(get("#seat-B")).to_be_checked()
    get("#preview").click()
    get("#publish").click()
    expect(preview).to_be_hidden()
    expect(get("#follow")).to_be_visible()
    for key in "AB":
        expect(get(f"#row-{key}")).to_be_visible()
    expect(get("#row-C")).to_have_count(0)
    get("#tab-teach").click()
    for key in "AB":
        expect(get(f"#seat-{key}")).to_be_disabled()
    expect(get("#seat-C")).to_be_enabled()
    expect(get("#preview")).to_be_disabled()
    return views


def _no_note(page):
    expect(page.locator("#student-note")).to_be_hidden()
    expect(page.locator("#student-note")).to_be_empty()
    expect(page.locator("#ack")).to_be_hidden()
    assert HINT not in page.locator("#learner").inner_text()


def _notes(page):
    get = page.locator
    _role(page, "B")
    expect(get("#student-note")).to_contain_text(HINT)
    expect(get("#ack")).to_be_enabled()
    _score(page, 60)
    initial = get("#code").input_value()
    assert PARTIAL in initial
    get("#code").fill(DRAFT_B)
    _role(page, "C")
    _no_note(page)
    _score(page, 60)
    expect(get("#code")).to_have_value(initial)
    _role(page, "A")
    expect(get("#code")).to_have_value(initial)
    expect(get("#student-note")).to_contain_text(HINT)
    get("#ack").click()
    expect(get("#ack:visible:enabled")).to_have_count(0)
    _score(page, 60)
    public = get("#outcomes").inner_text()
    assert "31" in public and "500" in public
    _role(page, "B")
    expect(get("#code")).to_have_value(DRAFT_B)
    expect(get("#ack")).to_be_enabled()
    _role(page, "A")
    expect(get("#ack:visible:enabled")).to_have_count(0)
    expect(get("#code")).to_have_value(initial)
    return initial



def _cancel(page, initial, jobs):
    get = page.locator
    get("#code").fill("")
    expect(get("#submit")).to_be_disabled()
    interrupted = "for _ in range(5000000):\n    pass\nprint(0)\n"
    get("#code").fill(interrupted)
    get("#submit").click()
    page.wait_for_function("document.querySelector('iframe[sandbox]') !== null")
    expect(get("#submit")).to_be_disabled()
    expect(get("#history")).to_be_disabled()
    expect(get("#trial")).to_be_disabled()
    get("#stop").click()
    expect(get("#submit")).to_be_enabled()
    expect(get("#stop")).to_be_hidden()
    expect(get("#code")).to_have_value(interrupted)
    _score(page, 60)
    jobs = _no_frames(page, jobs + 1)
    # Exercise the runner's real deadline and teardown. Do not mock time.
    # Each input runs in an isolated worker, never in the host interpreter.
    loop = "while True:\n    pass\n"
    get("#code").fill(loop)
    get("#submit").click()
    expect(get("#execution")).to_contain_text("채점을 마치지 못했습니다", timeout=30_000)
    _score(page, 60)
    expect(get("#code")).to_have_value(loop)
    expect(get("#submit")).to_be_enabled()
    jobs = _no_frames(page, jobs + 2)
    get("#discard").click()
    get("#confirm-discard").click()
    expect(get("#code")).to_have_value(initial)
    expect(get("#fix")).to_be_enabled()
    return jobs


def _trial(page, output, jobs, *, corrected=False):
    """Compare two public examples using the current draft before grading it."""
    get = page.locator
    dialog = get("#practice")
    draft = get("#code").input_value()
    get("#trial").click()
    expect(dialog).to_be_visible()
    expect(get("#pair-0")).to_have_attribute("aria-pressed", "true")
    if not corrected:
        for index in (1, 2, 0):
            pair = get(f"#pair-{index}")
            pair.click()
            expect(pair).to_have_attribute("aria-pressed", "true")
        assert _no_frames(page, jobs) == jobs
        get("#run-trial").click()
        page.wait_for_function("document.querySelector('iframe[sandbox]') !== null")
        get("#trial-stop").click()
        expect(get("#run-trial")).to_be_enabled()
        expect(get("#trial-tally")).to_contain_text("중지")
        expect(get("#trial-result")).to_be_empty()
        jobs = _no_frames(page, jobs + 1)
        get("#run-trial").click()
        page.wait_for_function("document.querySelector('iframe[sandbox]') !== null")
        page.keyboard.press("Escape")
        expect(dialog).to_be_hidden()
        jobs = _no_frames(page, jobs + 1)
        expect(get("#trial-tally")).to_be_empty()
        get("#trial").click()
        expect(dialog).to_be_visible()
    expect(get("#pair-0")).to_have_attribute("aria-pressed", "true")
    assert _no_frames(page, jobs) == jobs
    get("#run-trial").click()
    matched = 2 if corrected else 1
    expect(get("#trial-tally")).to_contain_text(f"{matched} / 2 일치", timeout=WAIT)
    assert _no_frames(page, jobs + 2) == jobs + 2
    jobs += 2
    lines = get("#trial-result .trial-line")
    expect(lines).to_have_count(2)
    for index, expected in enumerate((500, 1000)):
        expect(lines.nth(index)).to_contain_text(f"{40 + index}분")
        expect(lines.nth(index)).to_contain_text(f"기대 {expected}")
        expect(lines.nth(index)).to_contain_text(f"내 출력 {expected if corrected else 500}")
    views = 0 if corrected else _layouts(page, output, "practice", dialog=True)
    for index, count in ((1, matched), (2, 2)):
        get(f"#pair-{index}").click()
        expect(get("#trial-result")).to_be_empty()
        get("#run-trial").click()
        expect(get("#trial-tally")).to_contain_text(f"{count} / 2 일치", timeout=WAIT)
        assert _no_frames(page, jobs + 2) == jobs + 2
        jobs += 2
    page.keyboard.press("Escape")
    expect(dialog).to_be_hidden()
    expect(get("#code")).to_have_value(draft)
    _score(page, 60)
    get("#history").click()
    expect(get("#versions summary")).to_have_count(1)
    expect(get("#versions summary")).to_contain_text("1차 60점")
    page.keyboard.press("Escape")
    return jobs, views


def _follow(page, output, change, after):
    get = page.locator
    _role(page, "teacher")
    expect(get("#row-A")).to_contain_text(change)
    expect(get("#stats strong")).to_have_text(["2명", "1명", "1명"])
    expect(get("#row-A")).to_contain_text("확인 완료")
    expect(get("#row-B")).to_contain_text("미확인")
    expect(get("#row-B")).to_contain_text("재제출 대기")
    expect(get("#row-C")).to_have_count(0)
    get("#waiting").click()
    expect(get("#row-A")).to_be_hidden()
    expect(get("#row-B")).to_be_visible()
    expect(get("#next")).to_contain_text("학생 B")
    get("#waiting").click()
    get("#compare-A").click()
    expect(get("#comparison")).to_be_visible()
    expect(get("#change-tests")).to_contain_text(HINT)
    expect(get("#diff .remove").filter(has_text=PARTIAL)).to_have_count(1)
    expect(get("#diff .add").filter(has_text=after)).to_have_count(1)
    views = _layouts(page, output, "compare", dialog=True) if after == FIXED else 0
    page.keyboard.press("Escape")
    expect(get("#comparison")).to_be_hidden()
    return views


def _retry(page, output, initial, jobs):
    get = page.locator
    jobs, views = _trial(page, output, jobs)
    get("#code").fill("print('개인 초안')")
    get("#discard").click()
    page.keyboard.press("Escape")
    expect(get("#code")).to_have_value("print('개인 초안')")
    get("#discard").click()
    get("#confirm-discard").click()
    expect(get("#code")).to_have_value(initial)
    get("#fix").click()
    expect(get("#code")).to_have_value(initial.replace(PARTIAL, FIXED))
    jobs, _ = _trial(page, output, jobs, corrected=True)
    get("#submit").click()
    _score(page, 100, 60)
    jobs = _no_frames(page, jobs + 5)
    views += _layouts(page, output, "result")
    views += _follow(page, output, "40점 상승", FIXED)
    views += _layouts(page, output, "follow")
    _role(page, "A")
    # One correct public output, private runtime failure and private output.
    # Teacher change is relative to the commented attempt, not the best one.
    get("#code").fill(
        'n = int(input())\n'
        'marker = "PRIVATE" + "_HIDDEN"\n'
        'if n > 100: raise ValueError(marker)\n'
        'print(marker if n > 55 else 0)\n'
    )
    get("#submit").click()
    _score(page, 20, 100)
    jobs = _no_frames(page, jobs + 5)
    get("#history").click()
    expect(get("#attempts")).to_be_visible()
    for score in (60, 100, 20):
        expect(get("#versions")).to_contain_text(f"{score}점")
    assert "PRIVATE_HIDDEN" not in get("#versions").text_content()
    page.keyboard.press("Escape")
    _follow(page, output, "40점 하락", "n = int(input())")
    _role(page, "B")
    expect(get("#code")).to_have_value(DRAFT_B)
    expect(get("#ack")).to_be_enabled()
    _score(page, 60)
    # The existing target must be cleared after a new submission, including
    # when the same criterion still fails.
    _role(page, "teacher")
    get("#tab-teach").click()
    get("#seat-C").check()
    _role(page, "C")
    _no_note(page)
    get("#submit").click()
    expect(get("#outcome-title")).to_contain_text("2차", timeout=WAIT)
    _score(page, 60, 60)
    jobs = _no_frames(page, jobs + 5)
    get("#role-teacher").click()
    expect(get("#seat-C")).not_to_be_checked()
    expect(get("#preview")).to_be_disabled()
    _role(page, "B")
    return jobs, views


def _reset_and_reload(page, initial, jobs):
    get = page.locator
    get("#reset").click()
    expect(get("#reset-dialog")).to_be_visible()
    page.keyboard.press("Escape")
    expect(get("#code")).to_have_value(DRAFT_B)
    get("#reset").click()
    get("#confirm-reset").click()
    reset_jobs = _ready(page)
    assert reset_jobs >= jobs + 5
    for key in "ABC":
        _role(page, key)
        _no_note(page)
        expect(get("#code")).to_have_value(initial)
        _score(page, 60)
    _role(page, "teacher")
    expect(get("#total")).to_have_text("0")
    get("#tab-teach").click()
    get("#seat-B").check()
    get("#message").fill(HINT)
    get("#preview").click()
    get("#publish").click()
    _role(page, "B")
    expect(get("#student-note")).to_contain_text(HINT)
    get("#code").fill(DRAFT_B)
    _no_storage(page)
    page.reload()
    reload_jobs = _ready(page)
    expect(get("#total")).to_have_text("0")
    _role(page, "B")
    expect(get("#code")).to_have_value(initial)
    _no_note(page)
    _score(page, 60)
    _no_storage(page)
    return reset_jobs + reload_jobs


def exercise(page, output):
    get = page.locator
    jobs = _ready(page)
    expect(get("#test-3")).to_have_attribute("aria-pressed", "true")
    get("#notices").click()
    expect(get("#workshop-notices details")).to_have_count(14)
    page.keyboard.press("Escape")
    expect(get("#workshop-notices")).to_be_hidden()
    views = _layouts(page, output, "teach")
    views += _publish(page, output)
    initial = _notes(page)
    views += _layouts(page, output, "student")
    jobs = _cancel(page, initial, jobs)
    jobs, additional = _retry(page, output, initial, jobs)
    frames = _reset_and_reload(page, initial, jobs)
    return {
        "offline": True, "synthetic_only": True, "official_grades": False,
        "layouts": views + additional, "isolated_frames": frames, "notices": 14,
        "selected": ["A", "B"], "excluded": ["C"], "drafts_isolated": True,
        "practice_matches": [1, 2], "practice_added_attempts": 0, "practice_cancelled": ["stop", "escape"],
        "cancelled": True, "timeout_recovered": True, "scores": [60, 100, 20], "previous_best": [60, 100],
        "relative_to_feedback": [40, -40], "reset_and_reload": True,
    }


def check(page: Path, sha256: str, screenshots: Path):
    raw = _verified(page, sha256)
    if screenshots.absolute() != screenshots.resolve():
        raise ValueError("연결 경로가 아닌 새 캡처 폴더를 지정하세요.")
    screenshots.mkdir(parents=True, mode=0o700, exist_ok=False)
    faults = []
    with TemporaryDirectory(prefix="workshop-") as tmp:
        source = Path(tmp).resolve() / "교수자 실습.html"
        source.write_bytes(raw)
        uri = source.as_uri()

        def observe(request):
            parsed = urlsplit(request.url)
            if parsed.scheme in {"blob", "data", "about"}:
                return
            if parsed.scheme != "file" or unquote(request.url) != unquote(uri):
                faults.append(f"unexpected {parsed.scheme} request")

        with sync_playwright() as pw, pw.chromium.launch(channel="chrome", chromium_sandbox=True) as chrome:
            with chrome.new_context(
                offline=True, service_workers="block", accept_downloads=False,
                locale="ko-KR", viewport={"width": 1366, "height": 880},
            ) as context:
                context.on("request", observe)
                tab = context.new_page()
                tab.set_default_timeout(7500)
                tab.on("pageerror", lambda error: faults.append(str(error)[:300]))
                tab.on("popup", lambda _: faults.append("popup"))
                tab.on("download", lambda _: faults.append("download"))
                tab.on("websocket", lambda _: faults.append("websocket"))
                tab.add_init_script(script="(" + FRAMES + ")()")
                tab.goto(uri)
                result = exercise(tab, screenshots)
                assert not faults, faults
                return dict(result, chrome=chrome.version, sha256=sha256, passed=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--page", type=Path, required=True)
    parser.add_argument("--sha256", required=True)
    parser.add_argument("--screenshots", type=Path, required=True)
    args = parser.parse_args()
    try:
        summary = check(args.page, args.sha256, args.screenshots)
    except (OSError, ValueError, Stop) as exc:
        parser.error(str(exc))
    print(json.dumps(summary, ensure_ascii=False))

