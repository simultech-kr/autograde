"""Check the six kit start pages in offline Chrome, without running commands or opening child pages."""

import json
import os
import sys
from argparse import ArgumentParser
from hashlib import sha256
from itertools import product
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZIP_STORED, ZipFile

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.check_portal_classroom import image_for
from scripts.classroom55.guide import render
from scripts.delivery_signature.verify import _regular, _require

EDITION = ("standard", "google")
TARGET = ("macos-arm64", "ubuntu-arm64", "ubuntu-amd64")
WIDTHS = (320, 374, 375, 390, 620, 621, 680, 768, 880, 881, 1080, 1081, 1100, 1366)
THEMES = ("light", "dark")
STEPS = ("prepare", "install", "classroom", "operate")
COMMANDS = {
    "verify": "python3.12 -ISB check.py --verify-only",
    "check": "python3.12 -ISB check.py --check",
    "grader": "python3.12 -ISB check.py --install-grader",
    "directory": "cd server",
    "preflight": "python3.12 -ISB Autograde-Setup.pyz check",
    "setup": "python3.12 -ISB Autograde-Setup.pyz install",
    "inspect": "python3.12 -ISB Autograde-Setup.pyz inspect",
}
MOCK = """
Object.defineProperty(navigator,'clipboard',{value:{writeText:async text=>{
 if(window.deny)throw new Error('mock permission');
 window.copied=text;
}}});
document.addEventListener('copy',e=>e.preventDefault(),true);
"""
MEASURE = """
step=>{
 const node=id=>document.getElementById(id),shown=el=>el.getClientRects().length>0;
 const rect=el=>{const r=el.getBoundingClientRect();return [r.x,r.y,r.width,r.height]};
 const errors=[],states=[];
 const toggle=(id,value)=>{
  const control=node(id);
  control.checked=value;
  control.dispatchEvent(new Event('change'));
 };
 if(!shown(node(step))||document.querySelectorAll('#action>section:not([hidden])').length!==1)
  errors.push('stage');
 const variants=['prepare','install'].includes(step)?['locked','normal','option']:['normal'];
 for(const mode of variants){
  toggle('confirmed',mode!=='locked');
  toggle('proxy',step==='install'&&mode==='option');
  if(step==='prepare'&&mode==='option')toggle('missing',true);
  for(const details of document.querySelectorAll('details'))details.open=mode==='option';
  window.scrollTo(0,0);
  if(document.documentElement.scrollWidth>innerWidth)errors.push('page');
  for(const el of document.querySelectorAll('header,nav,nav a,h1,h2,h3,section,aside,.toolbar,p,button,pre,label,summary,li,dd,dt,#image,.resource,.primary,.next,footer')){
   if(!shown(el))continue;
   const [x,y,w,h]=rect(el);
   if(x<-.5||x+w>innerWidth+.5||el.scrollWidth>el.clientWidth+1)errors.push(el.id||el.tagName);
   if(el.matches('nav a,button,summary,label,.resource,.primary,.next')&&(h<44||w<44))
    errors.push('target '+(el.id||el.tagName));
  }
  for(const bar of document.querySelectorAll('.toolbar')){
   if(!shown(bar))continue;
   const [x,y,w,h]=rect(bar),[bx,by,bw,bh]=rect(bar.querySelector('button'));
   if(Math.abs(x+w-bx-bw)>1||Math.abs(y+h/2-by-bh/2)>1)errors.push('copy alignment');
  }
  if(innerWidth>880&&Math.abs(rect(node('action'))[1]-rect(document.querySelector('aside'))[1])>1)
   errors.push('heading alignment');
  if(mode==='locked'&&[...document.querySelectorAll('[data-copy]')].some(b=>!b.disabled))
   errors.push('copy before digest confirmation');
  if(shown(node('grader'))!==(mode==='option'&&step==='prepare'))errors.push('grader scope');
  for(const id of ['preflight','setup','inspect']){
   if(node(id).textContent.includes('--existing-proxy')!==(mode==='option'&&step==='install'&&id!=='inspect'))
    errors.push('proxy scope');
  }
  states.push({mode,menu:[...document.querySelectorAll('nav a')].map(rect)});
 }
 return {states,errors};
}
"""


