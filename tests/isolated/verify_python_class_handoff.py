"""Check classroom, installation or recovery ZIPs using disposable signatures only."""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
from pathlib import Path
import runpy
import subprocess
import sys
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright


ROOT = Path(__file__).resolve().parents[2]
BUILDER = runpy.run_path(str(ROOT / "scripts/build_python_class_review.py"))
MANIFESTS = {
    "R10.7": "3ef0727c628a7c05c458f329c6534b78224cd99e841f28aeb1e8730f1393cdf5",
    "R10.9": "bbe0de2c7bb42fc9271f1017ae2ced27b376f99ceee74e11c8f41805094e2b0d",
    "R10.12": "3d3d84973a1e151f8a7bf9caed5bc652806faff28d157d01ebca580e22e4b4d5",
}


def _checked(root, *, release=BUILDER["RELEASE"]):
    tools = root / "verification"
    manifest = tools / "delivery.json"
    assert manifest.resolve() == manifest and manifest.is_file() and manifest.stat().st_size < 1 << 20
    raw = manifest.read_bytes()
    assert sha256(raw).hexdigest() == MANIFESTS[release]
    records = json.loads(raw)["artifacts"]
    assert len(records) == 7 and all(row["release"] == release for row in records)
    contents = {}
    for role in ("student", "instructor", "institution"):
        assert {p.name for p in (root / role).iterdir()} == {
            row["name"] for row in records if row["audience"] == role}
        for row in records:
            if row["audience"] == role:
                path = root / role / row["name"]
                assert path.resolve() == path and path.is_file() and path.stat().st_size == row["size"]
                content = path.read_bytes()
                assert sha256(content).hexdigest() == row["sha256"]
                contents[row["name"]] = role, content
    # Validate the HTML and PYZ against the trusted local generator before use.
    for filename, expected in BUILDER["verifier_files"](contents, release=release).items():
        path = tools / filename
        assert path.resolve() == path and path.read_bytes() == expected
    return records, raw


def _institution(root, release):
    # Derive both online-independent verification tools from trusted code and
    # the reviewed originals before opening any executable from the delivery.
    build = runpy.run_path(str(ROOT / "scripts/build_institution_handoff.py"))
    names = ("Python-Recovery",) if release == "R10.11" else ("Institution-Evaluation", "Installation-Review")
    artifacts = [root / f"Autograde-{name}-{release}.zip" for name in names]
    raw = build["_manifest"](artifacts)
    tools = root / "verification"
    for name, content in (("delivery.json", raw), ("VERIFY.html", build["_page"](raw)),
                          ("Autograde-Verify.pyz", build["DELIVERY"]["_terminal"](raw, False))):
        file = tools / name
        assert file.resolve(strict=True) == file and file.is_file() and file.stat().st_size == len(content)
        assert file.read_bytes() == content
    rows = json.loads(raw)["artifacts"]
    assert len(rows) == len(names) and all(
        row["audience"] == "institution" and row["release"] == release for row in rows)
    return rows, raw


