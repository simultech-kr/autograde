"""Reproduce a three-role handoff with disposable, local test signatures only."""
from argparse import ArgumentParser
from functools import partial
from hashlib import sha256
import json
import os
from pathlib import Path
import runpy
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from zipfile import ZipFile

from playwright.sync_api import expect, sync_playwright

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[1])]
try:
    import check_teaching_receiving as tests
    from scripts import build_classroom_receiving as kit
finally:
    del sys.path[:2]


def stage(source, work, raw, edition):
    selection = kit.catalog(edition)
    create = runpy.run_path(str(HERE / "check_portal_delivery_signature.py"))["_sign_for_test"]
    pin = create(work, raw)
    records = json.loads(raw)["artifacts"]
    assert len(records) == 3 and {r["audience"]: r["release"] for r in records} == selection.versions
    for name, (role, _, size, digest) in selection.packages.items():
        dest = work / role
        info = kit.stage(source, dest, edition=edition, audience=role, signature=work / "evaluation.sig",
                         public_key=work / "key.pub", fingerprint=pin)
        assert info == dict(release=selection.versions[role], audience=role, files=[name],
                            signature_verified=True, production_approved=False)
        target = dest / "artifacts" / name
        assert list(target.parent.iterdir()) == [target]
        data = target.read_bytes()
        assert len(data) == size and sha256(data).hexdigest() == digest
        assert (dest / "delivery.json").read_bytes() == raw
        assert (dest / "delivery.json.sig").read_bytes() == (work / "evaluation.sig").read_bytes()
        (dest / "changed").mkdir()
        (dest / "changed" / name).write_bytes(data[:-1] + bytes([data[-1] ^ 1]))
    other = work / "other"
    other.mkdir()
    (other / "delivery.json.sig").write_bytes((work / "other.sig").read_bytes())
    # Neither the renamed entire faculty ZIP nor the instructor answer ZIP may pass as a handout.
    faculty = work / "instructor/artifacts" / selection.instructor
    (work / "faculty-zip").mkdir()
    (work / "faculty-zip" / kit.STUDENT).write_bytes(faculty.read_bytes())
    with ZipFile(faculty) as archive:
        (work / "sample-private").mkdir()
        (work / "sample-private" / kit.STUDENT).write_bytes(
            archive.read("professor/Autograde-Instructor-Python.zip" if edition == kit.COACHING_RELEASE
                         else "lab/bicycle-120/instructor-only/Autograde-Instructor-Python.zip"))
    # Sharing a ZIP across editions cannot authorize reuse of a signature.
    previous = {kit.AUTHOR_RELEASE: kit.RELEASE, kit.PORTAL_RELEASE: kit.AUTHOR_RELEASE,
                kit.COACHING_RELEASE: kit.PRACTICE_RELEASE}.get(edition)
    if previous:
        prior = kit.catalog(previous)
        for name, spec in selection.packages.items():
            if prior.packages.get(name) != spec:
                continue
            role = spec[0]
            dest = work / ("prior-" + role)
            try:
                kit.stage(source, dest, audience=role, edition=previous, signature=work / "evaluation.sig",
                          public_key=work / "key.pub", fingerprint=pin)
            except ValueError as exc:
                assert "서명" in str(exc) and not dest.exists()
            else:
                raise AssertionError("Current signature authorized a different manifest")
    return pin


def custom_hint(page, work, pin, edition):
    """A changed ZIP and a custom filename must both point back to the editor."""
    ui = page.locator
    ui("#student").click()
    task = "문자열 과제" if edition in kit.STRING_LESSON else "자전거 과제"
    hint = kit._custom_help(edition)
    expect(ui("#copy")).to_contain_text(task + " 학생용")
    expect(ui("#needed")).to_contain_text(task)
    expect(ui("aside details")).to_contain_text(hint)
    ui("#proof").set_input_files(work / "student/delivery.json.sig")
    ui("#fp").fill(pin)
    for mode in ("signature", "contents"):
        if mode == "contents":
            ui("#mode").select_option(mode)
        for name in ("Autograde-Student-Addition-example.zip", kit.STUDENT):
            ui("#files").set_input_files({"name": name, "mimeType": "application/zip", "buffer": b"custom lesson"})
            ui("#run").click()
            expect(ui("#result")).to_have_attribute("data-state", "failure")
            expect(ui("#explain")).to_have_text(hint)
            expect(ui("#copy")).to_be_hidden()
            expect(ui("#receipt")).to_be_hidden()
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")


def check(folder, independent, *, edition=kit.RELEASE):
    if not __debug__ or os.name != "posix":
        raise RuntimeError("Run on macOS or Ubuntu without -O.")
    with TemporaryDirectory(prefix="autograde-receiving-") as tmp:
        work = Path(tmp).resolve()
        selection = kit.catalog(edition)
        builder = SimpleNamespace(prepare=partial(kit.prepare, edition=edition))
        raw = tests._tools(folder, independent, work, builder=builder, tool=selection.tool)
        pin = stage(folder, work, raw, edition)
        wrong = "SHA256:" + ("A" if pin[7] != "A" else "B") + pin[8:]
        roles = {v[0]: name for name, v in selection.packages.items()}
        errors = []
        with sync_playwright() as pw, pw.chromium.launch(channel="chrome", chromium_sandbox=True,
                                                       downloads_path=work) as browser:
            for role, other, width, scheme in (
                    ("instructor", "institution", 1366, "light"),
                    ("student", "instructor", 320, "dark"),
                    ("institution", "student", 768, "light")):
                terminal = tests._cli(work, role, other, pin, wrong)
                page = browser.new_page(offline=True, service_workers="block", locale="ko-KR",
                                        viewport={"width": width, "height": 870}, color_scheme=scheme)
                page.on("pageerror", lambda e: errors.append(str(e)))
                page.on("websocket", lambda _: errors.append("websocket"))
                page.on("request", lambda r: errors.append("network")
                        if r.url.startswith(("http:", "https:")) else None)
                record = tests._browser(page, work, role, other, pin, wrong, roles=roles, group="Classroom",
                                        release=selection.versions[role])
                if role == "student" and edition != kit.RELEASE:
                    custom_hint(page, work, pin, edition)
                if role == "institution" and edition in (kit.PORTAL_RELEASE, kit.COACHING_RELEASE):
                    page.locator("#institution").click()
                    expect(page.locator("#hint")).to_have_text(kit.UPDATE_HELP)
                    page.locator("#mode").select_option("contents")
                    page.locator("#files").set_input_files(work / role / "artifacts" / roles[role])
                    page.locator("#run").click()
                    expect(page.locator("#result")).to_have_attribute("data-state", "partial")
                    expect(page.locator("#explain")).to_contain_text("README.md")
                page.close()
                for item in (terminal, record):
                    tests._receipt(item, raw, work / "evaluation.sig", role, pin, release=selection.versions[role])
                assert terminal == record
                print(f"PASS · {role} · {selection.versions[role]} · CLI and offline Chrome {width}px {scheme}", flush=True)
            assert not errors, errors
    assert not work.exists()
    print("PASS · three role checks, wrong/renamed files and changed signatures refused, disposable data removed")


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--folder", type=Path, required=True)
    parser.add_argument("--independent", type=Path, required=True)
    parser.add_argument("--edition", choices=(kit.RELEASE, kit.AUTHOR_RELEASE, kit.PORTAL_RELEASE,
                                              kit.COACHING_RELEASE), default=kit.RELEASE)
    args = parser.parse_args()
    check(args.folder.absolute(), args.independent.absolute(), edition=args.edition)
