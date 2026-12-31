"""Run a reviewed, synthetic faculty exercise in desktop Chrome with no server."""
import argparse
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from zipfile import ZipFile

from playwright.sync_api import expect, sync_playwright


ASSIGNMENT = "7579278a36842ea40aedae89e73289e5810011271616f4d12c98fb2e6374af90"
SEED = "b33e4bdeed80d7cfc354081c41e2c64fd617cee7dd6e380f356edc7c35e3755d"


def check_cases(page, cases, flags, area="#cases"):
    """Check even collapsed panels. Private failures can show a hint but no I/O."""
    panels = page.locator(area + " > details")
    expect(panels).to_have_count(len(cases))
    expect(panels.locator("summary .flag")).to_have_text(flags)
    for i, (case, flag) in enumerate(zip(cases, flags, strict=True)):
        panel = panels.nth(i)
        detail = panel.locator(".detail")
        expect(detail).to_contain_text(case["evaluation"])
        if flag != "통과":
            expect(detail).to_contain_text(case["hint"])
        if case["public"]:
            expect(panel.locator("summary b")).to_have_text(case["title"])
            expect(detail.locator("pre").nth(0)).to_have_text(case["input"])
            expect(detail.locator("pre").nth(1)).to_have_text(case["output"])
        else:
            expect(panel.locator("summary b")).to_have_text(f"비공개 테스트 {i+1}")
            expect(panel.locator("summary small")).to_have_text(f"{case['weight']:g}점")
            expect(detail.locator(".io, pre")).to_have_count(0)
            # Adjacent labels "7" and "10점" can form "71" in a concatenated heading.
            text = detail.text_content()
            assert not any(value in text for value in
                           (case["title"], case["input"].strip(), case["output"].strip(), "probe-")), i


def run(page, command, expected_count):
    frames = []
    page.on("frameattached", frames.append)
    try:
        page.locator("#" + command).click()
        expect(page.locator("#stop")).to_be_hidden(timeout=75000)
        expect(page.locator("#count")).to_have_text(str(expected_count))
        expect(page.locator("iframe")).to_have_count(0)
        assert len(page.frames) == 1 and frames and all(frame.is_detached() for frame in frames)
        return len(frames)
    finally:
        page.remove_listener("frameattached", frames.append)


def submit(page, cases, attempt, score, previous, flags):
    assert run(page, "submit", attempt) == len(cases)
    expect(page.locator("#current")).to_have_text(f"{score}점")
    expect(page.locator("#previous")).to_have_text("—" if previous is None else f"{previous}점")
    expect(page.locator("#scope")).to_have_text(f"총 {sum(t['weight'] for t in cases):g}점")
    expect(page.locator("#passed")).to_have_text(f"{flags.count('통과')} / {len(flags)}")
    check_cases(page, cases, flags)


