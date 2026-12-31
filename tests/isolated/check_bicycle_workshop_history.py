"""Exercise unsaved edits, history, restart and keyboard access in the offline workshop.

Usage: python -IB tests/isolated/check_bicycle_workshop_history.py FILE.html
"""
from argparse import ArgumentParser
from pathlib import Path

from playwright.sync_api import expect, sync_playwright


FLOOR = "extra_minutes // 15"
CEILING = "(extra_minutes + 14) // 15"
MARKUP = '<mark id="workshop-literal">연습</mark>'


def _run(page, scores, shortcut=None):
    get = page.locator
    number = len(scores)
    print(f"Attempt {number}: {scores[-1]} points", flush=True)
    if shortcut:
        get("#source").press(shortcut)
    else:
        get("#run").press("Enter")
    expect(get("#stop")).to_be_focused()
    expect(get("#source")).not_to_be_editable()
    expect(get("#load")).to_be_disabled()
    expect(get("#reset")).to_be_disabled()
    page.wait_for_function("n => document.querySelector('#recordNumber').textContent === String(n)",
                           arg=number, timeout=75_000)
    expect(get("#rightTitle")).to_be_focused()
    expect(get("#source")).to_be_editable()
    expect(get("#dirty")).to_be_hidden()
    expect(get("#problem")).to_be_hidden()
    expect(get("#results")).to_be_visible()
    expect(get("#score")).to_have_text(str(scores[-1]))
    expect(get("#historyCount")).to_have_text(str(number))
    best = f"{max(scores[:-1])}점" if number > 1 else "없음"
    expect(get("#best")).to_have_text(best)
    expect(get("#live")).to_contain_text(f"이전 최고 {best}")
    expect(get("iframe")).to_have_count(0)


def _compare(page, scores):
    get = page.locator
    get("#compareNow").press("Enter")
    expect(get("#historyTitle")).to_be_focused()
    expect(get("#records button")).to_have_count(len(scores))
    expect(get("#older")).to_have_value(str(max(1, len(scores) - 1)))
    expect(get("#newer")).to_have_value(str(len(scores)))
    if len(scores) == 1:
        expect(get("#delta")).to_contain_text(f"첫 풀이 {scores[0]}점")
    else:
        delta = scores[-1] - scores[-2]
        sign = "+" if delta > 0 else "−"
        expect(get("#delta")).to_have_text(f"{scores[-2]}점 → {scores[-1]}점 · {sign}{abs(delta)}점")
    # Historical best belongs to the selected attempt, even after a later 100.
    for index, points in enumerate(scores):
        best = f"{max(scores[:index])}점" if index else "없음"
        row = get("#records > div").nth(len(scores) - 1 - index)
        expect(row.locator("span").nth(1)).to_have_text(f"{points}점")
        expect(row).to_contain_text(f"이전 최고 {best}")


def _back(page):
    page.locator("[data-panel=work]").press("Enter")
    expect(page.locator("#topic")).to_be_focused()


def _repair(page, corrected):
    get = page.locator
    get("#locate").press("Enter")
    expect(get("#source")).to_be_focused()
    assert get("#source").evaluate("el => el.value.slice(el.selectionStart, el.selectionEnd)") == FLOOR
    get("#repair").press("Enter")
    expect(get("#dismiss")).to_be_focused()
    page.keyboard.press("Tab")
    expect(get("#applyRepair")).to_be_focused()
    page.keyboard.press("Enter")
    expect(get("#run")).to_be_focused()
    expect(get("#source")).to_have_value(corrected)
    expect(get("#dirty")).to_be_visible()
    expect(get("#score")).to_have_text("60")


def _empty(page, initial):
    get = page.locator
    expect(get("#source")).to_have_value(initial)
    expect(get("#historyCount")).to_have_text("0")
    expect(get("#recordNumber")).to_have_text("0")
    expect(get("#prediction")).to_be_visible()
    expect(get("#results")).to_be_hidden()
    get("[data-panel=compare]").press("Enter")
    expect(get("#firstTime")).to_be_visible()
    expect(get("#history")).to_be_hidden()
    expect(get("#records button")).to_have_count(0)
    for selector in ("#before", "#after", "#delta", "#feedback", "#best"):
        expect(get(selector)).to_have_text("")
    _back(page)


