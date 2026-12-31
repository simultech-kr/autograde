"""Exercise the R10.49.25 teaching handoff offline with a disposable test signer."""
from argparse import ArgumentParser
from datetime import datetime, timedelta
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import runpy
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import build_faculty_start as hub, build_teaching_receiving as kit
finally:
    sys.path.pop(0)


RELEASE = "R10.49.25"
TOOL = f"Autograde-Teaching-Verify-{RELEASE}.zip"
ROLES = {"instructor": hub.FACULTY, "student": hub.LINKS["sample-public"]}


def _tools(folder, independent, work, *, builder=kit, tool=TOOL):
    # Only run the bytes reproduced from this checkout, never a tool supplied with a delivery.
    pins = builder.prepare(folder, independent, check=True)
    raw = (independent / tool).read_bytes()
    assert sha256(raw).hexdigest() == pins[tool]
    with ZipFile(BytesIO(raw)) as package:
        assert sorted(package.namelist()) == sorted(set(pins) - {tool})
        for name in ("VERIFY.html", "Autograde-Verify.pyz", "delivery.json"):
            data = package.read(name)
            assert sha256(data).hexdigest() == pins[name]
            (work / name).write_bytes(data)
    return (work / "delivery.json").read_bytes()


def _stage(folder, work, raw):
    # This helper creates and removes the test private key before returning.
    helper = Path(__file__).with_name("check_portal_delivery_signature.py")
    pin = runpy.run_path(str(helper))["_sign_for_test"](work, raw)
    rows = json.loads(raw)["artifacts"]
    assert len(rows) == 2 and {item["audience"] for item in rows} == set(ROLES)
    for role, relative in ROLES.items():
        dest = work / role
        info = kit.stage(folder, dest, audience=role, signature=work / "evaluation.sig",
                         public_key=work / "key.pub", fingerprint=pin)
        assert info["signature_verified"] is True and info["production_approved"] is False
        name = Path(relative).name
        artifact = dest / "artifacts" / name
        assert list(artifact.parent.iterdir()) == [artifact]
        data = artifact.read_bytes()
        assert sha256(data).hexdigest() == hub.LESSON[relative]
        assert (dest / "delivery.json").read_bytes() == raw
        assert (dest / "delivery.json.sig").read_bytes() == (work / "evaluation.sig").read_bytes()
        (dest / "changed").mkdir()
        (dest / "changed" / name).write_bytes(data[:-1] + bytes([data[-1] ^ 1]))
    other = work / "other"
    other.mkdir()
    (other / "delivery.json.sig").write_bytes((work / "other.sig").read_bytes())
    for source in ("faculty-zip", "sample-private"):
        private = (folder / hub.LINKS[source]).read_bytes()
        assert sha256(private).hexdigest() == hub.LESSON[hub.LINKS[source]]
        (work / source).mkdir()
        (work / source / Path(ROLES["student"]).name).write_bytes(private)
    return pin


def _cli(work, role, other, pin, wrong):
    root = work / role
    receipt = root / "record.json"
    cmd = [sys.executable, "-ISB", work / "Autograde-Verify.pyz", "--audience", role]

    def run(code, directory=root / "artifacts", fingerprint=pin, proof=root / "delivery.json.sig", unsigned=False):
        args = ["--contents-only"] if unsigned else [
            "--fingerprint", fingerprint, "--signature", proof, "--public-key", root / "publisher.pub",
            "--receipt", receipt]
        output = subprocess.run([*cmd, "--directory", directory, *args], cwd=root,
                                capture_output=True, timeout=20)
        assert output.returncode == code and b"Traceback" not in output.stderr, output
        assert receipt.exists() == (code == 0 and not unsigned)

    run(0, unsigned=True)
    for unsigned in (True, False):
        run(1, work / other / "artifacts", unsigned=unsigned)
        run(1, root / "changed", unsigned=unsigned)
        if role == "student":
            for private in ("faculty-zip", "sample-private"):
                run(1, work / private, unsigned=unsigned)
    run(1, fingerprint=wrong)
    run(1, proof=work / "practice.sig")
    run(1, proof=work / "other.sig")
    run(0)
    assert not receipt.stat().st_mode & 0o077
    return json.loads(receipt.read_bytes())


def _receipt(data, raw, proof, role, pin, *, release=RELEASE):
    timestamp = datetime.fromisoformat(data.pop("verified_at_utc"))
    assert timestamp.utcoffset() == timedelta(0)
    assert data == {
        "schema": "autograde.cohort-receipt.v1", "audience": role, "release": release,
        "artifacts": [row for row in json.loads(raw)["artifacts"] if row["audience"] == role],
        "verification_mode": "signature", "signer_fingerprint": pin, "manifest_sha256": sha256(raw).hexdigest(),
        "signature_sha256": sha256(proof.read_bytes()).hexdigest(), "signature_verified": True,
        "production_approved": False, "receipt_signed": False,
    }


