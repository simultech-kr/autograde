"""Check institutional receiving tools offline using only a disposable test identity."""
from argparse import ArgumentParser
from hashlib import sha256
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "tests/isolated")]
from check_portal_delivery_signature import _sign_for_test
from scripts import build_delivery_signature as tools
from scripts.maintenance import qa_run
from scripts.qa_files import _cli_path, _read


def _review(kit, artifact):
    manifest = _read(kit / "delivery.json", 1 << 20)
    entry = tools.CLI["_select"](manifest, artifact.name, "institution")
    tools.CLI["_check_content"](artifact, entry)
    page, cli = _read(kit / "VERIFY.html", 2 << 20), _read(kit / "Verify.pyz", 2 << 20)
    assert page == tools._page(manifest, institution_only=True)
    assert cli == tools._terminal(manifest, False)
    return manifest, entry, page, cli


def _terminal(home, artifact, pin, signature, failure):
    args = [sys.executable, "-ISB", home / "Verify.pyz", "--public-key", home / "key.pub",
            "--fingerprint", pin, "--audience", "institution", "--artifact", artifact]
    if signature:
        args.extend(["--signature", signature])
    proc = subprocess.run(args, cwd=home, capture_output=True, encoding="utf-8", timeout=120,
                          stdin=subprocess.DEVNULL, env=dict(HOME=str(home), TMPDIR=str(home),
                                                            PATH="/usr/bin:/bin", LC_ALL="C"))
    if not failure:
        assert proc.returncode == 0 and not proc.stderr
        assert artifact.name in proc.stdout and "확인 완료 · 기관 담당자" in proc.stdout
    elif not signature:
        assert proc.returncode == 2 and not proc.stdout and "필수 항목" in proc.stderr
    else:
        assert proc.returncode == 1 and not proc.stdout and "확인 실패" in proc.stderr
        assert {"지문": "지문", "서명": "서명", "파일 내용": "SHA-256", "목록": "이름"}[failure] in proc.stderr


def _browser(page, entry, artifact, pin, signature, failure):
    page.locator("#artifact").set_input_files(artifact)
    page.locator("#fingerprint").fill(pin)
    page.locator("#signature").set_input_files(signature or [])
    expect(page.locator("#receipt")).to_be_hidden()
    expect(page.locator("#result")).to_have_attribute("data-state", "idle")
    page.locator("#verify").click()
    expect(page.locator("#result")).to_have_attribute("data-state", "failure" if failure else "success",
                                                     timeout=120_000)
    if failure:
        expect(page.locator("#headline")).to_contain_text(failure)
        expect(page.locator("#receipt")).to_be_hidden()
        expect(page.locator("#hash")).to_be_empty()
    else:
        expect(page.locator("#receipt")).to_be_visible()
        expect(page.locator("#checked")).to_have_text(f'전산 담당자 · {entry["release"]} · {entry["name"]}')
        expect(page.locator("#hash")).to_have_text(entry["sha256"])
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")


def run(kit, artifact, output):
    assert not output.is_relative_to(kit.resolve(strict=True))
    manifest, entry, html, terminal = _review(kit, artifact)
    with qa_run.attempt(output, ROOT.parent / "output") as (work, report):
        # Even on assertion failure the proofs and test identity must not survive.
        with TemporaryDirectory(dir=work) as folder:
            home = Path(folder)
            (home / "Verify.pyz").write_bytes(terminal)
            (home / "VERIFY.html").write_bytes(html)
            pin = _sign_for_test(home, manifest)
            wrong = "SHA256:" + ("A" if pin[7] != "A" else "B") + pin[8:]
            proof = home / "evaluation.sig"
            renamed = home / "not-on-the-list (1).zip"
            renamed.write_bytes(b"wrong filename")
            cases = [(artifact, pin, None, "서명"), (artifact, wrong, proof, "지문"),
                     (artifact, pin, home / "other.sig", "서명"), (renamed, pin, proof, "목록")]
            # A sparse file of the same length exercises content checks without copying the ZIP.
            changed = home / artifact.name
            with changed.open("xb") as stream:
                stream.truncate(entry["size"])
            cases.append((changed, pin, proof, "파일 내용"))
            cases.append((artifact, pin, proof, None))
            for case in cases:
                _terminal(home, *case)
            url = (home / "VERIFY.html").as_uri()
            errors = []
            with sync_playwright() as pw, pw.chromium.launch(
                    channel="chrome", headless=True, chromium_sandbox=True,
                    args=["--host-resolver-rules=MAP * ~NOTFOUND"]) as browser:
                page = browser.new_page(offline=True, service_workers="block", locale="ko-KR")
                page.set_default_timeout(6000)
                page.on("pageerror", lambda _: errors.append("page"))
                page.on("websocket", lambda _: errors.append("socket"))
                page.on("request", lambda req: errors.append("external") if req.url != url else None)
                for width, theme in ((1280, "light"), (320, "dark")):
                    page.set_viewport_size({"width": width, "height": 840})
                    page.emulate_media(color_scheme=theme)
                    page.goto(url)
                    assert not page.evaluate("navigator.onLine")
                    assert not page.locator("select,.examples").count()
                    expect(page.locator("#audience")).to_have_value("institution")
                    for case in cases:
                        _browser(page, entry, *case)
                    page.locator("#reset").click()
                    expect(page.locator("#audience")).to_have_value("institution")
                    expect(page.locator("#receipt")).to_be_hidden()
                    assert all(not page.locator("#" + k).input_value() for k in ("artifact", "signature", "fingerprint"))
                    expect(page.locator("#artifact")).to_be_focused()
                assert not errors
                chrome = browser.version
            size = sum(p.stat().st_size for p in home.iterdir())
        assert not home.exists() and _review(kit, artifact) == (manifest, entry, html, terminal)
        report.update(passed=True, production_approved=False, publisher_verified=False, disposable_key_only=True,
                      manifest_sha256=sha256(manifest).hexdigest(), artifact_sha256=entry["sha256"],
                      offline=True, external_requests=0, chrome=chrome, widths=[1280, 320], reset=True,
                      cli_checks=len(cases), browser_checks=2 * len(cases), temporary_file_bytes=size,
                      rejected=["missing_signature", "fingerprint", "wrong_signature", "filename", "changed_content"])


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    for arg in ("kit", "artifact", "output"):
        parser.add_argument("--" + arg, required=True, type=_cli_path)
    args = parser.parse_args()
    if not (__debug__ and sys.flags.isolated and sys.dont_write_bytecode):
        parser.error("Run python -IB with assertions enabled")
    os.umask(0o077)
    run(args.kit, args.artifact, args.output)
