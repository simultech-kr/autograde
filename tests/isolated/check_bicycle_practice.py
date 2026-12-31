"""Check the exact student handout and projected exercise together in offline Chrome."""

from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
import runpy
from zipfile import ZipFile

from playwright.sync_api import expect, sync_playwright


ROOT = Path(__file__).resolve().parents[2]
PRACTICE = runpy.run_path(str(ROOT / "scripts/bicycle_practice.py"))
EDIT = "(extra_minutes + 9) // 10"


def data(raw):
    return json.loads(raw.partition(b'<script type="application/json" id="data">')[2].partition(b"</script>")[0])


def check_public(student, projection):
    with ZipFile(student) as archive:
        assert archive.namelist() == ["Autograde-Python-Lab.html"]
        original = archive.read("Autograde-Python-Lab.html")
    raw = projection.read_bytes()
    assert raw == PRACTICE["build"](original)
    try:
        PRACTICE["build"](original + b" ")
    except ValueError:
        pass
    else:
        raise AssertionError("An unreviewed student file was accepted")
    old, new = data(original), data(raw)
    starter, = old.pop("lessons")
    lesson, = new.pop("lessons")
    assert old == new  # Interpreter, sandbox, notices and offline assets.
    assert "return -1" in starter["starter"]
    assert lesson == dict(starter, task=lesson["task"], starter=PRACTICE["PARTIAL"].read_text(encoding="utf-8"))
    assert [(row["input"], row["output"]) for row in lesson["cases"]] == [
        ("30\n", "0\n"), ("50\n", "1000\n"), ("31\n", "500\n")]
    assert EDIT.encode() not in raw and EDIT.encode() not in original
    for marker in ("비공개", "return -1", "blocks += 1", "세 구간을 채운 뒤 남은 시간", "두 시간 넘게 이용한 경우"):
        assert marker not in lesson["task"] and marker not in lesson["starter"]
    return lesson["starter"]


def exercise(page, output, code):
    get = page.locator
    source = get("#source")
    expect(source).to_have_value(code)
    expect(get("#locate")).to_be_hidden()
    expect(get("#count")).to_be_empty()
    expect(get("#run")).to_be_in_viewport()
    page.screenshot(path=output / "01-start.png")
    source.focus()
    page.keyboard.press("Tab")
    expect(get("#run")).to_be_focused()
    page.keyboard.press("Enter")
    expect(get("#count")).to_have_text("2 / 3 통과", timeout=45000)
    expect(get("#given")).to_have_text("31")
    expect(get("#expected")).to_have_text("500")
    expect(get("#actual")).to_have_text("0")
    expect(get("#feedback")).to_contain_text("1 // 10")
    expect(get("#locate")).to_be_in_viewport()
    page.screenshot(path=output / "02-before.png")
    for width, theme in ((320, "dark"), (768, "light"), (1024, "dark"), (1280, "light")):
        page.emulate_media(color_scheme=theme)
        page.set_viewport_size({"width": width, "height": 720})
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        if width == 320:
            page.screenshot(path=output / "03-narrow.png", full_page=True)
    for minutes, fee in ((30, "0"), (50, "1000"), (31, "0")):
        button = page.get_by_role("button", name=f"{minutes}분 · " + ("확인 필요" if minutes == 31 else "통과"))
        button.press("Enter")
        expect(get("#given")).to_have_text(str(minutes))
        expect(get("#actual")).to_have_text(fee)
        expect(get("#locate")).to_be_visible(visible=minutes == 31)
    page.keyboard.press("Tab")
    expect(get("#locate")).to_be_focused()
    page.keyboard.press("Enter")
    expect(source).to_be_focused()
    assert source.evaluate("n => n.value.slice(n.selectionStart,n.selectionEnd)") == "extra_minutes // 10"
    page.keyboard.insert_text(EDIT)
    expect(source).to_have_value(code.replace("extra_minutes // 10", EDIT))
    expect(get("#count")).to_be_empty()
    expect(get("#locate")).to_be_hidden()
    page.keyboard.press("Control+Enter")
    expect(get("#count")).to_have_text("3 / 3 통과", timeout=45000)
    expect(get("#given")).to_have_text("31")
    expect(get("#actual")).to_have_text("500")
    expect(get("#status")).to_contain_text("이전 최고 2 / 3")
    page.screenshot(path=output / "04-after.png")
    get("#custom").click()
    for minutes, fee in ((40, "500"), (41, "1000")):
        get("#body textarea").fill(str(minutes) + "\n")
        page.get_by_role("button", name="입력 실행").click()
        expect(get("#body .output")).to_have_text(fee, timeout=20000)
    page.keyboard.press("Escape")
    get("#clear").click()
    page.get_by_role("button", name="전체 초기화").click()
    expect(source).to_have_value(code)
    expect(get("#count")).to_be_empty()
    expect(get("#history")).to_be_disabled()
    assert not get("iframe").count()
    assert page.evaluate("!localStorage.length && !sessionStorage.length")


def main():
    parser = ArgumentParser(description=__doc__)
    for name in ("student", "projection", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    args = parser.parse_args()
    if not __debug__:
        parser.error("Run without -O")
    digest = sha256(args.student.read_bytes()).hexdigest()
    code = check_public(args.student, args.projection)
    uri = args.projection.resolve().as_uri()
    args.output.mkdir(mode=0o700)
    errors = []
    with sync_playwright() as pw, pw.chromium.launch(channel="chrome") as chrome, chrome.new_context(
        offline=True, service_workers="block", locale="ko-KR", viewport={"width": 1280, "height": 720}
    ) as ctx:
        ctx.on("weberror", lambda e: errors.append(str(e.error)[:160]))
        ctx.on("request", lambda r: errors.append(r.url[:100]) if r.url != uri and not r.url.startswith("blob:null/") else None)
        ctx.on("console", lambda m: errors.append(m.text[:160]) if m.type == "error" else None)
        page = ctx.new_page()
        page.goto(uri)
        exercise(page, args.output, code)
        assert not errors, errors
        assert digest == sha256(args.student.read_bytes()).hexdigest()
        result = dict(offline_chrome=chrome.version, student_sha256=digest,
                      projection_sha256=sha256(args.projection.read_bytes()).hexdigest(),
                      public_passes=[2, 3], fee_31=[0, 500], custom={"40": 500, "41": 1000}, errors=errors)
        report = json.dumps(result, ensure_ascii=False, indent=2)
        (args.output / "practice.json").write_text(report + "\n", encoding="utf-8")
        print(report)


if __name__ == "__main__":
    main()
