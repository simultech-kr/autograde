"""Exercise the four institutional archives sequentially. No signer or real handoff is retained."""
from argparse import ArgumentParser
from hashlib import file_digest, sha256
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from scripts import build_publication_handoff as pub
from scripts.maintenance import qa_run
from scripts import ubuntu_release
from scripts.qa_files import _cli_path, _read, _require


PIN = "835d15d6ec80a085c991b98f41b4f5393d0fe946afb2712bdaad740d81f0834f"
CATALOGS = {pub.RELEASE: PIN, ubuntu_release.COURSE: "1585ebbb75ed592bfe13a92d9f8fa5e3a79c7f2985d295a9242f75c089a695dd"}
WIDTHS = [320, 375, 768, 1024, 1280]
TABS = ["#verify", "#install", "#lesson", "#backup"]
ERROR = "기관 설치 시험과 저장된 전달 목록을 대조하세요."


def sign(root, raw):
    """Create an ephemeral QA-only signer. No private key ever enters the scratch/output tree."""
    def ssh(*command, data=b""):
        return subprocess.run(["/usr/bin/ssh-keygen", *command], input=data, capture_output=True, check=True,
                              env={"LC_ALL": "C", "HOME": str(root)}, timeout=10).stdout
    with TemporaryDirectory() as tmp:
        key = Path(tmp).resolve() / "synthetic"
        ssh("-q", "-t", "ed25519", "-C", "qa-only", "-N", "", "-f", key)
        public = key.with_suffix(".pub")
        fingerprint = ssh("-l", "-f", public).decode().split()[1]
        proof = ssh("-Y", "sign", "-n", pub.shared.signatures.EVALUATION, "-f", key, data=raw)
        args = dict(signature=root / "synthetic.sig", public_key=root / "synthetic.pub", fingerprint=fingerprint)
        args["signature"].write_bytes(proof)
        args["public_key"].write_bytes(public.read_bytes())
    return args


def confirm_cli(catalog, archive, fingerprint, success):
    check = subprocess.run(["python3.12", "-ISB", catalog / "Verify.pyz", "--audience", "institution",
                            "--signature", archive.parent / "delivery.json.sig", "--public-key",
                            archive.parent / "publisher.pub", "--fingerprint", fingerprint, "--artifact", archive],
                           timeout=30, capture_output=True)
    _require(check.returncode == (0 if success else 1) and b"Traceback" not in check.stderr, ERROR)
    if success:
        _require(archive.name.encode() in check.stdout, ERROR)


def check_screen(context, catalog, archive, fingerprint, row):
    page = context.new_page()
    page.goto((catalog / "VERIFY.html").as_uri())
    page.locator("#artifact").set_input_files(archive)
    page.locator("#signature").set_input_files(archive.parent / "delivery.json.sig")

    def check(fp, accepted):
        page.locator("#fingerprint").fill(fp)
        page.locator("#verify").click()
        state = "success" if accepted else "failure"
        page.locator(f'#result[data-state="{state}"]').wait_for(timeout=15000)
        _require(page.locator("#receipt").is_visible() == accepted, ERROR)
        if accepted:
            _require(page.locator("#hash").text_content() == row["sha256"], ERROR)

    check("SHA256:" + "A" * 43, False)
    check(fingerprint, True)
    # A same-size one-byte change at the end must invalidate the last digest too.
    with archive.open("r+b", buffering=0) as stream:
        stream.seek(-1, os.SEEK_END)
        last = stream.read(1)
        stream.seek(-1, os.SEEK_END)
        stream.write(bytes([last[0] ^ 1]))
        try:
            confirm_cli(catalog, archive, fingerprint, False)
            page.locator("#artifact").set_input_files([])
            _require(page.locator("#receipt").is_hidden(), ERROR)
            page.locator("#artifact").set_input_files(archive)
            check(fingerprint, False)
            _require(page.locator("#content").get_attribute("data-state") == "fail", ERROR)
        finally:
            stream.seek(-1, os.SEEK_END)
            stream.write(last)
    page.locator("#reset").click()
    _require(page.locator("#fingerprint").input_value() == "" and page.locator("#receipt").is_hidden(), ERROR)
    page.close()


