"""Rehearse the .62 receipt verifier offline. Never export the synthetic signatures or keys."""
from argparse import ArgumentParser
from base64 import b64encode
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from urllib.parse import unquote

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts import build_admin_verifier
from scripts.institution_receiving import receive
from scripts.qa_files import _cli_path, _read, _require
from scripts.receipt_source import recipient

WIDTHS = (320, 375, 768, 1024, 1366)
THEMES = ("light", "dark")
UNSIGNED, SIGNED = "파일 일치 · 서명 미확인", "파일·서명 일치"


def inputs(folder, tool):
    html = _read(tool / "VERIFY.html", 256 << 10)
    raw = _read(tool / "delivery.json", 64 << 10)
    _require(html == build_admin_verifier.browser(raw), "Different verifier or manifest")
    rows = recipient.catalog(raw)
    stamp = receive._directory(folder, {row["name"] for row in rows})
    recipient.inspect(rows, folder)
    return stamp, html, raw


def disposable(raw):
    # Generate outside the handout and tool trees. No agent, keychain or persistent signature files.
    with TemporaryDirectory(prefix="ag-synthetic-") as work:
        def ssh(*args, payload=b""):
            return subprocess.run(["/usr/bin/ssh-keygen", "-q", *args], cwd=work, input=payload,
                                  env={"HOME": work, "PATH": "/usr/bin:/bin", "LC_ALL": "C",
                                       "SSH_ASKPASS_REQUIRE": "never"},
                                  capture_output=True, timeout=15, check=True).stdout

        def sign(namespace=receive.NAMESPACE, data=raw):
            return ssh("-Y", "sign", "-f", "synthetic", "-O", "hashalg=sha512", "-n", namespace, payload=data)

        ssh("-t", "ed25519", "-C", "temporary-ui-test", "-N", "", "-f", "synthetic")
        fingerprint = ssh("-lf", "synthetic.pub", "-E", "sha256").decode().split()[1]
        signatures = dict(correct=sign(), another_namespace=sign("autograde-practice-v1@simultech-kr"),
                          another_manifest=sign(data=raw + b"\n"))
    _require(not os.path.lexists(work) and all(signatures.values()), "Synthetic key cleanup failed")
    return fingerprint, signatures


def state(page, expected):
    expect(page.locator("#result")).to_have_attribute("data-state", expected)
    label = page.locator("#status").inner_text().strip()
    if expected in ("unsigned", "signed"):
        _require(label == (SIGNED if expected == "signed" else UNSIGNED), "Ambiguous verification status")
        expect(page.locator('#rows > li[data-state="match"]')).to_have_count(6)
    else:
        _require(label not in (UNSIGNED, SIGNED), "Stale verification status")


def select(page, paths):
    page.locator("#files").set_input_files(paths)
    state(page, "ready")
    expect(page.locator('#rows > li[data-state="match"]')).to_have_count(0)


def reset(page):
    page.locator("#reset").click()
    state(page, "idle")
    _require(page.evaluate("""() => ['files','signature','fingerprint'].every(
        id => !document.getElementById(id).value)"""), "Reset retained an input")


def layout(page, width):
    _require(page.evaluate("""w => !navigator.onLine && innerWidth === w &&
        [document.documentElement,document.body,...document.querySelectorAll('nav,section,li,button')]
        .every(e => e.scrollWidth <= e.clientWidth+1)""", width), f"Overflow or connection at {width}")


def keyboard(page):
    order = []
    for _ in range(9):
        page.keyboard.press("Tab")
        key, visible = page.evaluate("""() => {
            const e = document.activeElement, l = document.querySelector('label[for="'+e.id+'"]');
            const visible = [e,l].filter(Boolean).some(x => {
                const r = x.getBoundingClientRect(), s = getComputedStyle(x);
                return r.width > 2 && r.height > 2 && r.bottom > 0 && r.top < innerHeight
                    && parseFloat(s.outlineWidth) >= 2 && s.outlineStyle !== 'none';
            });
            return [e.getAttribute('href') || e.id,visible];
        }""")
        _require(visible, f"Missing keyboard indicator: {key}")
        order.append(key)
    _require(order[:4] == ["#main", "#select", "#sign", "#result"] and
             set(order[4:]) == {"files", "signature", "fingerprint", "verify", "reset"}, "Keyboard order")
    for fragment in order[:4]:
        page.locator(f'a[href="{fragment}"]').focus()
        page.keyboard.press("Enter")
        expect(page.locator(fragment)).to_be_focused()
        expect(page.locator(fragment)).to_be_in_viewport()


