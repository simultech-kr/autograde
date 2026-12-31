"""Exercise the single-file rehearsal guide offline. Never run its commands or access the system clipboard."""
from argparse import ArgumentParser
from hashlib import file_digest, sha256
from itertools import product
import json
import os
from pathlib import Path
import re
import subprocess

from playwright.sync_api import expect, sync_playwright


WIDTHS = (320, 374, 375, 390, 620, 621, 680, 768, 880, 881, 1080, 1081, 1100, 1366)
THEMES = ("light", "dark")
STEPS = ("verify", "preflight", "rehearse", "result")
PROFILES = list(product(("standard", "google"), ("amd64", "arm64"), ("01", "02", "03")))
MOCK = """
Object.defineProperty(navigator, 'clipboard', {value:{
 writeText:async text=>{if(window.deny)throw Error('test'); window.copied=text;}
}});
document.addEventListener('copy',e=>e.preventDefault(),true);
"""
MEASURE = """
(profiles)=>{
 const node=id=>document.getElementById(id);
 const errors=[];
 const states=[];
 const shown=el=>el.getClientRects().length>0;
 const set=(el,value)=>{
  if(el.type==='checkbox')el.checked=value;
  else el.value=value;
  el.dispatchEvent(new Event('change',{bubbles:true}));
 };
 for(const [edition,cpu,run] of profiles){
  for(const [id,value] of Object.entries({edition,cpu,run}))set(node(id),value);
  const step=document.querySelector('nav a[aria-current]').hash.slice(1);
  if(node('install').checked)errors.push('stale consent');
  if(!shown(node(step))||shown(node('copy'))!==(step!=='result'))errors.push('stage');
  for(const install of (step==='rehearse'?[false,true]:[false])){
   if(install)set(node('install'),true);
   window.scrollTo(0,0);
   if(document.documentElement.scrollWidth>innerWidth)errors.push('page');
   for(const el of document.querySelectorAll('h1,h2,h3,header,nav,nav a,p,summary,select,button,pre,label,.toolbar,section,footer')){
    if(!shown(el))continue;
    const box=el.getBoundingClientRect();
    if(box.left<-.5||box.right>innerWidth+.5||el.scrollWidth>el.clientWidth+1)
     errors.push(el.id||el.tagName);
    if(el.matches('nav a,select,button,summary,.consent label')&&(box.height<44||box.width<44))
     errors.push('target '+(el.id||el.tagName));
    if(el.tagName==='SELECT'){
     const natural=el.cloneNode(true);
     natural.removeAttribute('id');
     Object.assign(natural.style,{position:'fixed',visibility:'hidden',width:'max-content',top:0,left:0});
     el.after(natural);
     if(el.offsetWidth<natural.offsetWidth)errors.push('clipped '+el.id);
     natural.remove();
    }
   }
   const rect=el=>{const r=el.getBoundingClientRect();return [r.x,r.y,r.width,r.height]};
   if(innerWidth>880&&Math.abs(rect(node('action'))[1]-rect(node('selection'))[1])>1)errors.push('heading alignment');
   if(Math.abs(rect(node('cpu'))[1]-rect(node('run'))[1])>1)errors.push('choice alignment');
   if(step!=='result'){
    const toolbar=rect(document.querySelector('.toolbar'));
    const button=rect(node('copy'));
    if(Math.abs(button[0]+button[2]-toolbar[0]-toolbar[2])>1)errors.push('copy alignment');
   }
   states.push({step,edition,cpu,run,install,menu:[...document.querySelectorAll('nav a')].map(rect),
    name:node('file').textContent,pin:node('pin').textContent,path:node('path').textContent,result:node('result-path').textContent,
    code:node('code').textContent,size:node('size').textContent});
  }
 }
 return {states,errors:errors.slice(0,3)};
}
"""


def select_step(page, step):
    page.locator(f'nav a[href="#{step}"]').click()
    expect(page.locator('nav a[aria-current]')).to_have_attribute("href", "#" + step)
    expect(page.locator("#" + step)).to_be_visible()


def check_state(state, stage, pins, commands):
    ed, cpu, n, install, body = (state[k] for k in ("edition", "cpu", "run", "install", "code"))
    name = f"Autograde-Practice-R10.49.54-{ed}-ubuntu-{cpu}.pyz"
    folder = f"practice54-{ed}-{cpu}-{n}"
    assert state["step"] == stage and state["name"] == name
    assert state["path"] == state["result"] == f"~/{folder}"
    pin = state["pin"]
    assert re.fullmatch("[a-f0-9]{64}", pin)
    assert pins.setdefault(name, (pin, state["size"])) == (pin, state["size"])
    if stage == "result":
        assert body == ""
        return
    key = (stage, ed, cpu, n, install)
    if key in commands:
        assert commands[key] == body
        return
    required = {"verify": "--verify-only", "preflight": "--preflight",
                "rehearse": f'--rehearse "$HOME/{folder}"'}[stage]
    assert f'KIT="$HOME/media54/{name}"' in body and f'PIN="{pin}"' in body
    assert f'test "$(dpkg --print-architecture)" = "{cpu}"' in body
    assert body.index("sha256sum -c -") < body.index('python3.12 -ISB "$KIT" ' + required)
    assert ("--install-grader" in body) == (stage == "rehearse" and install)
    assert ("shasum -a 256 -c -" in body) == (stage == "verify")
    assert "sudo" not in body and "R10.49.46" not in body
    subprocess.run(["/bin/bash", "--noprofile", "--norc", "-n"], env={}, input=body.encode(),
                   check=True, capture_output=True, timeout=5)
    commands[key] = body


