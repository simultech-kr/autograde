"""Build an instructor-only reusable ten-lesson ZIP through the installed Mac trial and test every lesson."""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import queue
import sys
import tempfile
from zipfile import ZipFile

from playwright.sync_api import expect

sys.path.insert(0, str(Path(__file__).resolve().parent))
try:
    import check_mac_trial_authoring as lesson
    from check_mac_trial_term import command, panel
finally:
    sys.path.pop(0)


def create(ui):
    editor = lesson.show(ui, "author")
    picker = editor.locator("#semester-lessons")
    if not picker.evaluate("element => element.open"):
        picker.locator("summary").click()
    picker.locator("[data-term-all]").click()
    expect(picker.locator("input[type=checkbox]:checked")).to_have_count(10)
    for key in ("term_start", "term_due"):
        expect(picker.locator(f"[name={key}]")).to_have_value("")
    picker.locator("button[type=submit]").click()
    expect(editor.locator("[data-term-result] a")).to_have_count(10)
    preview = command(ui, "preview")
    assert (preview["mode"], preview["count"], preview["lessons"], preview["scheduled"]) == ("save", 10, 10, 0)
    assert command(ui, "save")["success"]
    file, = ui.downloads.glob("교수자용-Python-수업*.zip")
    from autograde import python_semester as term
    with ZipFile(file) as archive:
        manifest = json.loads(archive.read("manifest.json"))
        assert manifest["format"] == "autograde.python.authoring.v2"
        assert len(archive.infolist()) == 41 and len(manifest["items"]) == 10
        assert {item["lesson"] for item in manifest["items"]} == set(term.STEPS)
        for index, item in enumerate(manifest["items"]):
            doc, sources, _ = term._original(term.lesson(item["lesson"]), {})
            assert json.loads(archive.read(f"{index}/problem.json")) == doc
            for role, data in sources.items():
                assert archive.read(f"{index}/{role}.zip") == data
    print("Verified ten unscheduled private exercises against the installed lesson bank", flush=True)
    return file


def validate(ui, file, output):
    from autograde import python_semester as term
    sample, = lesson.refresh(ui)
    panel(ui)
    ui.guide.locator("#term-file").set_input_files(file)
    preview = command(ui, "inspect")
    assert (preview["mode"], preview["count"], preview["lessons"], preview["scheduled"]) == ("restore", 10, 10, 0)
    assert command(ui, "restore")["success"]
    page = command(ui, "plan")
    area = page.locator("[data-term-overview]")
    states = area.locator(".term-state")
    expect(states).to_have_text(["초안 · 검증 전 →"] * 10)
    area.get_by_role("link", name="기본 실습 일괄 검증").click()
    review = page.locator("[data-term-checks]")
    expect(review.locator(".term-check")).to_have_count(10)
    for key in term.STEPS:
        row = review.locator(".term-check").filter(has=page.locator(f"input[name=check_{key[:2]}]"))
        material = term.lesson(key)
        assert row.locator("pre").all_text_contents() == [
            material[role + ".py"] for role in ("starter", "solution", "negative")]
    review.locator("[data-check-all]").click()
    expect(review.locator("input[name^=check_]:checked")).to_have_count(10)
    review.locator("input[name=trusted_code]").check()
    review.locator("button[type=submit]").click()
    print("Validating ten restored exercises with the local isolated Python grader", flush=True)
    expect(area.locator("[data-term-progress]")).to_contain_text("검증이 끝났습니다", timeout=300_000)
    expect(states).to_have_text(["초안 · 검증 통과 →"] * 10)
    assert lesson.refresh(ui) == [sample]
    assert len(ui.display["drafts"]) == 10 and not ui.display["attempts"]
    area.screenshot(path=output / "validated.png")
    lesson.finish(ui)


def check(root, output):
    resources = root / "Autograde Python.app/Contents/Resources"
    source = root / ".runtime/Autograde-Institution-Python/source"
    sys.path.insert(0, str(resources))
    import trial
    assert trial.RESOURCES == resources and resources.parents[2] == root
    trial.verify_source(source)
    trial.verify_web(source)
    trial.docker_check()
    sys.path[:0] = [str(source / p) for p in ("src", "scripts", "tests/isolated")]
    output.mkdir(mode=0o700)
    with tempfile.TemporaryDirectory() as temp:
        downloads = Path(temp).resolve() / "trial"
        with trial.running_class(source) as first:
            with trial.windows(first, queue.SimpleQueue(), downloads, headless=True) as ui:
                file = create(ui)
                data = file.read_bytes()
                lesson.finish(ui)
        assert all(not p.exists() for p in first["temporary"])
        with trial.running_class(source) as second:
            with trial.windows(second, queue.SimpleQueue(), downloads, headless=True) as ui:
                validate(ui, file, output)
        assert all(not p.exists() for p in second["temporary"]) and data == file.read_bytes()
    archive = output / "Python-10-Instructor-Only.zip"
    with archive.open("xb") as handle:
        handle.write(data)
    assert archive.read_bytes() == data and not (archive.stat().st_mode & 0o077)
    report = dict(passed=True, synthetic=True, private=True, production_approved=False, published=0,
                  validated=10, scheduled=0, sha256=sha256(data).hexdigest(), temporary_directories_removed=True)
    (output / "verified.json").write_text(json.dumps(report, indent=2) + "\n")
    print("Verified private ten-lesson course pack. Do not distribute this ZIP to students.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--prepared", type=Path, required=True)
    parser.add_argument("--evidence", type=Path, required=True)
    args = parser.parse_args()
    if not __debug__:
        raise RuntimeError("Run with assertions enabled.")
    os.umask(0o077)
    check(args.prepared.resolve(), args.evidence.resolve())