def trusted_pages(kits, number=55):
    pages = {}
    for edition, target in product(EDITION, TARGET):
        name = f"Autograde-Classroom-R10.49.{number}-{edition}-{target}.zip"
        expected = render(target, edition, image_for(target.split("-")[1]), number=number)
        with _regular(kits / name) as (stream, size):
            _require(0 < size < 210 << 20, "Kit size")
            with ZipFile(stream) as archive:
                matches = [
                    item for item in archive.infolist() if item.filename == "START.html"
                ]
                _require(len(matches) == 1, "Missing or ambiguous start page")
                item = matches[0]
                _require(
                    item.orig_filename == "START.html"
                    and item.compress_type == ZIP_STORED
                    and item.external_attr >> 16 == 0o100600
                    and item.compress_size == item.file_size == len(expected) < 65536,
                    "Unexpected guide entry",
                )
                payload = archive.read(item)
                _require(
                    payload == expected,
                    "Start page differs from the trusted release renderer",
                )
        pages[edition, target] = payload
    return pages


def activate(page, step, keyboard=False):
    link = page.locator(f'nav a[href="#{step}"]')
    if keyboard:
        link.focus()
        page.keyboard.press("Enter")
    else:
        link.click()
    expect(page.locator('nav a[aria-current="page"]')).to_have_attribute(
        "href", "#" + step
    )
    expect(page.locator("#" + step)).to_be_visible()


def geometry(page, edition, target):
    assert page.locator("nav a").evaluate_all(
        "links=>links.map(a=>a.hash.slice(1))"
    ) == list(STEPS)
    assert (
        page.get_attribute("body", "data-target") == target
        and page.get_attribute("body", "data-edition") == edition
    )
    assert page.text_content("#image") == image_for(target.split("-")[1])
    count = 0
    for width, theme in product(WIDTHS, THEMES):
        page.set_viewport_size({"width": width, "height": 840})
        page.emulate_media(color_scheme=theme)
        assert (
            page.evaluate("getComputedStyle(document.documentElement).colorScheme")
            == theme
        )
        baseline = None
        for step in STEPS:
            page.locator(f'nav a[href="#{step}"]').evaluate("link=>link.click()")
            page.wait_for_function(
                "id=>document.querySelector('nav a[aria-current]').hash==='#'+id",
                arg=step,
                polling=5,
            )
            data = page.evaluate(MEASURE, step)
            assert not data["errors"], (
                edition,
                target,
                width,
                theme,
                step,
                data["errors"][:5],
            )
            for state in data["states"]:
                baseline = baseline or state["menu"]
                assert baseline == state["menu"], (
                    edition,
                    target,
                    width,
                    theme,
                    step,
                    state["mode"],
                    "menu moved",
                )
                count += 1
    return count


def copy(page, key, proxy=False):
    expected = COMMANDS[key]
    if proxy and key in ("preflight", "setup"):
        expected += " --existing-proxy"
    button = page.locator(f'button[data-copy="{key}"]')
    page.evaluate("window.deny=false;window.copied=null")
    button.focus()
    page.keyboard.press("Enter")
    expect(page.locator("#status")).to_contain_text("복사했습니다")
    assert page.evaluate("window.copied") == page.text_content("#" + key) == expected
    page.evaluate("window.deny=true;window.copied=null")
    button.click()
    expect(page.locator("#status")).to_contain_text("선택했습니다")
    assert (
        page.evaluate("window.copied") is None
        and page.evaluate("String(getSelection())") == expected
    )


def snapshot(page, captures, name):
    page.mouse.move(0, 0)
    page.evaluate("document.activeElement.blur();window.scrollTo(0,0)")
    captures[name + ".png"] = page.screenshot(full_page=True, animations="disabled")


