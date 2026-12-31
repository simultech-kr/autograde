"""Offline Chrome tests of the institution's connection-check command generator."""
from base64 import b64encode
from hashlib import sha256
import json
from pathlib import Path
import re
import sys
from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "src")]
from public_check_entry import settings

WEB = "https://portal.example.edu:20010"
API = "https://192.168.0.12:20000"
BAD = ["http://portal.example.edu", "https://a.b:0", "https://a.b:65536", "https://a.b:123456",
       "https://name@server", "https://a.b:abc", "https://a.b/app", "https://a.b/a",
       "https://a.b?x=1", "https://a.b#fragment", "https://a.b%20", "https://-host", "https://a..b",
       "https://1.2.3.256", "https://127.1", "https://012.1.1.1", "https://0x7f.0.0.1",
       "https://0.0.0.0", "https://224.0.0.1", "https://169.254.0.1", "https://a.b;whoami",
       "https://a.b && id", "https://a.b$()", "https://a.b'abc", 'https://a.b"x', "https://a.b|x",
       "https://a.b>x", "https://a.b`x", "https://a.b\\x", "https://a.b\u200b", "https://"+"a"*64+".edu"]


def run(browser, html, folder, width, theme, *, js=True):
    context = browser.new_context(color_scheme=theme, java_script_enabled=js, offline=True, locale="ko-KR",
                                  viewport=dict(width=width, height=910), service_workers="block")
    try:
        page = context.new_page()
        page.set_default_timeout(3000)
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.on("console", lambda msg: errors.append(msg.text) if msg.type == "error" else None)
        page.on("request", lambda req: errors.append("network") if req.url != html.as_uri() else None)
        # Never touch the lab computer's clipboard.
        page.add_init_script("""Object.defineProperty(navigator,'clipboard',{value:{
          writeText:async line=>{ if(window.blockCopy) throw Error('denied'); window.sent=line; }
        }});""")
        page.goto(html.as_uri())
        at = page.locator
        if not js:
            expect(at("#builder")).not_to_be_visible()
            expect(at("noscript code").first).to_be_visible()
            assert not errors
            return
        expect(at("#builder")).to_be_visible()
        expect(at("#copy")).to_be_disabled()
        at("#portal").fill(WEB)
        at("#api").fill(API)
        at("#make").click()
        expect(at("#copy")).to_be_focused()
        os = "win" if width == 1366 else "unix"
        at('fieldset label').nth(int(os == "unix")).click()
        line = at("#command").input_value()
        prefix = "py -3.12" if os == "win" else "python3.12"
        assert line == f"{prefix} -ISB Autograde-Portal-Check.pyz --portal-url {WEB} --api-url {API}"
        assert settings(line.split("Autograde-Portal-Check.pyz ")[1].split()) == dict(web_public_base_url=WEB, public_base_url=API)
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        if width in (1366, 375):
            page.screenshot(path=folder/f"{theme}-{width}.png", full_page=True)
        at("#copy").click()
        expect(at("#feedback")).to_contain_text("복사했습니다")
        assert page.evaluate("window.sent") == line
        at("#json").check()
        assert at("#command").input_value() == line + " --json"
        page.evaluate("window.blockCopy=true")
        at("#copy").click()
        expect(at("#feedback")).to_contain_text("직접 복사")
        assert at("#command").evaluate("e=>e.selectionStart===0 && e.selectionEnd===e.value.length")
        at("fieldset label").nth(int(os == "win")).click()
        assert at("#command").input_value().startswith("python3.12 " if os == "win" else "py -3.12 ")
        if width == 1366 and theme == "light":
            for key in ("portal", "api"):
                for bad in BAD:
                    at("#"+key).fill(bad)
                    expect(at("#copy")).to_be_disabled()
                    at("#make").click()
                    expect(at("#"+key)).to_have_attribute("aria-invalid", "true")
                    assert at("#command").input_value() == ""
                at("#"+key).fill("HTTPS://Campus-01.EXAMPLE.edu:00443/")
                at("#"+key).press("Enter")
                expect(at("#copy")).to_be_enabled()
                assert "https://campus-01.example.edu:443" in at("#command").input_value()
            at("#portal").evaluate("""e=>{const d=new DataTransfer();d.setData('text/plain','https://a.b\\nnext');
              e.dispatchEvent(new ClipboardEvent('paste',{clipboardData:d,cancelable:true}));}""")
            expect(at("#copy")).to_be_disabled()
            expect(at("#portal-error")).to_contain_text("한 줄")
        for item in at("summary").all():
            item.click()
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        at("#reset").click()
        for key in ("portal", "api", "command"):
            expect(at("#"+key)).to_have_value("")
        expect(at("#copy")).to_be_disabled()
        assert not context.cookies() and not context.storage_state()["origins"] and not errors, errors
    finally:
        context.close()


def check(html, folder):
    page = html.read_bytes().decode()
    for tag in ("style", "script"):
        block, = re.findall(f"<{tag}>(.*?)</{tag}>", page, re.S)
        pin = b64encode(sha256(block.encode()).digest()).decode()
        assert f"{tag}-src 'sha256-{pin}'" in page
    assert "connect-src 'none'" in page and "form-action 'none'" in page
    folder.mkdir(mode=0o700, parents=True)
    with sync_playwright() as pw, pw.chromium.launch(channel="chrome", chromium_sandbox=True) as browser:
        for theme in ("light", "dark"):
            for width in (1366, 375, 320):
                run(browser, html, folder, width, theme)
        run(browser, html, folder, 320, "light", js=False)
        result = dict(ok=True, sha256=sha256(html.read_bytes()).hexdigest(), offline=True, chrome=browser.version,
                      widths=[1366, 375, 320], themes=["light", "dark"], invalid_addresses=2*len(BAD),
                      javascript_disabled=True, external_requests=0, simulated_clipboard=["success", "denied"],
                      command_platforms=["Windows PowerShell", "Mac · Ubuntu"], command_executed=False)
        (folder/"check.json").write_text(json.dumps(result, indent=2)+"\n")
        print(json.dumps(result))


if __name__ == "__main__":
    if len(sys.argv) != 3:
        raise SystemExit("Usage: check_portal_access_start.py HTML_FILE NEW_OUTPUT_DIR")
    check(Path(sys.argv[1]).resolve(strict=True), Path(sys.argv[2]))