def check_lesson(page, cases, *, standard):
    get = page.locator
    maximum = 100 if standard else 120
    expect(get("#rubric")).to_contain_text(f"{maximum}점")
    seed = get("#code").input_value()
    assert sha256(seed.encode()).hexdigest() == SEED
    partial = ["통과", "통과", "수정 필요", "수정 필요", "통과"] + (["수정 필요"] * (len(cases) - 5))
    public = [row for row in cases if row.get("practice")]
    assert run(page, "examples", 0) == len(public) == 3
    expect(get("#passed")).to_have_text("2 / 3")
    expect(get("#scope")).to_have_text("점수 기록 안 함")
    check_cases(page, public, partial[:3])
    submit(page, cases, 1, 60, None, partial)
    get("#revise").click()
    fixed = get("#code").input_value()
    assert fixed == seed.replace("extra_minutes // 10", "(extra_minutes + 9) // 10")
    submit(page, cases, 2, maximum, 60, ["통과"] * len(cases))
    if standard:
        page.reload()
        expect(get("#code")).to_have_value(seed)
        expect(get("#count")).to_have_text("0")
        expect(get("#current")).to_have_text("—")
        expect(get("#previous")).to_have_text("—")
        print("PASS · #standard, public 2/3, 60 → 100, cleared on reload")
        return
    get("#samples").click()
    get("#initial").click()
    expect(get("#code")).to_have_value(seed)
    submit(page, cases, 3, 60, 120, partial)
    get("#compare").click()
    expect(get("#graded")).to_have_text("3차 · 60점")
    expect(get("#list strong")).to_have_text(["60점", "120점", "60점"])
    expect(get("#attempt-3")).to_contain_text("−60점")
    expect(get("#attempt-2")).to_contain_text("+60점")
    check_cases(page, cases, partial, "#breakdown")
    expect(get("#diff .minus")).to_contain_text(fixed.splitlines()[2].strip())
    expect(get("#diff .plus")).to_contain_text(seed.splitlines()[2].strip())
    get("#best").click()
    expect(get("#graded")).to_have_text("2차 · 120점")
    expect(get("#diff .plus")).to_contain_text(fixed.splitlines()[2].strip())
    get("#latest").click()
    get("#attempt-2").click()
    expect(get("#graded")).to_have_text("3차 · 60점")
    expect(get("#version")).to_have_text("2차 코드 · 120점")
    get("#resume").click()
    expect(get("#code")).to_have_value(fixed)
    expect(get("#count")).to_have_text("3")
    expect(get("#current")).to_have_text("—")
    print("PASS · 2/3 public, 60 → 120 → 60, history, both policies, diff and resume")
    get("#code").fill("while True:\n    pass\n")
    get("#submit").click()
    expect(get("iframe")).to_have_count(2)
    assert get("iframe").evaluate_all("rows => rows.every(f => f.getAttribute('sandbox') === 'allow-scripts')")
    get("#stop").click()
    expect(get("iframe")).to_have_count(0)
    expect(get("#status")).to_contain_text("중지")
    expect(get("#count")).to_have_text("3")
    expect(get("#previous")).to_have_text("120점")
    # The same stdout format appears on public and private tests. The private
    # exception text, raw stdout and input markers must never reach a panel.
    get("#code").fill("n = int(input())\nif n > 100:\n    raise ValueError(f'probe-{n}')\nprint(f'probe-{n}')\n")
    flags = ["실행 오류" if int(t["input"]) > 100 else "수정 필요" for t in cases]
    submit(page, cases, 4, 0, 120, flags)
    expect(get("#cases")).to_contain_text("probe-30")
    assert page.evaluate("!localStorage.length && !sessionStorage.length")
    second = page.context.new_page()
    second.goto(page.url)
    expect(second.locator("#code")).to_have_value(seed)
    expect(second.locator("#count")).to_have_text("0")
    expect(second.locator("#previous")).to_have_text("—")
    expect(second.locator("main")).not_to_contain_text("probe-")
    second.close()
    expect(get("#count")).to_have_text("4")
    get("#history").click()
    check_cases(page, cases, flags, "#breakdown")
    get("#clear").click()
    get("#accept").click()
    expect(get("#code")).to_have_value(seed)
    expect(get("#count")).to_have_text("0")
    expect(get("#previous")).to_have_text("—")
    expect(get("#current")).to_have_text("—")
    expect(get("#list, #diff, #changes, #breakdown, #version, #graded")).to_have_text([""] * 6)
    expect(get("main")).not_to_contain_text("probe-")
    get("#history").click()
    expect(get("#empty")).to_be_visible()
    assert page.evaluate("!localStorage.length && !sessionStorage.length")
    print("PASS · cancel and frame cleanup, hidden stdout/errors, second tab isolation and reset")


def check(source, assignment, pin):
    if not __debug__:
        raise RuntimeError("Use Python with assertions enabled")
    raw = assignment.read_bytes()
    assert sha256(raw).hexdigest() == ASSIGNMENT
    with ZipFile(BytesIO(raw)) as archive:
        document = json.loads(archive.read("document.json"))
    tests = document["tests"]
    assert len(tests) == 7 and [t["public"] for t in tests] == [True] * 3 + [False] * 4
    assert source.is_file() and not source.is_symlink() and source.suffix == ".html"
    assert sha256(source.read_bytes()).hexdigest() == pin
    errors = []
    with sync_playwright() as pw, pw.chromium.launch(channel="chrome", chromium_sandbox=True) as browser, \
            browser.new_context(locale="ko-KR", offline=True, service_workers="block") as ctx:
        ctx.on("weberror", lambda _: errors.append("script"))
        ctx.on("request", lambda req: errors.append("network") if req.url.startswith(("http:", "https:")) else None)
        for mode in ("", "#standard"):
            tab = ctx.new_page()
            tab.goto(source.resolve().as_uri() + mode)
            assert not tab.evaluate("navigator.onLine")
            expect(tab.locator("#title")).to_contain_text(document["title"])
            check_lesson(tab, tests[:5] if mode else tests, standard=bool(mode))
            tab.close()
        assert not errors, errors


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--page", type=Path, required=True)
    parser.add_argument("--assignment", type=Path, required=True)
    parser.add_argument("--sha256", help="Reviewed practice.html SHA-256", required=True)
    args = parser.parse_args()
    check(args.page, args.assignment, args.sha256)
