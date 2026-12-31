"""Verify the four institutional ZIPs one at a time. Never start a service or use a real signing key."""
from argparse import ArgumentParser
from hashlib import file_digest, sha256
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import shlex
import shutil
import subprocess
import sys
from zipfile import ZipFile

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "tests/isolated")]
from scripts import build_ubuntu_handoff as packer
from scripts import build_ubuntu_install as launcher
from scripts.institution_receiving.receive import _write
from scripts.maintenance import qa_run, verified_builds
from scripts.qa_files import _cli_path, _read
import check_handoff_signature as signing
from check_portal_delivery_signature import _sign_for_test

WIDTHS = (320, 390, 768, 1024, 1366)
THEMES = ("light", "dark")


def _screen(browser, folder, output, edition, arch, checker, archive, *, offline=False):
    url = (folder / "START.html").as_uri()
    expected = [packer.field.PINS[arch], packer.field.app.PINS[edition]]
    if offline:
        expected.append(sha256(launcher.build()).hexdigest())
    errors, images = [], {}
    page = browser.new_page(java_script_enabled=False, offline=True, service_workers="block", locale="ko-KR")
    page.set_default_timeout(4500)
    page.on("request", lambda r: None if r.url == url else errors.append("unexpected request"))
    page.on("console", lambda msg: errors.append("console error") if msg.type == "error" else None)
    try:
        for theme in THEMES:
            for width in WIDTHS:
                page.set_viewport_size({"width": width, "height": 900})
                page.emulate_media(color_scheme=theme)
                page.goto(url)
                assert not page.evaluate("navigator.onLine")
                assert page.locator("dd.digest").all_text_contents() == expected
                assert not page.locator("script,input:checked,code[data-step=run]:visible").count()
                for link in page.locator("nav a").all():
                    target = link.get_attribute("href")
                    assert target.startswith("#") and page.locator(target).count() == 1
                first = page.locator("#reuse")
                first.focus()
                page.keyboard.press("Space")
                for name in ("reuse", "register"):
                    if name == "register":
                        page.keyboard.press("ArrowRight")
                    expect(page.locator("#" + name)).to_be_checked()
                    steps = page.locator("code[data-step=run]:visible")
                    assert steps.count() == 1 and steps.get_attribute("data-image") == name
                    assert ("--install-grader" in steps.inner_text()) == (name == "register")
                    assert page.locator("aside[data-image=register]").is_visible() == (name == "register")
                    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                    assert page.locator("code:visible").evaluate_all(
                        "nodes => nodes.every(n => n.scrollWidth <= n.clientWidth + 1)")
                if (edition, arch, width, theme) in (("standard", "amd64", 1366, "light"),
                                                    ("google", "arm64", 390, "dark")):
                    page.evaluate("scrollTo(0,0)")
                    data = page.screenshot()
                    picture = f"{edition}-{width}.png"
                    _write(output / picture, data)
                    images[picture] = sha256(data).hexdigest()
        page.emulate_media(media="print")
        assert page.locator("code[data-step=run]:visible").count() == 2
        assert not errors
        setup = [launcher.NAME, "prepare", "--archive", archive, "--checker", checker,
                 "--directory", "classroom-setup"] if offline else [archive, "--prepare", f"portal-{edition}"]
        for step, words in (
            ("verify", [checker, "--archive", archive, "--verify-only"]),
            ("prepare", setup),
        ):
            args = shlex.split(page.locator(f"code[data-step={step}]").text_content())
            assert args == ["python3.12", "-ISB", *words]
            subprocess.run([sys.executable, "-ISB", *words], cwd=folder, check=True, timeout=120,
                           stdin=subprocess.DEVNULL, capture_output=True)
        root = folder / setup[-1]
        assert (root / "Autograde-Institution-Python/START-HERE.md").is_file()
        if offline:
            profile = json.loads(_read(root / "classroom.local", 65536))
            assert profile["runner_image"] == packer.field.report.image(arch)
            assert profile["google_client_enabled"] is (edition == "google")
            for action in ("preflight", "install"):
                command = shlex.split(page.locator(f"code[data-step={action}]").text_content())
                assert command == ["python3.12", "-ISB", launcher.NAME, action, *setup[2:]]
            assert "python3.12 -ESB scripts/deploy/deploy.py init-admin" in page.locator("code[data-step=admin]").text_content()
    finally:
        page.close()
    return images


def _test_issue(args, work, edition, arch):
    """Never publish an identity or detached proof made during the rehearsal."""
    with TemporaryDirectory(dir=work) as tmp:
        home = Path(tmp)
        pin = _sign_for_test(home, _read(args.kit / "delivery.json", 1 << 20))
        dst = home / "evaluation"
        for key in ("practice", "other", "evaluation"):
            command = [sys.executable, "-ISB", ROOT / "scripts/build_ubuntu_handoff.py", "issue",
                       "--media", args.media, "--catalog", args.kit, "--directory", dst, "--edition", edition,
                       "--arch", arch, "--signature", home / f"{key}.sig", "--public-key", home / "key.pub",
                       "--fingerprint", pin]
            if args.offline_install:
                command.append("--offline-install")
            result = subprocess.run(command, capture_output=True, stdin=subprocess.DEVNULL, timeout=120)
            if key != "evaluation":
                assert result.returncode != 0 and not os.path.lexists(dst)
            else:
                assert result.returncode == 0, result.stderr.decode()[-240:]
        name = packer.filename(edition, arch, offline=args.offline_install)
        assert {f.name for f in dst.iterdir()} == {name, "publisher.pub", "delivery.json.sig"}
        assert len((dst / "publisher.pub").read_bytes().split()) == 2
        row = packer.trust.verify(_read(args.kit / "delivery.json", 1 << 20), dst / "delivery.json.sig",
                                  dst / "publisher.pub", pin, dst / name, "institution")
        (dst / name).rename(work / name)
    assert not home.exists()
    return row


