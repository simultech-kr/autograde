"""Exercise offline file checks against the real classroom ZIPs and the two pinned PYZs.

Nothing is executed from the selected files. Use a trusted, freshly rebuilt
review folder. The only download is a synthetic status record, deleted on exit.
"""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
try:
    from check_distribution_review import EDITIONS, _load, build
finally:
    sys.path.pop(0)


def exercise(page, kit, paths, tmp_path, *, edition=EDITIONS[0]):
    ui = page.locator

    def choose(role, path, status):
        row = ui(f'[data-role="{role}"]')
        with page.expect_file_chooser() as waiting:
            row.locator('button').click()
        waiting.value.set_files(path)
        expect(row.locator('[role=status]')).to_have_attribute("data-state", status)
        assert row.locator('input').evaluate("el => el.files.length === 0")
        return row.locator('[role=status]').inner_text()

    def count(n):
        expect(ui("#count")).to_have_text(f"원본 일치 {n} / 4")

    def record():
        with page.expect_download() as saved:
            ui("#save").click()
        raw = saved.value.path().read_text()
        assert "personal-synthetic" not in raw and "file:///" not in raw and str(tmp_path) not in raw
        result = json.loads(raw)
        assert result["release"] == edition
        assert not any(result[k] for k in ("production_approved", "signed", "publisher_verified",
                                           "live_host_inspected", "license_review_complete"))
        return {role: row["result"] for role, row in result["files"].items()}

    count(0)
    student = kit / "student" / build.intake.STUDENT
    professor = kit / build.intake.catalog(edition).instructor
    ops = kit / (build.intake.UPDATE if edition == build.intake.PORTAL_RELEASE else build.intake.OPERATIONS)
    assert '다른 대상' in choose("student", professor, "bad")
    assert '다른 대상' in choose("grader", paths["arm64"], "bad")
    count(0)
    # Ensure no local filename, path, or unknown file digest is copied into the receipt.
    unknown = tmp_path / "personal-synthetic.zip"
    unknown.write_bytes(b"synthetic")
    assert '파일명' in choose("student", unknown, "bad")
    assert record() == dict(student="bad", instructor="unchecked", institution="unchecked", grader="bad")
    changed = tmp_path / student.name
    changed.write_bytes(b'x')
    assert '크기' in choose("student", changed, "bad")
    data = bytearray(student.read_bytes())
    data[len(data)//2] ^= 1
    changed.write_bytes(data)
    assert '내용' in choose("student", changed, "bad")
    count(0)
    print("PASS · wrong audience, wrong CPU, private filename, truncation and one-byte change refused")
    for role, source in (("institution", ops), ("student", student), ("instructor", professor),
                         ("grader", paths["amd64"])):
        choose(role, source, "ok")
    count(4)
    assert set(record().values()) == {"ok"}
    if edition == build.intake.PORTAL_RELEASE:
        # The new installation/update bundle cannot be replaced by a .28
        # operator package even when the grader and student lab did not change.
        stale = tmp_path / build.intake.OPERATIONS
        stale.write_bytes(b"older installation")
        assert "파일명" in choose("institution", stale, "bad")
        count(3)
        assert record()["institution"] == "bad"
        choose("institution", ops, "ok")
        count(4)
    ui("#edition").select_option("google")
    count(4)
    ui("#commands summary").click()
    assert "amd64" in ui("#check").inner_text()
    ui("#platform").select_option("macos-arm64")
    count(3)
    assert not ui("#commands").evaluate("el=>el.open")
    assert record() == dict(student="ok", instructor="ok", institution="ok", grader="unchecked")
    choose("grader", paths["arm64"], "ok")
    count(4)
    assert set(record().values()) == {"ok"}
    ui("#clear").click()
    count(0)
    assert set(record().values()) == {"unchecked"}
    print("PASS · three ZIPs and both PYZs, CPU-specific reset, edition switch, export and clear")
    # Force deterministic completion order without changing the page's actual hash calculation.
    page.evaluate("""() => {
      const original = crypto.subtle.digest.bind(crypto.subtle);
      crypto.subtle.digest = async (...args) => {
        const result = await original(...args);
        await new Promise(resolve => {window.resumeRead = resolve; document.body.dataset.pending="yes"});
        return result;
      };
    }""")
    for stale in ("reset", "new-file", "cpu"):
        role = 'grader' if stale == 'cpu' else 'student'
        ui(f'[data-role="{role}"] input').set_input_files(paths["arm64"] if role == 'grader' else student)
        expect(ui("body")).to_have_attribute("data-pending","yes")
        assert ui('#save').is_disabled()
        if stale == "reset":
            ui("#clear").click()
        elif stale == "cpu":
            ui('#platform').select_option('ubuntu-amd64')
        else:
            choose("student", unknown, "bad")
        page.evaluate("() => {window.resumeRead(); delete window.resumeRead; delete document.body.dataset.pending}")
        count(0)
        assert record()[role] == ("bad" if stale == "new-file" else "unchecked")
        ui("#clear").click()
    print("PASS · stale asynchronous reads cannot validate a newer choice, cleared form or different CPU")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("folder", "kit", "amd64", "arm64"):
        parser.add_argument("--" + key, type=Path, required=True)
    parser.add_argument("--edition", choices=EDITIONS, default=EDITIONS[0])
    args = parser.parse_args()
    if not __debug__:
        parser.error("Run without -O")
    folder, kit = args.folder.resolve(strict=True), args.kit.resolve(strict=True)
    cfg = _load(folder, edition=args.edition)
    paths = {k: getattr(args, k) for k in build.ARCHES}
    for arch, path in paths.items():
        assert path.name == build.grader_name(arch)
        assert cfg["graders"][arch]["sha256"] == sha256(path.read_bytes()).hexdigest() == build.images.vendor.GRADERS[path.name]
    for name, (role, sub, size, pin) in build.intake.catalog(args.edition).packages.items():
        assert (kit / sub / name).stat().st_size == size
        assert cfg["packages"][role]["sha256"] == sha256((kit / sub / name).read_bytes()).hexdigest() == pin
    with TemporaryDirectory() as scratch, sync_playwright() as api:
        with api.chromium.launch(channel="chrome", headless=True, chromium_sandbox=True) as browser:
            with browser.new_context(offline=True, service_workers="block") as context:
                errors = []
                context.on("request", lambda req: errors.append("network") if not req.url.startswith(("file:", "blob:")) else None)
                context.on("weberror", lambda _: errors.append("script"))
                page = context.new_page()
                page.on("console", lambda msg: errors.append("console") if msg.type == "error" else None)
                page.goto((folder / "START.html").as_uri())
                exercise(page, kit, paths, Path(scratch), edition=args.edition)
                assert page.evaluate("localStorage.length + sessionStorage.length") == 0
                assert not errors, errors
                print("PASS · offline Chrome, no remote requests, errors or browser storage")


if __name__ == "__main__":
    main()
