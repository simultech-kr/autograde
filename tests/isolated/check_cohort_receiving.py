"""Opt-in offline .24 ZIP handoff with a disposable signer and the actual faculty packages."""
import argparse
from datetime import datetime, timedelta
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import build_cohort_receiving as bundle
finally:
    sys.path.pop(0)


ROLES = ("instructor", "institution")


def _verify_tools(tools, raw):
    # Do not run a verifier supplied with a delivery. Check the inputs against
    # this checkout before copying only these exact bytes into the private test.
    files = {"delivery.json": raw, "VERIFY.html": bundle.screen(raw), "Autograde-Verify.pyz": bundle.terminal(raw)}
    for name, data in files.items():
        assert bundle._read(tools / name, len(data)) == data, name
    return files


def _unpack_reviewed(archive, work):
    raw = bundle._read(archive, 1 << 20)
    pins = bundle.hub.VERIFIERS
    assert sha256(raw).hexdigest() == pins[bundle.TOOL], "Unreviewed receiving ZIP"
    expanded = work / "expanded"
    expanded.mkdir(mode=0o700)
    with ZipFile(BytesIO(raw)) as package:
        names = sorted(set(pins) - {bundle.TOOL})
        assert sorted(package.namelist()) == names
        for name in names:
            data = package.read(name)
            assert sha256(data).hexdigest() == pins[name]
            (expanded / name).write_bytes(data)
    # Invalid report placement and a missing backup have different exit codes.
    # Neither may be mistaken for a completed recovery.
    report = work / "no-backup.json"
    root = work / "not-an-installation"
    cmd = [sys.executable, "-ISB", expanded / "check_cohort_restore.py", "--root", root,
           "--backup", work / "absent", "--backup-sha256", "0"*64, "--report", report]
    assert subprocess.run(cmd, capture_output=True, timeout=15).returncode == 1
    assert not report.exists()
    root.mkdir(mode=0o700)
    assert subprocess.run(cmd, capture_output=True, timeout=15).returncode == 2
    data = report.read_bytes()
    assert report.stat().st_mode & 0o777 == 0o600 and str(work).encode() not in data
    status = json.loads(data)
    assert status["ok"] is status["restored"] is status["services_started"] is status["production_approved"] is False
    print("PASS · independent tool ZIP and private backup failure report")
    return expanded


def _stage(work, folder, raw, env):
    def ssh(*args, stdin=None):
        return subprocess.run(["/usr/bin/ssh-keygen", *args], cwd=work, env=env, input=stdin, check=True,
                              capture_output=True, timeout=15).stdout

    ssh("-q", "-t", "ed25519", "-N", "", "-C", "disposable-check-only", "-f", "key")
    fingerprint = ssh("-lf", "key.pub", "-E", "sha256").decode().split()[1]
    proof = work / "test.sig"
    proof.write_bytes(ssh("-Y", "sign", "-n", bundle.NAMESPACE, "-f", "key", stdin=raw))
    (work / "delivery.json.sig").write_bytes(ssh(
        "-Y", "sign", "-n", "autograde-practice-v1@simultech-kr", "-f", "key", stdin=raw))
    (work / "key").unlink()
    for role in ROLES:
        info = bundle.stage(folder, work / role, audience=role, signature=proof,
                            public_key=work / "key.pub", fingerprint=fingerprint)
        assert info["signature_verified"] and not info["production_approved"]
        assert len(info["files"]) == (1 if role == "instructor" else 3)
        assert b"disposable-check-only" not in (work / role / "publisher.pub").read_bytes()
    return fingerprint


def _cli(work, role, pin, wrong_pin, env):
    root = work / role
    receipt = root / "record.json"

    def run(fingerprint=pin, directory="artifacts", signature="delivery.json.sig"):
        result = subprocess.run([sys.executable, "-ISB", work / "Autograde-Verify.pyz", "--audience", role,
                                 "--directory", directory, "--signature", signature,
                                 "--public-key", "publisher.pub", "--fingerprint", fingerprint,
                                 "--receipt", receipt.name], env=env, cwd=root, capture_output=True, timeout=20)
        assert b"Traceback" not in result.stderr
        return result.returncode

    other = next(name for name in ROLES if name != role)
    assert run(wrong_pin) == run(directory=work / other / "artifacts") == 1 and not receipt.exists()
    assert run(signature=work / "delivery.json.sig") == 1 and not receipt.exists()
    assert run(directory=work / "changed" / role) == 1 and not receipt.exists()
    assert run() == 0
    data = receipt.read_bytes()
    assert not receipt.stat().st_mode & 0o077
    assert run() == 1 and receipt.read_bytes() == data
    return json.loads(data)


def _receipt(data, raw, proof, role, pin):
    timestamp = datetime.fromisoformat(data.pop("verified_at_utc"))
    assert timestamp.utcoffset() == timedelta(0)
    assert data == {
        "schema": "autograde.cohort-receipt.v1", "audience": role, "release": "R10.49.24",
        "artifacts": [row for row in json.loads(raw)["artifacts"] if row["audience"] == role],
        "verification_mode": "signature", "signer_fingerprint": pin, "manifest_sha256": sha256(raw).hexdigest(),
        "signature_sha256": sha256(proof.read_bytes()).hexdigest(), "signature_verified": True,
        "production_approved": False, "receipt_signed": False,
    }


