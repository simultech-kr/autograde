"""Compare every fixed classroom example with the live offline HTML in Chrome.

Usage: python -IB tests/isolated/check_bicycle_workshop_cases.py PATH_TO_LOCAL_HTML
"""
from argparse import ArgumentParser
from pathlib import Path
import sys

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
try:
    from bicycle_workshop_cases import CASES, self_check
finally:
    sys.path.pop(0)


def _states(cases, count):
    expect(cases).to_have_count(count)
    result = []
    for index in range(count):
        item = cases.nth(index)
        expect(item).to_be_visible()
        result.append(item.get_attribute("data-state"))
    return result


def _exercise(page, case, number):
    get = page.locator
    get("#source").fill(case["source"])
    get("#run").click()
    # One run can take up to five 12-second interpreter launches. A score alone
    # is not a completion signal: stale scores and consecutive zeroes are common.
    page.wait_for_function(
        "n => Number(document.querySelector('#recordNumber')?.innerText) === n",
        arg=number, timeout=75_000,
    )
    score = get("#score").inner_text().strip()
    feedback = get("#feedback")
    expect(feedback).to_be_visible()
    assert feedback.inner_text().strip(), "missing feedback"
    actual = _states(get("#publicCases button"), 3)
    private = get("#privateCases [data-state]")
    expect(private.first).to_be_hidden()
    get("#openPrivate").click()
    expect(get("#privateCheck")).not_to_be_checked()
    expect(private.first).to_be_hidden()
    get("#privateCheck").check()
    get("#viewPrivate").click()
    actual.extend(_states(private, 2))
    get("#privateClose").click()
    expect(private.first).to_be_hidden()
    assert get("#recordNumber").inner_text().strip() == str(number), "viewing tests changed submission count"
    expected = ["pass" if passed else "fail" for passed in case["passed"]]
    if score != str(case["score"]) or expected != actual:
        return f"{case['name']}: expected {case['score']} {expected}, received {score} {actual}"
    return None


def verify(html):
    if not __debug__:
        raise RuntimeError("Run the checks without -O")
    if not html.is_file() or html.suffix.lower() != ".html":
        raise ValueError("Specify the local professor workshop HTML file")
    total = self_check()
    mismatches, errors = [], []
    with sync_playwright() as pw, pw.chromium.launch(channel="chrome", chromium_sandbox=True,
                                                     headless=True) as browser:
        context = browser.new_context(offline=True, service_workers="block",
                                      viewport={"width": 1366, "height": 960}, accept_downloads=False)
        context.on("request", lambda req: errors.append("network request")
                   if req.url.startswith(("https:", "http:", "ws:", "wss:")) else None)
        page = context.new_page()
        page.on("pageerror", lambda error: errors.append(str(error)[:180]))
        page.on("websocket", lambda ws: errors.append("websocket"))
        page.goto(html.resolve().as_uri())
        expect(page.locator("#source")).to_be_editable()
        initial = page.locator("#recordNumber").inner_text().strip()
        start = int(initial) if initial.isdecimal() else 0
        for number, case in enumerate(CASES, start + 1):
            print(f"[{number-start}/{total}] {case['name']}", flush=True)
            try:
                failure = _exercise(page, case, number)
            except Exception as exc:
                raise AssertionError(f"{case['name']} did not finish the browser flow: {errors}") from exc
            if failure:
                mismatches.append(failure)
        context.close()
    assert not errors, errors
    assert not mismatches, "\n".join(mismatches)
    print(f"PASS offline Chrome · {total} submissions · {total * 5} case results matched the server grader")


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("html", type=Path)
    verify(parser.parse_args().html)