def exercise(page):
    get = page.locator
    edit = get("#source")
    expect(edit).to_be_editable()
    initial = edit.input_value()
    assert initial.count(FLOOR) == 1
    corrected = initial.replace(FLOOR, CEILING)
    scores = [60, 100, 60, 0, 100]
    _run(page, scores[:1], "Control+Enter")
    _compare(page, scores[:1])
    _back(page)
    _repair(page, corrected)
    _run(page, scores[:2])
    _compare(page, scores[:2])
    expect(get("#before .minus")).to_contain_text(FLOOR)
    expect(get("#after .plus")).to_contain_text(CEILING)
    _back(page)

    # Reloading the original after a perfect result must not rewrite history.
    get("#load").press("Enter")
    get("#partial").press("Enter")
    expect(edit).to_be_focused()
    expect(edit).to_have_value(initial)
    expect(get("#dirty")).to_be_visible()
    _run(page, scores[:3], "Meta+Enter")
    _compare(page, scores[:3])
    get("#older").select_option("1")
    expect(get("#delta")).to_contain_text("점수 변화 없음")
    expect(get("#compareHelp")).to_contain_text("같은 코드")
    get("#newer").select_option("1")
    expect(get("#delta")).to_contain_text("같은 회차")
    get("#newer").select_option("2")
    expect(get("#delta")).to_contain_text("+40점")
    expect(get("#compareHelp")).to_contain_text("2회차의 이전 최고 60점")
    get("#records button").first.press("Enter")
    expect(get("#older")).to_be_focused()
    expect(get("#delta")).to_contain_text("−40점")
    _back(page)

    # A repair is still an ungraded change. Cancelling then retrying must
    # protect it and must not create an extra record.
    _repair(page, corrected)
    for accept in (False, True):
        get("#load").press("Enter")
        get("#partial").press("Enter")
        expect(get("#confirmReplace")).to_be_visible()
        if accept:
            get("#confirmReplace").press("Enter")
            expect(edit).to_be_focused()
            expect(edit).to_have_value(initial)
        else:
            page.keyboard.press("Escape")
            expect(get("#load")).to_be_focused()
            expect(edit).to_have_value(corrected)
        expect(get("#historyCount")).to_have_text("3")

    broken = initial.replace("def rental_fee(minutes):", "def rental_fee(minutes)")
    assert broken != initial
    edit.fill(broken)
    _run(page, scores[:4])
    expect(get("#feedback")).to_contain_text("SyntaxError")
    get("#locate").press("Enter")
    expect(edit).to_be_focused()
    assert edit.evaluate("el => el.value.slice(el.selectionStart, el.selectionEnd)") == broken.splitlines()[0]
    unsaved = broken + "# 아직 채점하지 않은 수정\n"
    edit.fill(unsaved)
    _compare(page, scores[:4])
    get("#older").select_option("4")
    get("#newer").select_option("2")
    expect(get("#delta")).to_have_text("0점 → 100점 · +100점")
    expect(get("#before")).to_contain_text("def rental_fee(minutes)")
    expect(get("#after")).to_contain_text(CEILING)
    get("#resume").press("Enter")
    expect(get("#confirmReplace")).to_be_visible()
    get("#popup").get_by_role("button", name="취소", exact=True).press("Enter")
    expect(get("#resume")).to_be_focused()
    expect(edit).to_have_value(unsaved)
    get("#resume").press("Enter")
    get("#confirmReplace").press("Enter")
    expect(edit).to_be_focused()
    expect(edit).to_have_value(corrected)
    expect(get("#dirty")).to_be_visible()
    expect(get("#score")).to_have_text("0")
    _run(page, scores, "Control+Enter")
    _compare(page, scores)
    get("#reset").press("Enter")
    expect(get("#confirmReset")).to_be_visible()
    page.keyboard.press("Escape")
    expect(get("#reset")).to_be_focused()
    expect(get("#records button")).to_have_count(5)
    expect(get("#delta")).to_have_text("0점 → 100점 · +100점")
    get("#reset").press("Enter")
    get("#confirmReset").press("Enter")
    expect(get("#topic")).to_be_focused()
    _empty(page, initial)

    # A harmless tag tests raw stdout, diagnostic text and code comparison.
    edit.fill(f"print({MARKUP!r})\nraise ValueError({MARKUP!r})\n")
    _run(page, [0])
    expect(get("#testDetail")).to_contain_text(MARKUP)
    expect(get("#feedback")).to_contain_text("ValueError")
    expect(get("#feedback")).to_contain_text(MARKUP)
    _compare(page, [0])
    expect(get("#before")).to_contain_text(MARKUP)
    expect(get("#after")).to_contain_text(MARKUP)
    expect(get("#workshop-literal")).to_have_count(0)
    page.reload()
    _empty(page, initial)


def verify(html):
    if not __debug__:
        raise RuntimeError("Run the checks without -O")
    if not html.is_file() or html.suffix.lower() != ".html":
        raise ValueError("Specify the local professor workshop HTML file")
    errors = []
    with sync_playwright() as pw, pw.chromium.launch(channel="chrome", headless=True,
                                                     chromium_sandbox=True) as browser:
        context = browser.new_context(offline=True, service_workers="block", accept_downloads=False,
                                      viewport={"width": 1366, "height": 900})
        context.on("request", lambda req: errors.append("network request")
                   if req.url.startswith(("https:", "http:", "ws:", "wss:")) else None)
        page = context.new_page()
        page.on("pageerror", lambda error: errors.append(str(error)[:180]))
        page.goto(html.resolve().as_uri())
        exercise(page)
        context.close()
    assert not errors, errors
    print("PASS offline Chrome · 60→100→60→0→100 · keyboard, recovery, history, reset, text and reload")


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("html", type=Path)
    verify(parser.parse_args().html)
