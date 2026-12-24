"""Exercise portal evaluation file verification in offline Chrome and OpenSSH.

Usage: python -IB tests/isolated/check_portal_delivery_signature.py <handoff>
All signatures and key material are disposable. This is not a signing tool.
"""
from __future__ import annotations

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
CHUNK = 8 << 20


def _sign_for_test(work: Path, manifest: bytes) -> str:
    """Leave only temporary detached proofs and public key during verification."""
    with TemporaryDirectory(dir=work) as secret:
        def ssh(*args, data=None):
            return subprocess.run(
                ["/usr/bin/ssh-keygen", *args], cwd=secret, input=data,
                env={"HOME": secret, "LC_ALL": "C", "PATH": "/usr/bin:/bin", "SSH_ASKPASS_REQUIRE": "never"},
                capture_output=True, check=True, timeout=15,
            ).stdout

        ssh("-q", "-t", "ed25519", "-C", "disposable-evaluation-test", "-N", "", "-f", "key")
        fingerprint = ssh("-E", "sha256", "-lf", "key.pub").decode("ascii").split()[1]
        shutil.copyfile(Path(secret) / "key.pub", work / "key.pub")
        for name, mode, body in (("evaluation", "evaluation", manifest),
                                 ("practice", "practice", manifest),
                                 ("other", "evaluation", manifest + b" ")):
            proof = ssh("-Y", "sign", "-f", "key", "-n", f"autograde-{mode}-v1@simultech-kr", data=body)
            (work / (name + ".sig")).write_bytes(proof)
    return fingerprint


def _scan(folder, manifest, release):
    edition, suffix, ubuntu = release.partition("-ubuntu-")
    classroom = edition in ("R10.40", "R10.41")
    pinned_teacher = classroom or edition in ("R10.36", "R10.37", "R10.38", "R10.39")
    faculty = "R10.39" if classroom else {"R10.36": "R10.35.2", "R10.37": "R10.35.2"}.get(edition, edition)
    assert faculty in ("R10.33", "R10.34", "R10.34.1", "R10.35", "R10.35.1", "R10.35.2", "R10.38", "R10.39")
    if suffix:
        assert not classroom and edition not in ("R10.37", "R10.38", "R10.39")
        assert faculty in ("R10.35.1", "R10.35.2") and ubuntu in ("arm64", "amd64")
    if faculty in ("R10.35", "R10.35.1", "R10.35.2", "R10.38", "R10.39"):
        host = f"ubuntu-{ubuntu}" if ubuntu else "macos-arm64"
        server = edition if pinned_teacher else "R10.35"
        bundle = f"Autograde-Portal-{server}-{host}.zip"
    else:
        server = "R10.34" if faculty == "R10.34.1" else faculty
        bundle = f"Autograde-Portal-{server}-macos-arm64-review2.zip"
    package = "Classroom" if classroom else "Demo"
    files = {
        "student": "Autograde-Python-Lab.zip",
        "instructor": f"Autograde-Python-{package}-{faculty}.zip",
        "institution": bundle,
    }
    data = json.loads(manifest)
    assert data["schema"] == "autograde.delivery.v1" and data["production_approved"] is False
    entries = {item["audience"]: item for item in data["artifacts"]}
    assert len(data["artifacts"]) == len(files) and list(entries) == list(files)
    for audience, filename in files.items():
        entry = entries[audience]
        assert entry["name"] == filename and entry["release"] == release
        digest, chunks = sha256(), []
        artifact = folder / audience / filename
        assert artifact.stat().st_size == entry["size"]
        with artifact.open("rb") as stream:
            while block := stream.read(CHUNK):
                chunks.append(sha256(block).hexdigest())
                digest.update(block)
        assert digest.hexdigest() == entry["sha256"]
        if "chunks" in entry:
            assert entry["chunks"] == chunks
    return entries


def _cases(folder, work, fingerprint, entries):
    paths = {role: folder / role / entry["name"] for role, entry in entries.items()}
    good = work / "evaluation.sig"
    for role, artifact in paths.items():
        yield role, artifact, fingerprint, good, None
    yield "student", paths["instructor"], fingerprint, good, "audience"
    wrong = "SHA256:" + ("A" if fingerprint[7] != "A" else "B") + fingerprint[8:]
    yield "student", paths["student"], wrong, good, "fingerprint"
    yield "student", paths["student"], fingerprint, work / "practice.sig", "namespace"
    yield "student", paths["student"], fingerprint, work / "other.sig", "signature"
    # Change a single byte in the last segment without changing filename or length.
    damaged = work / paths["institution"].name
    shutil.copyfile(paths["institution"], damaged)
    assert damaged.stat().st_size > CHUNK
    with damaged.open("r+b") as stream:
        stream.seek(-1, 2)
        last = stream.read(1)
        stream.seek(-1, 2)
        stream.write(bytes([last[0] ^ 1]))
    yield "institution", damaged, fingerprint, good, "content"