def interrupt_check(page):
    # Change the selection in the same event turn, before the initial file read can finish.
    _require(page.evaluate("""async () => {
        const el = id => document.getElementById(id), picked = el('files');
        const first = [...picked.files].find(f => f.name === 'START.html');
        const selected = new DataTransfer();
        selected.items.add(first);
        el('verify').click();
        if (el('result').dataset.state !== 'checking' || !el('verify').disabled) return false;
        picked.files = selected.files;
        picked.dispatchEvent(new Event('change', {bubbles:true}));
        await first.arrayBuffer();
        await new Promise(requestAnimationFrame);
        return el('result').dataset.state === 'ready' && !el('verify').disabled;
    }"""), "Old result survived a mid-check selection change")
    expect(page.locator('#rows > li[data-state="pending"]')).to_have_count(6)
    page.locator("#verify").click()
    state(page, "failed")
    expect(page.locator('#rows > li[data-state="missing"]')).to_have_count(5)


def file_failures(page, paths, work):
    interrupt_check(page)
    source = next(p for p in paths if p.name == "UPDATE.md")
    others = [p for p in paths if p != source]
    text = _read(source, 64 << 10)
    changed, extra = work / source.name, work / "extra.txt"
    renamed, short = work / "update-copy.md", work / "short"
    short.mkdir(mode=0o700)
    receive._write(short / source.name, text[:-1])
    receive._write(changed, bytes([text[0] ^ 1]) + text[1:])
    receive._write(renamed, text)
    receive._write(extra, b"synthetic")
    cases = dict(missing=(others, "missing"), changed_same_size=([*others, changed], "mismatch"),
                 truncated=([*others, short / source.name], "size"), renamed=([*others, renamed], "missing"),
                 extra=([*paths, extra], None), duplicate=([*paths, changed], "duplicate"))
    for selected, issue in cases.values():
        select(page, selected)
        page.locator("#verify").click()
        state(page, "failed")
        expect(page.locator("#status")).to_have_text("파일 확인 실패")
        if issue:
            expect(page.locator(f'#rows > li[data-state="{issue}"]')).to_have_count(1)
        layout(page, 375)
    select(page, list(reversed(paths)))
    page.locator("#verify").click()
    state(page, "unsigned")
    return ["reselection_during_check", *cases]


def signed_trials(page, paths, raw):
    fingerprint, proofs = disposable(raw)
    other = "SHA256:" + b64encode(sha256(b"other temporary identity").digest()).decode().rstrip("=")
    pin = page.locator("#fingerprint")
    proof = page.locator("#signature")
    run = page.locator("#verify")

    def sign(which):
        proof.set_input_files(dict(name="delivery.json.sig", mimeType="application/octet-stream", buffer=proofs[which]))
        state(page, "ready")

    def reject():
        run.click()
        state(page, "failed")
        expect(page.locator("#status")).to_have_text("서명 확인 실패")
        expect(page.locator('#rows > li[data-state="match"]')).to_have_count(6)

    try:
        sign("correct")
        reject()
        pin.fill(fingerprint)
        run.click()
        state(page, "signed")
        pin.fill(other)
        state(page, "ready")
        reject()
        pin.fill(fingerprint)
        for case in ("another_namespace", "another_manifest"):
            sign(case)
            reject()
        proof.set_input_files([])
        reject()
        pin.fill("")
        reject()
        reset(page)
        select(page, paths)
        sign("correct")
        pin.fill(fingerprint)
        run.click()
        state(page, "signed")
        select(page, paths[:-1])
        run.click()
        state(page, "failed")
        reset(page)
        return ["signature_only", "wrong_fingerprint", "another_namespace", "another_manifest",
                "fingerprint_only", "downgrade_without_reset", "reselection_after_success"]
    finally:
        proofs.clear()
        page.close()