def inspect_guide(context, archive, evidence, edition, arch):
    target = archive.parent.parent / "START.html"
    with ZipFile(archive) as package:
        names = package.namelist()
        _require(len(names) == 6 and names[0] == target.name and names[-1] == "SHA256SUMS", ERROR)
        sums = {}
        for name in names[:-1]:
            with package.open(name) as stream:
                sums[name] = file_digest(stream, "sha256").hexdigest()
        _require(package.read("SHA256SUMS") == pub.shared._sums(sums), ERROR)
        target.write_bytes(package.read("START.html"))
    page = context.new_page()
    page.goto(target.as_uri())
    for theme in ("light", "dark"):
        page.emulate_media(color_scheme=theme)
        for width in WIDTHS:
            page.set_viewport_size(dict(width=width, height=830))
            page.locator(".brand").click()
            _require(page.locator("nav a").evaluate_all("xs => xs.map(x => x.hash)") == TABS, ERROR)
            _require(page.evaluate("document.documentElement.scrollWidth <= innerWidth"), ERROR)
            if edition == "standard" and arch == "amd64" and (theme, width) in (("light", 1280), ("dark", 375)):
                page.screenshot(path=evidence / f"guide-{width}.png")
            for tab in TABS:
                page.locator(f'nav a[href="{tab}"]').click()
                _require(page.evaluate("""id => {
                    const top = document.querySelector(id).getBoundingClientRect().top;
                    return location.hash === id && top >= document.querySelector('header').getBoundingClientRect().bottom-1
                           && top < innerHeight && document.documentElement.scrollWidth <= innerWidth;
                }""", tab), ERROR)
    page.close()
    return sums[target.name]


def exercise(media, catalog, output, browser, edition, arch, row):
    with qa_run.attempt(output, media, preserve_busy=True) as (scratch, result):
        credentials = sign(scratch, _read(catalog / "delivery.json", 65536))
        folder = scratch / "internal"
        _require(pub.issue(media, catalog, folder, edition, arch, release=row["release"], **credentials) == row, ERROR)
        _require(b"qa-only" not in (folder / "publisher.pub").read_bytes(), ERROR)
        archive = folder / row["name"]
        confirm_cli(catalog, archive, credentials["fingerprint"], True)
        errors = []
        context = browser.new_context(offline=True, reduced_motion="reduce")
        context.on("request", lambda req: errors.append(req.resource_type) if not req.url.startswith("file:") else None)
        context.on("page", lambda p: p.on("pageerror", lambda exc: errors.append(type(exc).__name__)))
        try:
            check_screen(context, catalog, archive, credentials["fingerprint"], row)
            guide = inspect_guide(context, archive, output.parent, edition, arch)
        finally:
            context.close()
        _require(not errors, ERROR)
        pub.trust._check_content(archive, row)
        result.update(passed=True, production_approved=False, synthetic=True, external_requests=0,
                      release=row["release"], archive=row["name"], sha256=row["sha256"], size=row["size"],
                      terminal=True, browser=True, last_byte_change_rejected=True, wrong_fingerprint_rejected=True,
                      visitor_reset=True, widths=WIDTHS, themes=["light", "dark"], menu=TABS, start_sha256=guide)
    _require(json.loads(_read(output / "summary.json", 4096)) == dict(result, scratch_removed=True), ERROR)
    print(edition, arch, "delivery verified and staging removed", flush=True)


def main():
    cli = ArgumentParser(allow_abbrev=False)
    cli.add_argument("--release", choices=CATALOGS, default=pub.RELEASE)
    cli.add_argument("--media", required=True, type=_cli_path)
    cli.add_argument("--output", required=True, type=_cli_path)
    args = cli.parse_args()
    os.umask(0o077)
    from playwright.sync_api import sync_playwright
    output, media = args.output, args.media
    folder = media / pub.resolve(args.release).catalog
    _require(output.resolve() == output and not output.is_relative_to(media.resolve())
             and pub.catalog(media, folder, check=True, release=args.release) == CATALOGS[args.release], ERROR)
    data = json.loads(_read(folder / "delivery.json", 65536))
    table = {row["name"]: row for row in data["artifacts"]}
    _require(len(table) == 4, ERROR)
    output.mkdir(mode=0o700)
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome", chromium_sandbox=True)
        try:
            for edition in pub.EDITIONS:
                for arch in pub.ARCHES:
                    exercise(media, folder, output / f"{edition}-{arch}", browser,
                             edition, arch, table[pub.filename(edition, arch, release=args.release)])
        finally:
            browser.close()


if __name__ == "__main__":
    main()