def _case(args, edition, arch):
    prefix = f"{edition}-{arch}"
    report = args.output / prefix
    with qa_run.attempt(report, args.media, preserve_busy=sys.platform == "darwin") as (work, log):
        signed = edition == "standard" and arch == "amd64"
        row = (_test_issue(args, work, edition, arch) if signed
               else packer.pack(args.media, args.kit, work, edition, arch, offline=args.offline_install))
        artifact = work / row["name"]
        assert packer.pack(args.media, args.kit, work, edition, arch, check=True, offline=args.offline_install) == row
        if signed:
            signing.run(args.kit, artifact, args.output / "signature")
        checker = f"Autograde-Check-ubuntu-{arch}.pyz"
        archive = f"Autograde-Portal-{edition}.zip"
        folder = work / "확인 폴더"
        folder.mkdir()
        with ZipFile(artifact) as stream:
            expected = ["START.html", archive, checker]
            if args.offline_install:
                expected.append(launcher.NAME)
                assert stream.read(launcher.NAME) == launcher.build()
            assert stream.namelist() == [*expected, "SHA256SUMS"]
            for key in stream.namelist():
                with stream.open(key) as source, (folder / key).open("xb") as dest:
                    shutil.copyfileobj(source, dest)
        for pin, name in (line.split("  ") for line in (folder / "SHA256SUMS").read_text().splitlines()):
            with (folder / name).open("rb") as raw:
                assert file_digest(raw, "sha256").hexdigest() == pin
        with sync_playwright() as pw, pw.chromium.launch(channel="chrome", headless=True, chromium_sandbox=True,
                args=["--host-resolver-rules=MAP * ~NOTFOUND"]) as browser:
            images = _screen(browser, folder, args.output, edition, arch, checker, archive, offline=args.offline_install)
            chrome = browser.version
        packer.verify(artifact, row)
        if sys.platform == "darwin":
            try:
                verified_builds.wait_idle(work)
            except verified_builds.StillOpen:
                # qa_run rechecks after saving the proof and records busy_scratch
                # if Spotlight or a browser helper still holds the verified ZIP.
                pass
        log.update(passed=True, production_approved=False, edition=edition, arch=arch, test_issue=signed,
                   publisher_verified=False, unapproved_proofs_rejected=2 if signed else 0,
                   zip_sha256=row["sha256"], bytes=row["size"], javascript=False, offline=True, chrome=chrome,
                   external_requests=0, images=images, widths=WIDTHS, themes=THEMES, keyboard=True, printing=True,
                   install_inputs_prepared=True, service_started=False, checker_verified=True,
                   temporary_file_bytes=sum(f.stat().st_size for f in work.rglob("*") if f.is_file()))
    saved = json.loads(_read(report / "summary.json", 16384))
    if saved.get("busy_scratch"):
        raise RuntimeError(f"{prefix} 검사 통과 · 사용 중인 임시 파일 보존. 다음 설치판 시험을 중지합니다.")
    assert saved == dict(json.loads(_read(report / "verified.json", 16384)), scratch_removed=True)
    print(prefix, "OK", flush=True)
    return saved


def main():
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--offline-install", action="store_true")
    for key in ("media", "kit", "output"):
        parser.add_argument("--" + key, type=_cli_path, required=True)
    args = parser.parse_args()
    if not (__debug__ and sys.flags.isolated and sys.dont_write_bytecode and sys.version_info[:2] == (3, 12)):
        parser.error("Run with python3.12 -IB")
    if (args.output.parent.resolve(strict=True) != args.output.parent
            or any(p.samefile(source) for source in (args.media, args.kit) for p in args.output.parents)):
        parser.error("Use a new, physical path outside the installation media and verification kit")
    os.umask(0o077)
    pin = packer.catalog(args.media, args.kit, check=True, offline=args.offline_install)
    args.output.mkdir(mode=0o700)
    rows = [_case(args, ed, cpu) for ed in packer.EDITIONS for cpu in packer.ARCHES]
    assert packer.catalog(args.media, args.kit, check=True, offline=args.offline_install) == pin
    summary = dict(manifest_sha256=pin, passed=True, production_approved=False, profiles=rows)
    if args.offline_install:
        summary.update(installer_sha256=sha256(launcher.build()).hexdigest(), offline_install=True)
    _write(args.output / "summary.json", (json.dumps(summary, sort_keys=True, indent=2) + "\n").encode())


if __name__ == "__main__":
    main()