def _browser(page, work, role, other, pin, wrong, *, roles=ROLES, release=RELEASE, group="Teaching"):
    ui = page.locator
    page.goto((work / "VERIFY.html").as_uri() + "#" + role)
    name = Path(roles[role]).name
    source = work / role / "artifacts" / name
    proof = work / role / "delivery.json.sig"
    expect(ui("#" + role)).to_have_attribute("aria-pressed", "true")
    expect(ui("#needed li")).to_have_count(1)
    expect(ui("#needed li")).to_contain_text(name)
    expect(ui("#mode")).to_have_value("signature")
    expect(ui("#copy")).to_have_count(1)

    def state(expected):
        expect(ui("#result")).to_have_attribute("data-state", expected, timeout=15000)
        if expected != "success":
            expect(ui("#receipt")).to_be_hidden()
        if expected in ("idle", "failure") or role != "student":
            expect(ui("#copy")).to_be_hidden()
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")

    def run(path, expected="failure"):
        ui("#files").set_input_files(path)
        state("idle")
        ui("#run").click()
        state(expected)
        if role == "student" and expected in ("success", "partial"):
            # The download must use the exact bytes checked, even when the local
            # source disappears after verification. This is a disposable copy.
            if expected == "partial":
                path.unlink()
            with page.expect_download() as event:
                ui("#copy").click()
            assert event.value.suggested_filename == name
            assert event.value.path().read_bytes() == source.read_bytes()

    run(source)
    ui("#fp").fill(pin)
    ui("#proof").set_input_files(work / "other" / "delivery.json.sig")
    run(source)
    ui("#proof").set_input_files(proof)
    ui("#fp").fill(wrong)
    run(source)
    ui("#fp").fill(pin)
    run(source, "success")
    with page.expect_download() as saved:
        ui("#save").click()
    assert saved.value.suggested_filename == f"Autograde-{group}-Receipt-{role}-{release}.json"
    receipt = json.loads(saved.value.path().read_bytes())
    ui("#fp").fill(wrong)
    state("idle")
    ui("#fp").fill(pin)
    for mode in ("signature", "contents"):
        if mode == "contents":
            ui("#mode").select_option(mode)
            expect(ui("#fp")).to_have_value("")
            expect(ui("#proof")).to_have_value("")
        run([])
        for wrong_role, path in roles.items():
            if wrong_role != role:
                run(work / wrong_role / "artifacts" / Path(path).name)
        run(work / role / "changed" / name)
        if role == "student":
            for private in ("faculty-zip", "sample-private"):
                run(work / private / name)
    temporary = work / name
    temporary.write_bytes(source.read_bytes())
    run(temporary, "partial")
    expect(ui("#headline")).to_contain_text("발행자 미확인")
    ui("#reset").click()
    state("idle")
    expect(ui("#mode")).to_have_value("signature")
    expect(ui("#files")).to_have_value("")
    # Leave one genuine file read outstanding. Switching audience must annul
    # the in-flight result before it can offer a stale copy or receipt.
    ui("#proof").set_input_files(proof)
    ui("#fp").fill(pin)
    ui("#files").set_input_files(source)
    page.evaluate("""() => {
        const file = document.querySelector('#files').files[0];
        const read = file.arrayBuffer.bind(file);
        file.arrayBuffer = () => new Promise(resolve => {
            window.finishRead = async () => { resolve(await read()); };
            document.documentElement.dataset.reading = 'true';
        });
    }""")
    ui("#run").click()
    expect(ui("html")).to_have_attribute("data-reading", "true")
    ui("#" + other).click()
    page.evaluate("() => window.finishRead()")
    state("idle")
    expect(ui("#" + other)).to_have_attribute("aria-pressed", "true")
    expect(ui("#mode")).to_have_value("signature")
    for field in ("files", "fp", "proof"):
        expect(ui("#" + field)).to_have_value("")
    return receipt


def check(folder, independent):
    if not __debug__ or os.name != "posix":
        raise RuntimeError("Run on macOS or Ubuntu without -O.")
    with TemporaryDirectory(prefix="autograde-teaching-test-") as tmp:
        work = Path(tmp).resolve()
        raw = _tools(folder, independent, work)
        pin = _stage(folder, work, raw)
        wrong = "SHA256:" + ("A" if pin[7] != "A" else "B") + pin[8:]
        errors = []
        with sync_playwright() as pw:
            browser = pw.chromium.launch(channel="chrome", chromium_sandbox=True, downloads_path=work)
            try:
                for role, width, scheme in (("instructor", 1280, "light"), ("student", 320, "dark")):
                    other, = set(ROLES) - {role}
                    terminal = _cli(work, role, other, pin, wrong)
                    page = browser.new_page(offline=True, service_workers="block", locale="ko-KR",
                                            viewport={"width": width, "height": 840}, color_scheme=scheme)
                    page.on("pageerror", lambda e: errors.append(str(e)))
                    page.on("websocket", lambda _: errors.append("websocket"))
                    page.on("request", lambda r: errors.append("network")
                            if r.url.startswith(("http:", "https:")) else None)
                    report = _browser(page, work, role, other, pin, wrong)
                    page.close()
                    for item in (terminal, report):
                        _receipt(item, raw, work / "evaluation.sig", role, pin)
                    assert terminal == report
                    print(f"PASS · {role} · CLI and offline Chrome {width}px {scheme} · matching receipts")
                assert not errors, errors
            finally:
                browser.close()
    assert not work.exists()
    print("PASS · student copies match, wrong and renamed private files blocked, disposable test files removed")


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--folder", type=Path, required=True)
    parser.add_argument("--independent", type=Path, required=True)
    args = parser.parse_args()
    check(args.folder.absolute(), args.independent.absolute())