def run(root, *, release=BUILDER["RELEASE"], institution=False):
    if not __debug__:
        raise ValueError("Run with assertions enabled")
    root = root.resolve(strict=True)
    records, raw = _institution(root, release) if institution else _checked(root, release=release)
    tools = root / "verification"
    with TemporaryDirectory(prefix="ag-evaluation-disposable-") as scratch:
        folder = Path(scratch).resolve()
        env = {"HOME": str(folder), "LC_ALL": "C", "SSH_ASKPASS_REQUIRE": "never", "PATH": "/usr/bin:/bin"}

        def keygen(*args, data=None):
            return subprocess.run(["/usr/bin/ssh-keygen", *args], env=env, cwd=folder, timeout=20,
                                  capture_output=True, check=True, input=data).stdout

        keygen("-q", "-t", "ed25519", "-C", "disposable-test", "-N", "", "-f", "key")
        pin = keygen("-E", "sha256", "-lf", "key.pub").decode().split()[1]
        proof = folder / "test.sig"
        proof.write_bytes(keygen("-Y", "sign", "-f", "key", "-n", "autograde-evaluation-v1@simultech-kr", data=raw))
        (folder / "key").unlink()

        def cli(path, role, ok):
            tested = subprocess.run([sys.executable, "-IB", tools / "Autograde-Verify.pyz",
                                     "--signature", proof, "--public-key", folder / "key.pub", "--fingerprint", pin,
                                     "--audience", role, "--artifact", path],
                                    env=env, cwd=folder, capture_output=True, timeout=20)
            assert tested.returncode == (0 if ok else 1)
            if ok:
                assert "확인 완료" in tested.stdout.decode() and f" · {release} · {path.name}" in tested.stdout.decode()
            else:
                reason = "파일의 크기 또는 SHA-256" if path.parent == folder else "선택한 수령 대상"
                assert "확인 실패" in tested.stderr.decode() and reason in tested.stderr.decode()

        url = (tools / "VERIFY.html").as_uri()
        errors = []
        with sync_playwright() as pw, pw.chromium.launch(channel="chrome") as browser:
            page = browser.new_page(locale="ko-KR", service_workers="block", offline=True)
            page.on("request", lambda r: errors.append("external") if r.url != url else None)
            page.on("pageerror", lambda _: errors.append("error"))
            page.goto(url)
            ui = page.locator
            ui("#signature").set_input_files(proof)
            ui("#fingerprint").fill(pin)
            result = ui("#result")

            def check(path, role, ok):
                cli(path, role, ok)
                if institution:
                    expect(ui("#audience")).to_be_hidden()
                    expect(ui("#audience")).to_have_value("institution")
                else:
                    ui("#audience").select_option(role)
                ui("#artifact").set_input_files(path)
                expect(ui("#receipt")).to_be_hidden()
                ui("#verify").click()
                expect(result).to_have_attribute("data-state", "success" if ok else "failure", timeout=12_000)
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                if not ok:
                    expect(ui("#receipt")).to_be_hidden()

            for i, record in enumerate(records):
                page.set_viewport_size({"width": 320 if i % 2 else 1280, "height": 810})
                page.emulate_media(color_scheme="dark" if i % 2 else "light")
                path = (root if institution else root / record["audience"]) / record["name"]
                check(path, record["audience"], True)
                expect(ui("#checked")).to_contain_text(f" · {release} · {path.name}")
                expect(ui("#hash")).to_have_text(record["sha256"])
                if institution:
                    cli(path, "student", False)
                    cli(path, "instructor", False)
                    if release == "R10.11":
                        expect(ui("h1")).to_have_text("R10.11 복원 시험 파일 확인")
                        expect(ui(".intro")).to_contain_text("전산 담당자 전용")
                        page.set_viewport_size({"width": 320, "height": 810})
                        page.emulate_media(color_scheme="dark")
                        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                else:
                    check(path, "student" if record["audience"] != "student" else "instructor", False)
                bad = folder / path.name
                with path.open("rb") as source, bad.open("xb") as altered:
                    data = source.read()
                    altered.write(data[:-1])
                    altered.write(bytes([data[-1] ^ 1]))
                check(bad, record["audience"], False)
                bad.unlink()
            if institution:
                ui("#reset").click()
                expect(ui("#audience")).to_have_value("institution")
                expect(ui("#artifact")).to_be_focused()
                expect(ui("#receipt")).to_be_hidden()
            assert not errors
            return dict(browser=browser.version, release=release, offline=True, tools=["Chrome", "CLI"], approved=False,
                        disposable_signature=True, originals=len(records), wrong_recipient=len(records),
                        changed_last_byte=len(records), institution_only=institution)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--release")
    parser.add_argument("--institution", action="store_true", help="Use the fixed-role institution verifier")
    parser.add_argument("--delivery", type=Path, required=True)
    args = parser.parse_args()
    choices = ("R10.11", "R10.10", "R10.8", "R10.4") if args.institution else BUILDER["RELEASES"]
    release = args.release or ("R10.10" if args.institution else BUILDER["RELEASE"])
    if release not in choices:
        parser.error("Choose a matching release from " + ", ".join(choices))
    print(json.dumps(run(args.delivery, release=release, institution=args.institution)))