def _browser(page, work, raw, role, pin, wrong_pin, terminal):
    ui = page.locator
    paths = [work / role / "artifacts" / row["name"] for row in terminal["artifacts"]]
    proof = work / role / "delivery.json.sig"
    other = next(name for name in ROLES if name != role)
    foreign = next((work / other / "artifacts").iterdir())
    files, mode = ui("#files"), ui("#mode")
    ui("#" + role).click()
    expect(mode).to_have_value("signature")
    expect(ui("#needed li")).to_have_count(len(paths))

    def state(value):
        expect(ui("#result")).to_have_attribute("data-state", value, timeout=15000)
        if value in {"failure", "idle", "partial"}:
            expect(ui("#receipt")).to_be_hidden()
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")

    def check(items, expected="failure"):
        files.set_input_files(items)
        expect(ui("#receipt")).to_be_hidden()
        ui("#run").click()
        state(expected)

    def download():
        with page.expect_download() as finished:
            ui("#save").click()
        assert finished.value.suggested_filename.endswith(".json")
        return json.loads(finished.value.path().read_bytes())

    state("idle")
    ui("#fp").fill(pin)
    check(paths)
    ui("#proof").set_input_files(work / "delivery.json.sig")
    check(paths)
    ui("#proof").set_input_files(proof)
    ui("#fp").fill(wrong_pin)
    check(paths)
    ui("#fp").fill(pin)
    check([foreign])
    if len(paths) > 1:
        check(paths[:-1])
        expect(ui('#needed li[data-state="fail"]')).to_have_count(1)
        check([*paths, foreign])
        check([*paths[:-1], paths[0]])
    for i, path in enumerate(paths):
        check([*paths[:i], work / "changed" / role / path.name, *paths[i + 1:]])
        expect(ui('#needed li[data-state="fail"]')).to_contain_text(path.name)
    check(paths[::-1], "success")
    result = download()
    _receipt(result, raw, proof, role, pin)
    assert result == terminal
    ui("#fp").fill(wrong_pin)
    state("idle")
    ui("#run").click()
    state("failure")
    mode.select_option("contents")
    expect(ui("#trust")).to_be_hidden()
    for field in (ui("#fp"), ui("#proof")):
        expect(field).to_have_value("")
    check(paths, "partial")
    expect(ui("#localOnly")).to_be_visible()
    check([foreign])
    ui("#reset").click()
    state("idle")
    for field in (files, ui("#proof"), ui("#fp")):
        expect(field).to_have_value("")
    expect(mode).to_have_value("signature")
    print(f"PASS · {role}, ZIP count {len(paths)}, matching browser and CLI receipts, scope and recovery")


def check(folder, tools=None):
    if not __debug__ or os.name != "posix":
        raise RuntimeError("Use Python 3.12 on macOS or Ubuntu without -O.")
    raw = bundle.manifest()
    with TemporaryDirectory(prefix="autograde-cohort-") as scratch:
        work = Path(scratch).resolve()
        env = {"HOME": str(work), "LC_ALL": "C", "SSH_ASKPASS_REQUIRE": "never"}
        if tools is None:
            tools = work / "tools"
            bundle.prepare(folder, tools)
        if tools.is_file():
            tools = _unpack_reviewed(tools, work)
        for name, data in _verify_tools(tools, raw).items():
            (work / name).write_bytes(data)
        pin = _stage(work, folder, raw, env)
        wrong = "SHA256:" + ("A" if pin[7] != "A" else "B") + pin[8:]
        reports = {}
        for role in ROLES:
            changed = work / "changed" / role
            changed.mkdir(parents=True)
            for path in (work / role / "artifacts").iterdir():
                content = bytearray(path.read_bytes())
                content[-1] ^= 1
                (changed / path.name).write_bytes(content)
            reports[role] = _cli(work, role, pin, wrong, env)
            _receipt(reports[role], raw, work / role / "delivery.json.sig", role, pin)
        with sync_playwright() as pw:
            browser = pw.chromium.launch(channel="chrome", chromium_sandbox=True, downloads_path=work)
            try:
                page = browser.new_page(offline=True, service_workers="block", locale="ko-KR")
                errors = []
                page.on("pageerror", lambda _: errors.append("JavaScript error"))
                page.on("request", lambda r: errors.append("network") if r.url.startswith(("http:", "https:")) else None)
                page.goto((work / "VERIFY.html").as_uri())
                for role, width, scheme in (("instructor", 1280, "light"), ("institution", 320, "dark")):
                    page.set_viewport_size(dict(width=width, height=840))
                    page.emulate_media(color_scheme=scheme)
                    _browser(page, work, raw, role, pin, wrong, reports[role])
                assert not errors, errors
            finally:
                browser.close()
    assert not work.exists()
    print("PASS · offline Chrome, disposable signature, all temporary files removed")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--folder", required=True, type=Path, help="Autograde-Python-First-Class folder")
    parser.add_argument("--tools", type=Path, help="Trusted verifier directory or reviewed verifier ZIP")
    args = parser.parse_args()
    check(args.folder.absolute(), args.tools.absolute() if args.tools else None)
