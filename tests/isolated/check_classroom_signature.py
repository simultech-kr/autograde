"""Exercise the offline Classroom handoff with disposable OpenSSH proofs only.

python -IB tests/isolated/check_classroom_signature.py FOLDER [--portal OLD] [--screens NEW]
"""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
from pathlib import Path
import runpy
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright


ROOT = Path(__file__).resolve().parents[2]
SMOKE = runpy.run_path(str(Path(__file__).with_name("check_portal_delivery_signature.py")))
CLASSROOM = ROOT / "scripts/build_classroom_delivery.py"
PORTAL = ROOT / "scripts/build_portal_delivery.py"
TERMINAL = "Autograde-Verify.pyz"
NAMES = {"instructor": "Autograde-Python-Classroom-R10.39.zip", "student": "Autograde-Python-Lab.zip"}
WIDTHS = (1280, 320)


def _check(script, folder, *, signature=None, fingerprint=None, reject=False):
    args = ["check", str(folder)]
    if signature is not None:
        args = ["check-signed", str(folder), "--signature", str(signature),
                "--public-key", str(signature.parent / "key.pub"), "--fingerprint", fingerprint]
    result = subprocess.run([sys.executable, "-ISB", str(script), *args], capture_output=True, timeout=60)
    if reject:
        assert result.returncode != 0 and not result.stdout
        return
    assert result.returncode == 0, f"{script.name} {args[0]} failed"
    checked = json.loads(result.stdout)
    assert checked["production_approved"] is False
    if signature is not None:
        assert checked["evaluation_signature_matches_fingerprint"] is True
    else:
        assert checked["publisher_signed"] is False
    return checked


def _scan(folder, manifest):
    data = json.loads(manifest)
    assert data["schema"] == "autograde.delivery.v1" and data["production_approved"] is False
    entries = {row["audience"]: row for row in data["artifacts"]}
    assert len(data["artifacts"]) == 2 and entries.keys() == NAMES.keys()
    for role, name in NAMES.items():
        row = entries[role]
        artifact = folder / role / name
        assert list(artifact.parent.iterdir()) == [artifact]
        assert row["name"] == name and artifact.stat().st_size == row["size"]
        assert sha256(artifact.read_bytes()).hexdigest() == row["sha256"]
    return entries


def _cases(folder, work, fingerprint):
    good = work / "evaluation.sig"
    for role, name in NAMES.items():
        source = folder / role / name
        yield role, source, fingerprint, good, None
        other = "student" if role == "instructor" else "instructor"
        yield other, source, fingerprint, good, "audience"
        damaged = work / name
        shutil.copyfile(source, damaged)
        with damaged.open("r+b") as stream:
            stream.seek(-1, 2)
            last = stream.read(1)
            stream.seek(-1, 2)
            stream.write(bytes([last[0] ^ 1]))
        yield role, damaged, fingerprint, good, "content"
    student = folder / "student" / NAMES["student"]
    wrong = "SHA256:" + ("A" if fingerprint[7] != "A" else "B") + fingerprint[8:]
    yield "student", student, wrong, good, "fingerprint"
    yield "student", student, fingerprint, work / "practice.sig", "namespace"
    yield "student", student, fingerprint, work / "other.sig", "signature"


def _portal_case(portal, folder, work, manifest):
    previous = _check(PORTAL, portal)
    old = (portal / "verification/delivery.json").read_bytes()
    assert previous["manifest_sha256"] == sha256(old).hexdigest() and old != manifest
    # The previous proof must first pass with its own key. Keep that same key,
    # fingerprint and proof when changing only the manifest under verification.
    other = work / "portal"
    other.mkdir()
    shutil.copyfile(work / TERMINAL, other / TERMINAL)
    fingerprint = SMOKE["_sign_for_test"](other, old)
    proof = other / "evaluation.sig"
    _check(PORTAL, portal, signature=proof, fingerprint=fingerprint)
    return "student", folder / "student" / NAMES["student"], fingerprint, proof, "signature"


