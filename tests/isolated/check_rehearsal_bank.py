"""Exercise every built-in lesson in a local R10.49.11 instructor rehearsal, offline."""
import argparse
from hashlib import sha256
import json
from pathlib import Path

from playwright.sync_api import expect, sync_playwright


# From the approved teacher editor, independent of any UI-produced scores.
BANK_SHA256 = "2934ba2bfdb2a86242e2ecb579271109cdccc3c8767ac0647f57b619b2310d75"


def lessons_in(path):
    marker = b'<script type="application/json" id="runtime">'
    page = path.read_bytes()
    if page.count(marker) != 1:
        raise ValueError("runtime block")
    start = page.index(marker) + len(marker)
    lessons = json.loads(page[start:page.index(b"</script>", start)])["lessons"]
    fields = ("key", "title", "negative", "solution", "negative_score", "tests")
    bank = [{key: lesson[key] for key in fields} for lesson in lessons]
    raw = json.dumps(bank, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()
    if len(bank) != 12 or sha256(raw).hexdigest() != BANK_SHA256:
        raise ValueError("lesson bank")
    return bank


def check(path):
    stage = "input"
    number = 0
    try:
        source = path.resolve(strict=True)
        bank = lessons_in(source)
        stage = "start"
        problems = []
        checked = 0
        with sync_playwright() as pw, pw.chromium.launch(channel="chrome") as browser:
            page = browser.new_page(offline=True, service_workers="block", viewport={"width": 1366, "height": 900})
            page.on("pageerror", lambda _: problems.append("page error"))
            page.on("request", lambda r: problems.append("network") if r.url.startswith(("http:", "https:")) else None)
            page.goto(source.as_uri())
            if page.evaluate("navigator.onLine"):
                raise RuntimeError("network")
            get = page.locator
            for number, lesson in enumerate(bank, 1):
                stage = "choose"
                get("#open").click()
                get("#catalog").select_option(value=lesson["key"])
                get("#choose").click()
                if get("#accept").is_visible():
                    get("#accept").click()
                expect(get("#sheet")).not_to_be_visible()
                expect(get("#title")).to_contain_text(lesson["title"])
                expect(get("#count")).to_have_text("0")
                total = sum(case["weight"] for case in lesson["tests"])
                for attempt, (kind, score) in enumerate(
                    (("negative", lesson["negative_score"]), ("solution", total)), 1
                ):
                    stage = kind + " submission"
                    get("#code").fill(lesson[kind])
                    get("#submit").click()
                    expect(get("#count")).to_have_text(str(attempt), timeout=45000)
                    stage = kind + " score"
                    expect(get("#current")).to_have_text(f"{score:g}점")
                    previous = "—" if attempt == 1 else f"{lesson['negative_score']:g}점"
                    expect(get("#previous")).to_have_text(previous)
                    stage = kind + " cases"
                    flags = get("#cases > details > summary .flag").all_text_contents()
                    if len(flags) != len(lesson["tests"]) or set(flags) - {"통과", "수정 필요"}:
                        raise RuntimeError("incomplete or failed execution")
                    earned = sum(case["weight"] for case, flag in zip(lesson["tests"], flags, strict=True)
                                 if flag == "통과")
                    if earned != score:
                        raise RuntimeError("weighted score")
                    expect(get("#passed")).to_have_text(f"{flags.count('통과')} / {len(flags)}")
                    checked += len(flags)
                    expect(get("#submit")).to_be_enabled()
                    if problems or len(page.frames) != 1:
                        raise RuntimeError("browser state")
            return dict(passed=True, offline=True, chrome=browser.version, lessons=len(bank),
                        submissions=len(bank) * 2, cases=checked,
                        previous_best=len(bank))
    except Exception:
        # Playwright exception logs may include editor values or other private text.
        raise RuntimeError(f"Rehearsal verification failed at lesson {number}, stage {stage}.") from None


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("page", type=Path, help="Extracted instructor-only START.html")
    try:
        print(json.dumps(check(parser.parse_args().page)))
    except RuntimeError as exc:
        parser.error(str(exc))
