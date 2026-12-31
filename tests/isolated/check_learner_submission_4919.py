"""Hand the offline Chrome download to the live, disposable Mac classroom."""
import argparse
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_feedback_rehearsal import verify
from check_python_first_lab import offline

ROOT = Path(__file__).resolve().parents[2]


def warn(page):
    return page.evaluate("!window.dispatchEvent(new Event('beforeunload', {cancelable:true}))")


def check(home, source, candidate, evidence):
    # Keep repository imports out of the process that loads the installed server.
    check_zip = ROOT / "scripts/build_python_learner_save_4919.py"
    expected = subprocess.check_output([sys.executable, "-ISB", str(check_zip), "--source",
                                        str(source), "--check", str(candidate)], text=True).split()[0]
    raw = candidate.read_bytes()
    digest = sha256(raw).hexdigest()
    assert digest == expected
    with ZipFile(BytesIO(raw)) as archive:
        name, = archive.namelist()
        assert Path(name).name == name and name.endswith(".html")
        html = archive.read(name)
    solution = (ROOT / "src/autograde/workshops/python_bicycle/instructor/solution.py").read_bytes()
    with TemporaryDirectory(prefix="bicycle-submission-") as folder:
        root = Path(folder).resolve()
        dest = root / name
        dest.write_bytes(html)
        saved = root / "main.py"
        with sync_playwright() as pw, pw.chromium.launch(channel="chrome", chromium_sandbox=True) as browser:
            version = browser.version
            with offline(browser, dest) as context:
                page = context.new_page()
                page.set_viewport_size({"width": 1366, "height": 940})
                page.emulate_media(color_scheme="light")
                page.goto(dest.as_uri())
                code = page.locator("#source")
                code.fill(solution.decode())
                page.locator("#run").click()
                expect(page.locator("#count")).to_have_text("3 / 3 통과", timeout=40_000)
                expect(page.locator("#feedback")).to_contain_text("아직 제출되지 않았습니다")
                code.press("Meta+s")
                expect(page.locator("#body")).to_contain_text("공용 PC")
                page.screenshot(path=root / "notice.png", animations="disabled")
                with page.expect_download() as transfer:
                    page.locator("#modal .solid").click()
                assert transfer.value.suggested_filename == saved.name
                transfer.value.save_as(saved)
                assert saved.read_bytes() == solution and warn(page)
                expect(page.locator("#ackDownload")).to_be_visible()
                page.screenshot(path=root / "saved.png", animations="disabled")
                page.locator("#ackDownload").click()
                assert not warn(page)
                page.locator("#clear").click()
                page.locator("#modal .solid").click()
                assert code.input_value() != solution.decode() and saved.read_bytes() == solution
        verify(home, evidence, check_followup=True, learner_copy=saved)
        for item in ("notice.png", "saved.png"):
            (root / item).rename(evidence / item)
    assert not root.exists()
    result = dict(passed=True, synthetic=True, production_approved=False, browser=version,
                  handout_sha256=digest, public_tests_passed=3, saved_filename="main.py",
                  downloaded_file_uploaded=True, preview_verified=True, confirmation_required=True,
                  official_scores=[60, 100], prior_best=60, previous_feedback_retained=True,
                  teacher_followup=dict(improved=1, waiting=1, excluded=1, score_change=40),
                  classroom_removed=True, temporary_download_removed=True)
    (evidence / "flow.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("home", "source", "candidate", "evidence"):
        parser.add_argument("--" + key, required=True, type=Path)
    args = parser.parse_args()
    if not __debug__ or args.evidence.exists():
        parser.error("Enable assertions and supply a new evidence directory.")
    check(**vars(args))