def _cleared(page):
    expect(page.locator("#result")).to_have_attribute("data-state", "idle")
    expect(page.locator("#receipt")).to_be_hidden()
    for name in ("artifact", "signature", "fingerprint"):
        expect(page.locator("#" + name)).to_have_value("")


def _rehearse(page, cases, screens, width):
    page.locator("#rehearsal").click()
    _cleared(page)
    for field in ("signature", "fingerprint"):
        expect(page.locator("#" + field)).to_be_hidden()
    count = 0
    for role, artifact, _, _, rejected in cases:
        if rejected not in (None, "audience", "content"):
            continue
        page.locator("#audience").select_option(role)
        page.locator("#artifact").set_input_files(artifact)
        expect(page.locator("#result")).to_have_attribute("data-state", "idle")
        page.locator("#verify").click()
        state = "failure" if rejected else "compared"
        expect(page.locator("#result")).to_have_attribute("data-state", state, timeout=30_000)
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        if not rejected:
            expect(page.locator("#trust strong")).to_have_text("미확인")
            expect(page.locator("#next")).to_contain_text(
                "START-HERE.html" if role == "instructor" else "Autograde-Python-Lab.html")
            expect(page.locator("#checked")).to_have_text(artifact.name)
            expect(page.locator("#hash")).to_have_text(sha256(artifact.read_bytes()).hexdigest())
            if screens and role == ("student" if width == 320 else "instructor"):
                page.screenshot(path=screens / f"classroom-{width}.png", full_page=True)
        count += 1
    page.locator("#signed").click()
    _cleared(page)
    for field in ("signature", "fingerprint"):
        expect(page.locator("#" + field)).to_be_visible()
    return count


def _guard_modes(page, case):
    """An incomplete proof and a late file read must never turn into a match."""
    role, artifact, fingerprint, signature, _ = case
    page.locator("#audience").select_option(role)
    page.locator("#artifact").set_input_files(artifact)
    result = page.locator("#result")
    for proof in ([], {"name": "delivery.json.sig", "mimeType": "text/plain", "buffer": b"broken"}):
        page.locator("#signature").set_input_files(proof)
        page.locator("#fingerprint").fill(fingerprint)
        page.locator("#verify").click()
        expect(result).to_have_attribute("data-state", "failure")
        expect(page.locator("#trust")).to_have_attribute("data-state", "fail")
        expect(page.locator("#signed")).to_have_attribute("aria-pressed", "true")
        expect(page.locator("#receipt")).to_be_hidden()

    # Hold the ZIP read after a genuine signature succeeds. A mode change
    # while it is pending must invalidate both the signature and the result.
    page.locator("#signature").set_input_files(signature)
    page.evaluate("""() => {
        const file = document.querySelector('#artifact').files[0];
        const read = file.arrayBuffer.bind(file);
        file.arrayBuffer = () => new Promise(resolve => {
          window.finishRead = async () => { resolve(await read()); };
        });
    }""")
    page.locator("#verify").click()
    expect(page.locator("#trust")).to_have_attribute("data-state", "pass")
    assert page.evaluate("typeof window.finishRead === 'function'")
    page.locator("#rehearsal").click()
    page.evaluate("() => window.finishRead()")
    _cleared(page)
    expect(page.locator("#trust strong")).to_have_text("미확인")
    expect(page.locator("#hash")).to_be_empty()
    page.locator("#signed").click()
    _cleared(page)


