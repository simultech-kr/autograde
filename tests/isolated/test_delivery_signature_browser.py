"""Verify real SSHSIG handoffs in offline Chrome with disposable signers only."""
from pathlib import Path
import runpy
import subprocess
import tempfile

import pytest


ROOT = Path(__file__).resolve().parents[2]


def _temporary_signatures(manifest):
    """Sign the same bytes in both namespaces, then discard the private key."""
    with tempfile.TemporaryDirectory(prefix="ag-signature-test-") as tmp:
        def keygen(*args, data=None):
            return subprocess.run(
                ["/usr/bin/ssh-keygen", *args], cwd=tmp, input=data, capture_output=True, check=True,
                env={"HOME": tmp, "PATH": "/usr/bin:/bin", "LC_ALL": "C", "SSH_ASKPASS_REQUIRE": "never"},
                timeout=20,
            ).stdout

        keygen("-q", "-t", "ed25519", "-C", "disposable-browser-test", "-N", "", "-f", "key")
        fingerprint = keygen("-E", "sha256", "-lf", "key.pub").decode("ascii").split()[1]
        signed = {
            mode: keygen("-Y", "sign", "-f", "key", "-n", f"autograde-{mode}-v1@simultech-kr", data=manifest)
            for mode in ("evaluation", "practice")
        }
    return fingerprint, signed


def _file(name, contents):
    return {"name": name, "mimeType": "application/octet-stream", "buffer": contents}


def test_deliveries_only_match_the_selected_recipient_and_trusted_signer(request):
    channel = request.config.getoption("--python-editor-browser")
    if not channel:
        pytest.skip("Run with --python-editor-browser chrome on a Mac or Ubuntu with OpenSSH")
    from playwright.sync_api import expect, sync_playwright

    builder = runpy.run_path(str(ROOT / "scripts/build_delivery_signature.py"))
    with tempfile.TemporaryDirectory(prefix="ag-offline-acceptance-") as tmp:
        base = Path(tmp).resolve()
        practice, evaluation = base / "practice", base / "evaluation"
        builder["practice"](practice)
        builder["build"](evaluation)
        starter = practice / "Signal-Practice.html"
        original = starter.read_bytes()
        # A valid name and byte count must not be mistaken for an exact match.
        changed = _file(starter.name, original[:-1] + bytes([original[-1] ^ 1]))
        fingerprint, signatures = _temporary_signatures((evaluation / "delivery.json").read_bytes())
        practice_pin = (practice / "fingerprint.txt").read_text().strip()
        assert fingerprint != practice_pin
        practice_url = (practice / "START.html").as_uri()
        evaluation_url = (evaluation / "VERIFY.html").as_uri()
        with sync_playwright() as pw:
            browser = pw.chromium.launch(channel=channel, headless=True)
            try:
                page = browser.new_page(locale="ko-KR", offline=True, service_workers="block")
                page.set_default_timeout(5000)
                errors, requests = [], []
                page.on("pageerror", lambda error: errors.append(str(error)))
                page.on("request", lambda req: requests.append(req.url))
                result = page.locator("#result")
                artifact = page.locator("#artifact")
                audience = page.locator("#audience")
                signature = page.locator("#signature")
                signer = page.locator("#fingerprint")

                def verify(expected, trigger="#verify"):
                    page.locator(trigger).click()
                    expect(result).to_have_attribute("data-state", expected)
                    expect(result).to_be_visible()
                    assert result.inner_text().strip()
                    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")

                for width, scheme in ((320, "dark"), (1280, "light")):
                    page.set_viewport_size({"width": width, "height": 820})
                    page.emulate_media(color_scheme=scheme)
                    page.goto(practice_url)
                    expect(audience).to_have_value("student")
                    expect(result).to_have_attribute("role", "status")
                    verify("success", "#sample-good")
                    verify("failure", "#sample-bad")
                    artifact.set_input_files(starter)
                    verify("success")
                    audience.select_option("instructor")
                    expect(result).not_to_have_attribute("data-state", "success")
                    verify("failure")
                    audience.select_option("student")
                    verify("success")
                    artifact.set_input_files(changed)
                    expect(result).not_to_have_attribute("data-state", "success")
                    verify("failure")
                    artifact.set_input_files(starter)
                    verify("success")

                    page.goto(evaluation_url)
                    expect(result).to_have_attribute("role", "status")
                    audience.select_option("student")
                    signer.fill(practice_pin)
                    signature.set_input_files(practice / "delivery.json.sig")
                    artifact.set_input_files(starter)
                    verify("failure")
                    signer.fill(fingerprint)
                    signature.set_input_files(_file("delivery.json.sig", signatures["evaluation"]))
                    verify("success")
                    signer.fill(practice_pin)
                    expect(result).not_to_have_attribute("data-state", "success")
                    verify("failure")
                    signer.fill(fingerprint)
                    verify("success")
                    # The expected key, delivery list and file all match. Only the namespace differs.
                    signature.set_input_files(_file("delivery.json.sig", signatures["practice"]))
                    expect(result).not_to_have_attribute("data-state", "success")
                    verify("failure")
                    signature.set_input_files(_file("delivery.json.sig", signatures["evaluation"]))
                    verify("success")
                    artifact.set_input_files(changed)
                    expect(result).not_to_have_attribute("data-state", "success")
                    verify("failure")
                assert not errors
                assert all(url in {practice_url, evaluation_url} for url in requests)
            finally:
                browser.close()