def controls(page, captures):
    for width, theme in ((390, "dark"), (1100, "light")):
        page.set_viewport_size({"width": width, "height": 840})
        page.emulate_media(color_scheme=theme)
        for key, value in zip(("edition", "cpu", "run"), PROFILES[-1 if width == 390 else 0], strict=True):
            page.select_option("#" + key, value)
        select_step(page, "verify")
        page.click("#open-pin")
        expect(page.locator("#pin")).to_be_visible()
        page.locator("#fingerprint summary").click()
        select_step(page, "preflight")
        page.locator("#requirements summary").click()
        expect(page.locator("#requirements ul")).to_be_visible()
        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
        page.locator("#requirements summary").click()
        link = page.locator('nav a[href="#rehearse"]')
        link.focus()
        page.keyboard.press("Enter")
        expect(page.locator("#rehearse")).to_be_visible()
        expect(page.locator("#install")).not_to_be_checked()
        page.mouse.move(0, 0)
        page.evaluate("document.activeElement.blur();window.scrollTo(0,0)")
        captures[f"guide-{width}.png"] = page.screenshot(full_page=True, animations="disabled")
        page.evaluate("window.scrollTo(0,document.documentElement.scrollHeight)")
        assert abs(page.locator("nav").bounding_box()["y"]) < 1
        checkbox = page.locator("#install")
        checkbox.focus()
        page.keyboard.press("Space")
        expect(checkbox).to_be_checked()
        page.evaluate("window.deny=false; window.copied=null")
        page.click("#copy")
        body = page.text_content("#code")
        assert body.endswith("--install-grader\n)") and page.evaluate("window.copied") == body
        page.evaluate("window.deny=true; window.copied=null")
        page.click("#copy")
        expect(page.locator("#status")).to_contain_text("선택됐습니다")
        assert page.evaluate("window.copied===null && String(getSelection())===document.getElementById('code').textContent")
        page.select_option("#run", "02")
        expect(checkbox).not_to_be_checked()
        assert "--install-grader" not in page.text_content("#code")
        checkbox.check()
        select_step(page, "result")
        page.go_back()
        expect(page.locator("#rehearse")).to_be_visible()
        expect(checkbox).not_to_be_checked()
        assert "02" == page.input_value("#run")
        checkbox.check()
        page.reload()
        expect(checkbox).not_to_be_checked()


def inspect(guide, output):
    if output.exists() or output.is_symlink():
        raise ValueError("Choose a new evidence directory")
    url = guide.resolve(strict=True).as_uri()
    pins, commands, captures, issues = {}, {}, {}, []
    count = 0
    with sync_playwright() as engine:
        browser = engine.chromium.launch(channel="chrome", chromium_sandbox=True)
        context = browser.new_context(locale="ko-KR", offline=True, reduced_motion="reduce", service_workers="block")
        context.set_default_timeout(5000)
        context.add_init_script(MOCK)
        context.on("request", lambda req: issues.append("external") if req.url.split("#")[0] != url else None)
        page = context.new_page()
        page.on("pageerror", lambda _: issues.append("page error"))
        page.on("console", lambda m: issues.append("console") if m.type == "error" else None)
        page.on("websocket", lambda _: issues.append("websocket"))
        page.goto(url)
        assert page.locator("nav a").evaluate_all("links=>links.map(a=>a.hash.slice(1))") == list(STEPS)
        for width, theme in product(WIDTHS, THEMES):
            page.set_viewport_size({"width": width, "height": 840})
            page.emulate_media(color_scheme=theme)
            assert page.evaluate("getComputedStyle(document.documentElement).colorScheme") == theme
            baseline = None
            for step in STEPS:
                select_step(page, step)
                observation = page.evaluate(MEASURE, PROFILES)
                scope = (width, theme, step)
                assert not observation["errors"], (scope, observation["errors"])
                for state in observation["states"]:
                    baseline = baseline or state["menu"]
                    assert state["menu"] == baseline, (scope, "navigation shifted")
                    check_state(state, step, pins, commands)
                    count += 1
            assert not issues, (scope, issues[:2])
        controls(page, captures)
        version = browser.version
        context.close()
        browser.close()
    assert not issues and len(commands) == 48 and len(set(pin for pin, _ in pins.values())) == 4
    assert count == len(WIDTHS) * len(THEMES) * len(PROFILES) * 5
    actual = 0
    for filename, (pin, size) in pins.items():
        sibling = guide.parent / filename
        if sibling.exists():
            assert not sibling.is_symlink() and sibling.is_file()
            with sibling.open("rb") as fh:
                assert file_digest(fh, "sha256").hexdigest() == pin
            assert size == f"{sibling.stat().st_size / 1048576:.1f} MiB"
            actual += 1
    summary = dict(release="R10.49.54", guide_sha256=sha256(guide.read_bytes()).hexdigest(), chrome=version,
                   profiles=len(PROFILES), widths=WIDTHS, themes=THEMES, steps=STEPS, views=count,
                   syntax_checks=len(commands), commands_executed=False, sibling_archives_verified=actual,
                   clipboard="mock success and denial", registration_opt_in_reset=True, keyboard=True,
                   horizontal_overflow=0, clipped_labels=0, menu_shifts=0, errors=0, external_requests=0,
                   production_approved=False, rehearsal_run=False, screenshots=sorted(captures))
    output.mkdir(mode=0o700)
    for name, data in captures.items():
        (output / name).write_bytes(data)
    (output / "guide-layout.json").write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps(summary, sort_keys=True))


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--guide", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if not __debug__:
        parser.error("Enable Python assertions.")
    os.umask(0o077)
    inspect(args.guide, args.output)
