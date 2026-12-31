"""Exercise the standalone installer selector against one real, closed ZIP. No issuer key needed."""
from argparse import ArgumentParser
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import sys

from playwright.sync_api import expect, sync_playwright

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[1])]
from check_classroom55_receipt_cli import sign
from scripts import build_classroom62 as kit
from scripts.institution_receiving import receive
from scripts.maintenance.qa_run import attempt
from scripts.qa_files import _cli_path, _read, _require

TARGET = "ubuntu-amd64"
WIDTHS = (320, 375, 768, 1024, 1366)


def exercise(page, source, archive, altered, pin, work, captures):
    page.goto(source.as_uri())
    state = page.locator("#result")
    def expect_state(name):
        expect(state).to_have_attribute("data-state", name, timeout=20000)
        assert page.locator("#next").is_visible() == (name in ("unsigned","signed"))

    def choose():
        page.select_option("#target", TARGET)
        page.select_option("#edition", "standard")
        page.set_input_files("#zip", archive)

    def check(name):
        page.click("#verify")
        expect_state(name)

    def proof(name):
        page.set_input_files("#signature", dict(name="delivery.json.sig", mimeType="text/plain",
                                               buffer=_read(work / name, 4096)))

    expect_state("idle")
    assert page.locator("#verify").is_disabled() and page.evaluate("!navigator.onLine")
    page.keyboard.press("Tab")
    assert page.locator(".skip").evaluate("el=>el===document.activeElement")
    for edition in kit.EDITIONS:
        for target in kit.TARGETS:
            page.select_option("#target",target)
            page.select_option("#edition",edition)
            expect(page.locator("#name")).to_have_text(kit.filename(target,edition))
            row = kit.base.delivery._select(_read(kit.DELIVERY,16384),kit.filename(target,edition),"institution")
            assert page.locator("#pin").text_content() == row["sha256"] and page.locator("#verify").is_disabled()
    choose()
    check("unsigned")
    for w in WIDTHS:
        page.set_viewport_size(dict(width=w,height=910))
        for theme in ("light","dark"):
            page.emulate_media(color_scheme=theme)
            assert page.evaluate("""() => document.documentElement.scrollWidth <= innerWidth &&
              [...document.querySelectorAll("nav a,select,.picker label,button")].filter(x=>x.offsetHeight)
              .every(x=>x.offsetHeight>=44 && x.scrollWidth<=x.clientWidth+1)"""), (w, theme)
            if (w,theme) in ((1366,"light"),(375,"dark")):
                page.evaluate("scrollTo(0,0)")
                page.set_viewport_size(dict(width=w,height=page.evaluate("document.documentElement.scrollHeight")))
                page.evaluate("() => new Promise(done => requestAnimationFrame(()=>requestAnimationFrame(()=>done())))")
                captures[f"select-{w}.png"] = page.screenshot(animations="disabled")
    page.select_option("#edition", "google")
    expect_state("ready")
    assert page.locator("#zip").input_value() == ""
    page.set_input_files("#zip",archive)
    check("failed")
    choose()
    page.set_input_files("#zip", dict(name=archive.name, mimeType="application/zip",buffer=b"short"))
    check("failed")
    page.set_input_files("#zip",altered)
    check("failed")
    assert page.locator("#progress").evaluate("p=>p.value===p.max-1")
    choose()
    proof("valid.sig")
    check("failed")
    page.fill("#fingerprint",pin)
    check("signed")
    page.fill("#fingerprint",pin[:10]+("a" if pin[10]!="a" else "b")+pin[11:])
    check("failed")
    page.fill("#fingerprint",pin)
    proof("other.sig")
    check("failed")
    page.set_input_files("#signature",[])
    page.fill("#fingerprint","")
    check("failed")
    page.click("#reset")
    expect_state("idle")
    choose()
    # Switch editions after a real read has started. No stale success may appear.
    page.evaluate("""() => {
        const read=Blob.prototype.arrayBuffer, digest=crypto.subtle.digest.bind(crypto.subtle);
        let signal;
        window.readDone=new Promise(resolve=>signal=resolve);
        crypto.subtle.digest=async (...args)=>{
          const hash=await digest(...args);
          setTimeout(signal,0);
          return hash;
        };
        let resume;
        const gate=new Promise(done=>resume=done);
        window.resumeCheck = resume;
        Blob.prototype.arrayBuffer=async function() {
          document.body.dataset.entered="yes";
          await gate;
          const data = await read.call(this);
          return data;
        };
    }""")
    page.click("#verify")
    expect(page.locator("body")).to_have_attribute("data-entered","yes")
    page.select_option("#target","macos-arm64")
    page.evaluate("() => {window.resumeCheck(); return window.readDone;}")
    expect(page.locator("#progress")).to_have_js_property("value",0)
    expect_state("ready")
    page.reload()
    expect_state("idle")


def main():
    cli = ArgumentParser(allow_abbrev=False)
    for name in ("media", "folder", "screen", "output"):
        cli.add_argument("--"+name, type=_cli_path, required=True)
    args = cli.parse_args()
    _require(__debug__ and os.getuid() == os.geteuid() != 0 and sys.flags.isolated and sys.dont_write_bytecode,
             "Use an unprivileged account and python3.12 -IB.")
    _require(not args.output.is_relative_to(args.folder), "Choose an output outside the source package")
    def identity():
        return (kit.build(args.media,args.folder,TARGET,"standard",check=True),
                kit.screen(args.screen,check=True))
    before = identity()
    archive = args.folder / before[0]["archive"]
    errors, captures = [], {}
    with attempt(args.output,args.media) as (work,record):
        raw = _read(kit.DELIVERY,16 << 10)
        pin,_ = sign(work,{"valid":raw, "other":raw+b"\n"})
        altered = work / archive.name
        shutil.copyfile(archive,altered)
        with altered.open("r+b") as stream:
            stream.seek(-1,os.SEEK_END)
            change = stream.read(1)[0] ^ 1
            stream.seek(-1,os.SEEK_END)
            stream.write(bytes([change]))
        with sync_playwright() as engine:
            browser = engine.chromium.launch(channel="chrome")
            context = browser.new_context(offline=True,locale="ko-KR")
            context.on("request", lambda req: errors.append("network") if req.url.startswith(("http:", "https:")) else None)
            context.on("weberror",lambda err: errors.append("page"))
            page = context.new_page()
            exercise(page,args.screen,archive,altered,pin,work,captures)
            context.close()
            browser.close()
        assert not errors and len(captures)==2 and before==identity()
        for name,blob in captures.items():
            receive._write(args.output/name,blob)
            assert _read(args.output/name,2<<20)==blob
        record.update(passed=True,production_approved=False,release=kit.VERSION, archive_sha256=before[0]["sha256"],
                      screen_sha256=before[1]["sha256"],manifest_sha256=kit.DELIVERY_PIN, selections=6,
                      views=len(WIDTHS)*2,chrome=browser.version,offline=True,external_requests=0,errors=0,
                      unsigned_checked=True,temporary_signature_verified=True,publisher_verified=False,
                      rejected=["edition","length","last_byte","missing_pin","wrong_pin","other_list",
                                "implicit_downgrade","old_selection"],reload_clears=True,
                      images={name:sha256(blob).hexdigest() for name,blob in captures.items()},
                      temporary_file_bytes=sum(p.stat().st_size for p in work.iterdir()))


if __name__ == "__main__":
    os.umask(0o077)
    main()
