"""Check the offline rehearsal ZIP reader in Chrome with the R10.49.11 handoff."""
import argparse
from io import BytesIO
import json
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

from playwright.sync_api import sync_playwright


ROOT = Path(__file__).resolve().parents[2]
FACULTY = ROOT / "src/autograde/workshops/faculty"
JS = [FACULTY / name for name in ("author_archive.js", "author_read.js", "author_assessment.js")]
JS.append(ROOT / "scripts/faculty_tryout/rehearsal_reader.js")


def unpack(data):
    with ZipFile(BytesIO(data)) as source:
        return {name: source.read(name) for name in source.namelist()}


def pack(files):
    buffer = BytesIO()
    with ZipFile(buffer, "w", compression=ZIP_DEFLATED) as archive:
        for name, data in files.items():
            archive.writestr(name, data)
    return buffer.getvalue()


def modify(original, change):
    files = unpack(original)
    problem = json.loads(files["document.json"])
    grade = unpack(files["grading.zip"])
    change(problem)
    files["document.json"] = json.dumps(problem)
    grade["tests.json"] = json.dumps({key: problem[key] for key in ("negative_score", "tests")})
    return pack({**files, "grading.zip": pack(grade)})


def adjust(problem):
    case = problem["tests"][1]
    del case["hint"], case["evaluation"], case["practice"]
    case.update(output="한 줄\n\n", weight=22.12345678)
    # Text must stay inert and must not be trimmed.
    problem["description"] = '<img src=x onerror="window.bad=true">\r\n설명'
    problem["tests"][2].update(input="4", output="끝")


def read(page, file):
    picker = page.locator("#file")
    picker.set_input_files(file if isinstance(file, Path) else
                           {"name": "test.zip", "mimeType": "application/zip", "buffer": file})
    return picker.evaluate("""async el => {
      try { return {lesson: await readLesson(el.files[0])}; }
      catch (e) { return {error: e.message}; }
    }""")


def check(handoff):
    instructor = handoff / "instructor-only/Autograde-Instructor-Python.zip"
    student = handoff / "student/Autograde-Student-Decimal.zip"
    original = instructor.read_bytes()
    files = unpack(original)
    js = "\n".join(p.read_text(encoding="utf-8") for p in JS)
    errors, requests = [], []
    with sync_playwright() as pw, pw.chromium.launch(channel="chrome") as browser:
        page = browser.new_page(offline=True)
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.on("request", lambda req: requests.append(req.url))
        page.set_content('<input type="file" id="file">')
        page.add_script_tag(content="(() => {\n" + js + "\nwindow.readLesson = readLesson;\n})();")
        assert page.evaluate("typeof readAssignmentArchive === 'undefined' && typeof readLesson === 'function'")
        live = read(page, instructor)["lesson"]
        doc = json.loads(files["document.json"])
        for name in ("starter", "solution", "negative"):
            assert live[name] == unpack(files[name + ".zip"])["main.py"].decode()
        assert live["title"] == doc["title"] and live["description"] == doc["description"]
        assert [r["weight"] for r in live["tests"]] == [30, 30, 40]
        assert [r["public"] for r in live["tests"]] == [True, True, False]
        assert [r["practice"] for r in live["tests"]] == [True, True, False]
        assert set(live) == {"title", "description", "starter", "solution", "negative", "tests"}
        adjusted = read(page, modify(original, adjust))["lesson"]
        assert adjusted["description"] == '<img src=x onerror="window.bad=true">\n설명'
        _, second, third = adjusted["tests"]
        assert second["hint"] == second["evaluation"] == ""
        assert not second["practice"] and second["public"] and second["weight"] == 22.12345678
        assert second["output"] == "한 줄\n\n" and third["input"] == "4" and third["output"] == "끝"

        missing = {name: data for name, data in files.items() if name != "solution.zip"}
        wrong_code = pack({**files, "solution.zip": files["negative.zip"]})
        malformed = [
            student, b"", original[:-1], pack(missing), wrong_code,
            modify(original, lambda d: d.pop("description")),
            modify(original, lambda d: d.update(language="cpp")),
            modify(original, lambda d: d["tests"][0].pop("input")),
            modify(original, lambda d: d["tests"][0].update(weight=0.123456789)),
            modify(original, lambda d: d["tests"][0].update(public=False, practice=True)),
            modify(original, lambda d: d["tests"][0].update(output="\r\n", practice=False)),
            modify(original, lambda d: d["tests"][2].update(output="한"*2800)),
            pack({**files, "starter.zip": pack({"main.py": "한"*11000})}),
        ]
        for sample in malformed:
            error = read(page, sample).get("error", "")
            assert any("가" <= c <= "힣" for c in error), error
        # Ensure the file limit is checked before asking the browser to read.
        assert page.evaluate("""async () => {
          let opened = false;
          const file = new File([new Uint8Array(25 * 1024 * 1024 + 1)], "big.zip");
          file.arrayBuffer = () => { opened = true; throw new Error(); };
          try { await readLesson(file); } catch (e) { return !opened && e.message.includes("25 MiB"); }
          return false;
        }""")
        assert read(page, instructor)["lesson"] == live
        assert not errors and not requests and page.evaluate("!window.bad")
        return {"valid": 2, "rejected": len(malformed) + 1, "reopen": True, "offline": True, "chrome": browser.version}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("handoff", type=Path)
    args = parser.parse_args()
    if not __debug__:
        parser.error("Python 최적화를 끄고 검증하세요.")
    print(json.dumps(check(args.handoff.resolve(strict=True))))