def _offline(url, entries, cases, screens):
    errors = []
    rehearsals = 0
    with sync_playwright() as pw, pw.chromium.launch(channel="chrome", headless=True) as browser:
        for width in WIDTHS:
            page = browser.new_page(offline=True, service_workers="block", locale="ko-KR",
                                    viewport={"width": width, "height": 840},
                                    color_scheme="dark" if width == 320 else "light")
            page.set_default_timeout(5000)
            page.on("pageerror", lambda _: errors.append("page error"))
            page.on("websocket", lambda _: errors.append("websocket"))
            page.on("request", lambda req: errors.append("unexpected request") if req.url != url else None)
            page.goto(url)
            assert not page.evaluate("navigator.onLine")
            assert set(page.locator("#audience option").evaluate_all("opts => opts.map(o => o.value)")) == NAMES.keys()
            expect(page.locator("#audience")).to_have_value("instructor")
            expect(page.locator("#signature")).to_be_visible()
            expect(page.locator("#fingerprint")).to_be_visible()
            _guard_modes(page, cases[0])
            for case in cases:
                SMOKE["_browser"](page, entries, case)
            for target, role in (("student", "student"), ("institution", "instructor")):
                page.evaluate("target => { location.hash = target; }", target)
                expect(page.locator("#audience")).to_have_value(role)
                _cleared(page)
            # Switch modes with a completed signed result and populated inputs.
            SMOKE["_browser"](page, entries, cases[0])
            rehearsals += _rehearse(page, cases, screens, width)
            SMOKE["_browser"](page, entries, cases[0])
            page.close()
        assert not errors, errors
        return browser.version, rehearsals


def run(folder: Path, portal: Path | None = None, screens: Path | None = None):
    if not __debug__:
        raise ValueError("Assertions must be enabled")
    checked = _check(CLASSROOM, folder)
    folder = folder.resolve(strict=True)
    verification = folder / "verification"
    manifest = (verification / "delivery.json").read_bytes()
    assert checked["manifest_sha256"] == sha256(manifest).hexdigest()
    entries = _scan(folder, manifest)
    terminal = (verification / TERMINAL).read_bytes()
    builder = runpy.run_path(str(ROOT / "scripts/build_delivery_signature.py"))
    assert terminal == builder["_terminal"](manifest, False)
    if screens is not None:
        screens = screens.absolute()
        if (screens.parent.resolve(strict=True) != screens.parent or screens.is_relative_to(folder)
                or (portal is not None and screens.is_relative_to(portal.resolve(strict=True)))):
            raise ValueError("Use a new screenshot directory outside both handoffs")
        screens.mkdir(mode=0o700)
    with TemporaryDirectory(prefix="ag-classroom-smoke-") as tmp:
        work = Path(tmp).resolve(strict=True)
        (work / TERMINAL).write_bytes(terminal)
        fingerprint = SMOKE["_sign_for_test"](work, manifest)
        cases = list(_cases(folder, work, fingerprint))
        if portal is not None:
            cases.append(_portal_case(portal, folder, work, manifest))
        full_checks = 0
        for case in cases:
            role, _, pin, proof, rejected = case
            SMOKE["_cli"](proof.parent, case)
            if rejected in ("signature", "namespace", "fingerprint") or (role == "instructor" and not rejected):
                _check(CLASSROOM, folder, signature=proof, fingerprint=pin, reject=bool(rejected))
                full_checks += 1
        version, rehearsals = _offline((verification / "VERIFY.html").as_uri(), entries, cases, screens)
    assert not work.exists()
    return dict(schema="autograde.classroom-signature-smoke.v1", passed=True, disposable_key_only=True,
                publisher_verified=False, production_approved=False, chrome=version, offline=True,
                manifest_sha256=checked["manifest_sha256"], verified_roles=list(entries), widths=WIDTHS,
                portal_swap_checked=portal is not None, rejected=[case[-1] for case in cases if case[-1]],
                cli_checks=len(cases), browser_checks=len(WIDTHS) * (len(cases) + 2),
                rehearsal_checks=rehearsals, full_delivery_checks=full_checks,
                mode_checks=len(WIDTHS) * 3)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--portal", type=Path)
    parser.add_argument("--screens", type=Path)
    print(json.dumps(run(**vars(parser.parse_args())), sort_keys=True))