def _cli(work, case):
    role, artifact, fingerprint, signature, rejected = case
    result = subprocess.run(
        [sys.executable, "-ISB", str(work / "Autograde-Verify.pyz"),
         "--signature", str(signature), "--public-key", str(work / "key.pub"),
         "--fingerprint", fingerprint, "--artifact", str(artifact), "--audience", role],
        cwd=work, env={"HOME": str(work), "PATH": "/usr/bin:/bin", "LC_ALL": "C", "TMPDIR": str(work)},
        capture_output=True, encoding="utf-8", timeout=30,
    )
    if rejected:
        messages = {"audience": "수령 대상", "fingerprint": "지문", "namespace": "서명",
                    "signature": "서명", "content": "SHA-256"}
        assert result.returncode == 1 and not result.stdout, rejected
        assert "기관 평가판 확인 실패" in result.stderr and messages[rejected] in result.stderr, rejected
    else:
        assert result.returncode == 0 and not result.stderr, role
        assert "기관 평가판 확인 완료" in result.stdout and artifact.name in result.stdout


def _browser(page, entries, case):
    role, artifact, fingerprint, signature, rejected = case
    page.locator("#audience").select_option(role)
    page.locator("#fingerprint").fill(fingerprint)
    page.locator("#signature").set_input_files(signature)
    page.locator("#artifact").set_input_files(artifact)
    result = page.locator("#result")
    expect(result).to_have_attribute("data-state", "idle")
    expect(page.locator("#receipt")).to_be_hidden()
    page.locator("#verify").click()
    expect(result).to_have_attribute("data-state", "failure" if rejected else "success", timeout=30_000)
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    if rejected:
        messages = {"audience": "수령 대상", "fingerprint": "지문", "namespace": "서명 용도",
                    "signature": "서명", "content": "파일 내용"}
        expect(page.locator("#headline")).to_contain_text(messages[rejected])
        expect(page.locator("#receipt")).to_be_hidden()
        expect(page.locator("#hash")).to_be_empty()
    else:
        expect(page.locator("#receipt")).to_be_visible()
        expect(page.locator("#checked")).to_contain_text(artifact.name)
        expect(page.locator("#hash")).to_have_text(entries[role]["sha256"])


def run(folder: Path):
    if not __debug__:
        raise ValueError("Assertions must be enabled")
    desk = runpy.run_path(str(ROOT / "scripts/build_portal_delivery.py"))
    checked = desk["check"](folder)
    folder = folder.resolve(strict=True)
    verification = folder / "verification"
    manifest = (verification / "delivery.json").read_bytes()
    assert checked["manifest_sha256"] == sha256(manifest).hexdigest()
    entries = _scan(folder, manifest, checked["release"])
    server_uname = {"amd64": "x86_64", "arm64": "aarch64", "": "arm64"}[
        checked["release"].partition("-ubuntu-")[2]]
    builder = runpy.run_path(str(ROOT / "scripts/build_delivery_signature.py"))
    terminal = (verification / "Autograde-Verify.pyz").read_bytes()
    assert terminal == builder["_terminal"](manifest, False), "Unexpected terminal verifier"
    url = (verification / "VERIFY.html").as_uri()
    with TemporaryDirectory(prefix="ag-signature-smoke-") as tmp:
        work = Path(tmp).resolve(strict=True)
        (work / "Autograde-Verify.pyz").write_bytes(terminal)
        fingerprint = _sign_for_test(work, manifest)
        cases = list(_cases(folder, work, fingerprint, entries))
        for index in (0, 4, 5, 6):
            _, _, key, proof, rejected = cases[index]
            result = subprocess.run(
                [sys.executable, "-ISB", str(ROOT / "scripts/build_portal_delivery.py"),
                 "check-signed", str(folder), "--server-uname", server_uname, "--signature", str(proof),
                 "--public-key", str(work / "key.pub"), "--fingerprint", key],
                capture_output=True, timeout=30)
            if rejected:
                assert result.returncode != 0 and not result.stdout
            else:
                assert result.returncode == 0
                entire = json.loads(result.stdout)
                assert entire["evaluation_signature_matches_fingerprint"] is True
                assert entire["production_approved"] is False and entire["recipients"] == list(entries)
                assert entire["release"] == checked["release"]
        for case in cases:
            _cli(work, case)
        with sync_playwright() as pw, pw.chromium.launch(channel="chrome", headless=True) as browser:
            page = browser.new_page(offline=True, locale="ko-KR", service_workers="block")
            page.set_default_timeout(5000)
            errors = []
            page.on("pageerror", lambda _: errors.append("page error"))
            page.on("request", lambda req: errors.append("external request") if req.url != url else None)
            page.on("websocket", lambda _: errors.append("websocket"))
            for width, theme in ((1280, "light"), (320, "dark")):
                page.set_viewport_size({"width": width, "height": 840})
                page.emulate_media(color_scheme=theme)
                page.goto(url)
                assert not page.evaluate("navigator.onLine")
                for case in cases:
                    _browser(page, entries, case)
                # A failure must not prevent recovery with the original large ZIP.
                _browser(page, entries, cases[2])
            assert not errors, errors
            version = browser.version
    assert not work.exists()
    return {
        "schema": "autograde.portal-signature-smoke.v1", "passed": True, "disposable_key_only": True,
        "publisher_verified": False, "production_approved": False, "chrome": version, "offline": True,
        "manifest_sha256": sha256(manifest).hexdigest(), "verified_roles": list(entries),
        "rejected": [case[-1] for case in cases if case[-1]], "cli_checks": len(cases),
        "browser_checks": 2 * (len(cases) + 1), "widths": [1280, 320], "full_delivery_checks": 4,
    }


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("Usage: check_portal_delivery_signature.py <handoff directory>")
    print(json.dumps(run(Path(sys.argv[1])), sort_keys=True))