def interaction(page, edition, target, captures):
    compact = edition == "google"
    page.emulate_media(color_scheme="dark" if compact else "light")
    page.set_viewport_size({"width": 390 if compact else 1100, "height": 840})
    activate(page, "prepare", keyboard=True)
    page.reload()
    expect(page.locator("#confirmed")).not_to_be_checked()
    expect(page.locator("#missing")).to_be_disabled()
    assert page.locator("button[data-copy]:enabled").count() == 0
    assert page.locator("pre:visible").count() == 0
    page.locator("aside summary").focus()
    page.keyboard.press("Space")
    expect(page.locator("#image")).to_be_visible()
    page.keyboard.press("Space")
    expect(page.locator("#image")).not_to_be_visible()
    page.focus("#confirmed")
    page.keyboard.press("Space")
    expect(page.locator("#confirmed")).to_be_checked()
    expect(page.locator("#grader-step")).not_to_be_visible()
    if target == "ubuntu-amd64" and not compact:
        snapshot(page, captures, "prepare-1100")
    copy(page, "verify")
    copy(page, "check")
    page.focus("#missing")
    page.keyboard.press("Space")
    expect(page.locator("#grader")).to_be_visible()
    copy(page, "grader")
    page.uncheck("#confirmed")
    assert page.evaluate("String(getSelection())") == ""
    expect(page.locator("#missing")).not_to_be_checked()
    expect(page.locator("#missing")).to_be_disabled()
    page.check("#confirmed")
    page.check("#missing")
    activate(page, "install", keyboard=True)
    expect(page.locator("#missing")).not_to_be_checked()
    for key in ("directory", "preflight", "setup", "inspect"):
        copy(page, key)
    page.check("#proxy")
    assert page.evaluate("String(getSelection())") == ""
    if target == "macos-arm64" and compact:
        snapshot(page, captures, "install-390")
    for key in ("preflight", "setup", "inspect"):
        copy(page, key, proxy=True)
    page.go_back()
    expect(page.locator("#prepare")).to_be_visible()
    expect(page.locator("#grader-step")).not_to_be_visible()
    page.go_forward()
    expect(page.locator("#install")).to_be_visible()
    expect(page.locator("#proxy")).to_be_checked()
    page.uncheck("#proxy")
    assert page.evaluate("String(getSelection())") == ""
    assert page.text_content("#setup") == COMMANDS["setup"]
    activate(page, "classroom")
    if target == "ubuntu-arm64" and compact:
        snapshot(page, captures, "classroom-390")
    activate(page, "operate")
    if target == "macos-arm64" and not compact:
        snapshot(page, captures, "operate-1100")
    activate(page, "install")
    page.check("#proxy")
    page.reload()
    expect(page.locator("#proxy")).not_to_be_checked()
    expect(page.locator("#confirmed")).not_to_be_checked()
    assert not page.locator("button[data-copy]:enabled").count()
    assert not page.evaluate("localStorage.length||sessionStorage.length")


def inspect(kits, output, number=55):
    if output.exists() or output.is_symlink():
        raise ValueError("Use a new output directory.")
    pages = trusted_pages(kits, number)
    issues, captures, pins = [], {}, {}
    count = 0
    with (
        TemporaryDirectory(prefix="autograde-classroom-ui-") as tmp,
        sync_playwright() as engine,
    ):
        browser = engine.chromium.launch(channel="chrome", chromium_sandbox=True)
        for (edition, target), raw in pages.items():
            # The path is built from fixed constants only. Never extract arbitrary ZIP members.
            filename = f"{edition}-{target}"
            folder = Path(tmp) / filename
            folder.mkdir(mode=0o700)
            path = folder / "START.html"
            with path.open("xb") as stream:
                stream.write(raw)
            pins[filename] = sha256(raw).hexdigest()
            url = path.resolve(strict=True).as_uri()
            context = browser.new_context(
                locale="ko-KR",
                offline=True,
                reduced_motion="reduce",
                service_workers="block",
            )
            context.set_default_timeout(5000)
            context.add_init_script(MOCK)
            context.on(
                "request",
                lambda req, allowed=url: (
                    issues.append("external")
                    if req.url.split("#")[0] != allowed
                    else None
                ),
            )
            page = context.new_page()
            page.on("pageerror", lambda _: issues.append("page error"))
            page.on(
                "console",
                lambda m: issues.append("console") if m.type == "error" else None,
            )
            page.on("websocket", lambda _: issues.append("websocket"))
            page.goto(url)
            count += geometry(page, edition, target)
            interaction(page, edition, target, captures)
            context.close()
            assert not issues, (filename, issues[:3])
        version = browser.version
        browser.close()
    assert not issues and count == len(pages) * len(WIDTHS) * len(THEMES) * 8
    summary = {
        "release": f"R10.49.{number}",
        "chrome": version,
        "start_sha256": pins,
        "guides": len(pages),
        "widths": WIDTHS,
        "themes": THEMES,
        "steps": STEPS,
        "views": count,
        "errors": 0,
        "external_requests": 0,
        "horizontal_overflow": 0,
        "clipped_labels": 0,
        "menu_shifts": 0,
        "copy_pairs": 10 * len(pages),
        "clipboard": "mock success and denial",
        "before_confirmation_locked": True,
        "missing_opt_in_reset": True,
        "proxy_scope": True,
        "keyboard": True,
        "history": True,
        "screenshots": sorted(captures),
        "commands_executed": False,
        "server_tested": False,
        "production_approved": False,
    }
    output.mkdir(mode=0o700)
    for name, data in captures.items():
        (output / name).write_bytes(data)
    (output / "guide-layout.json").write_text(
        json.dumps(summary, sort_keys=True, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(summary, sort_keys=True))


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--kits", type=Path, required=True)
    parser.add_argument("--release", type=int, choices=(55, 56, 57, 58, 59), default=55)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if not __debug__:
        parser.error("Enable Python assertions.")
    os.umask(0o077)
    inspect(args.kits, args.output, args.release)