def browser(folder, tool, raw, work):
    paths = [folder / row["name"] for row in recipient.catalog(raw)]
    url = (tool / "VERIFY.html").as_uri()
    # A valid but non-canonical JSON representation must not enable even unsigned checks.
    altered = work / "changed-manifest.html"
    receive._write(altered, build_admin_verifier.browser(raw).replace(b64encode(raw), b64encode(raw + b"\n")))
    allowed = {unquote(url), unquote(altered.as_uri())}
    images, errors, colors, rejected = {}, [], {}, []
    with sync_playwright() as playwright, playwright.chromium.launch(channel="chrome", chromium_sandbox=True) as chrome:
        for theme in THEMES:
            for width in WIDTHS:
                with chrome.new_context(offline=True, service_workers="block", accept_downloads=False, locale="ko-KR",
                                        color_scheme=theme, is_mobile=width <= 375, has_touch=width <= 375,
                                        viewport=dict(width=width, height=850)) as ctx:
                    ctx.set_default_timeout(5000)
                    ctx.on("request", lambda req: errors.append("request") if unquote(req.url) not in allowed else None)
                    page = ctx.new_page()
                    page.on("pageerror", lambda _: errors.append("script"))
                    page.on("download", lambda _: errors.append("download"))
                    if (width, theme) == (320, "light"):
                        page.goto(altered.as_uri())
                        state(page, "unavailable")
                        expect(page.locator("#verify")).to_be_disabled()
                        rejected.append("changed_embedded_manifest")
                    page.goto(url)
                    expect(page.locator("#verify")).to_be_enabled()
                    state(page, "idle")
                    layout(page, width)
                    keyboard(page)
                    select(page, paths)
                    page.locator("#verify").press("Enter")
                    state(page, "unsigned")
                    layout(page, width)
                    colors[theme] = page.evaluate("getComputedStyle(document.body).backgroundColor")
                    if (width, theme) in ((1366, "light"), (375, "dark")):
                        page.evaluate("scrollTo(0,0)")
                        images[f"unsigned-{width}-{theme}.png"] = page.screenshot(full_page=True, animations="disabled")
                    if (width, theme) == (375, "dark"):
                        rejected.extend(file_failures(page, paths, work))
                    if (width, theme) == (1366, "dark"):
                        rejected.extend(signed_trials(page, paths, raw))
                    else:
                        reset(page)
                    _require(len(ctx.pages) <= 1 and not errors, "Unexpected request, download, window or script error")
        _require(colors["light"] != colors["dark"], "Missing theme")
        return dict(chrome=chrome.version, widths=WIDTHS, themes=THEMES, views=len(WIDTHS) * len(THEMES),
                    unsigned_match=True, synthetic_signature_verified=True, rejected=rejected, keyboard=True,
                    offline=True, external_requests=0, page_errors=0, synthetic_key_removed=True), images


def main():
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    for arg in ("--folder", "--tool", "--output"):
        cli.add_argument(arg, type=_cli_path, required=True)
    args = cli.parse_args()
    _require(sys.flags.isolated and sys.dont_write_bytecode and os.getuid() == os.geteuid() != 0,
             "Run with python3.12 -IB as a regular user")
    _require(not args.output.is_relative_to(args.tool) and not args.output.is_relative_to(args.folder)
             and args.output.parent.resolve(strict=True) == args.output.parent
             and not os.path.lexists(args.output), "New output outside the source and tool required")
    original = inputs(args.folder, args.tool)
    _, html, raw = original
    with TemporaryDirectory(prefix="ag-synthetic-files-") as work:
        report, images = browser(args.folder, args.tool, raw, Path(work).resolve(strict=True))
    _require(not os.path.lexists(work) and inputs(args.folder, args.tool) == original, "Changed inputs or cleanup error")
    report.update(release=recipient.VERSION, passed=True, production_approved=False, signed_delivery_issued=False,
                  html_sha256=sha256(html).hexdigest(), manifest_sha256=sha256(raw).hexdigest(),
                  images={name: sha256(data).hexdigest() for name, data in images.items()})
    with receive.destination(args.output, args.folder) as output:
        for name, data in images.items():
            receive._write(output / name, data)
        receive._write(output / "summary.json", (json.dumps(report, indent=2, sort_keys=True) + "\n").encode())
    print(args.output / "summary.json")


if __name__ == "__main__":
    os.umask(0o077)
    main()
