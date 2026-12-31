"""Check the offline field guide in Chrome. Parse commands with bash -n, never execute them."""
from argparse import ArgumentParser
from hashlib import sha256
from itertools import product
import json
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright


ROOT = Path(__file__).resolve().parents[2]
WIDTHS = [320, 360, 389, 390, 540, 640, 680, 681, 768, 1100, 1366]
THEMES = ("light", "dark")
CONTROLS = {"edition": ["standard", "google"], "cpu": ["amd64", "arm64"], "run": ["01", "02", "03"]}
PROFILES = list(product(*CONTROLS.values()))
STEPS = ["#files", "#prepare", "#engine", "#classroom"]
COMMANDS = {"prepare-code": "--prepare-qa", "engine-code": "--install", "classroom-code": "--rehearse"}
CAPTURES = {(390, "dark"): PROFILES[-1], (1100, "light"): PROFILES[0]}

# The user's clipboard must never be touched, including by a legacy copy fallback.
MOCK = """
Object.defineProperty(navigator, "clipboard", {value: {
    writeText: async text => {
        if (window.denyCopy) throw new Error("Denied");
        window.lastCopy = text;
    }
}});
document.addEventListener("copy", event => event.preventDefault(), true);
"""
MEASURE = """
() => {
    window.scrollTo({top:0, left:0, behavior:'instant'});
    const errors = [];
    if (document.documentElement.scrollWidth > innerWidth) errors.push("page");
    const visible = el => el.getClientRects().length > 0;
    // A native select may silently clip its label even when scrollWidth == clientWidth.
    // Let Chrome measure the full native control, including the dropdown arrow.
    for (const select of document.querySelectorAll("select")) {
        const natural = select.cloneNode(true);
        natural.removeAttribute("id");
        Object.assign(natural.style, {position:"fixed", visibility:"hidden", width:"max-content", top:"0", left:"0"});
        select.after(natural);
        if (!visible(select) || select.offsetWidth < natural.offsetWidth) errors.push(select.id + " label clipped");
        natural.remove();
    }
    for (const el of document.querySelectorAll("header,main,nav,nav a,section,h1,h2,p,li,pre,select,button,footer")) {
        if (!visible(el)) continue;
        const box = el.getBoundingClientRect();
        if (box.left < -.5 || box.right > innerWidth + .5 || el.scrollWidth > el.clientWidth + 1)
            errors.push(el.id || el.tagName);
    }
    const menu = [...document.querySelectorAll("nav a")].map(el => {
        const {x,y,width,height} = el.getBoundingClientRect();
        if (!visible(el) || width < 1 || height < 1) errors.push("hidden navigation");
        return [x,y,width,height];
    });
    const buttons = [...document.querySelectorAll("button[data-copy]")].map(el => el.dataset.copy);
    const commands = Object.fromEntries([...document.querySelectorAll("pre[id]")].map(el => [el.id, el.textContent]));
    const labels = ["tool", "server", "destination"].map(id => document.getElementById(id).textContent);
    return {menu, buttons, commands, errors, labels};
}
"""


def syntax(commands, profile, fingerprint, tmp):
    edition, cpu, run = profile
    shared = ('TOOL="$HOME/media54/Autograde-Station-R10.49.54.pyz"',
              f'ZIP="$HOME/media54/Autograde-Server-R10.49.54-{edition}-ubuntu-{cpu}.zip"',
              f'TOOLS="$HOME/qa54-{edition}-{cpu}-{run}"', fingerprint)
    assert set(commands) == COMMANDS.keys()
    for key, action in COMMANDS.items():
        code = commands[key]
        assert all(part in code for part in (*shared, action)), (profile, key, "command mismatch")
        if key != "engine-code":
            assert f"--edition {edition} {action}" in code, (profile, key, "edition mismatch")
        # No shell string evaluation, no inherited BASH_ENV and no commands on argv.
        check = subprocess.run(["/bin/bash", "--noprofile", "--norc", "-n"], input=code.encode(),
                               env={}, cwd=tmp, capture_output=True, timeout=5)
        assert check.returncode == 0, (profile, key, "bash -n")


def inspect(page, width, theme, expected, fingerprint, tmp, captures):
    page.set_viewport_size({"width": width, "height": 840})
    page.emulate_media(color_scheme=theme)
    page.mouse.move(0, 0)
    page.evaluate("document.fonts.ready")
    assert page.evaluate("getComputedStyle(document.documentElement).colorScheme") == theme
    baseline = page.evaluate(MEASURE)["menu"]
    for profile in PROFILES:
        for key, value in zip(CONTROLS, profile, strict=True):
            field = page.locator(f"select#{key}")
            if field.input_value() != value:
                field.select_option(value)
        page.evaluate("new Promise(resolve => requestAnimationFrame(resolve))")
        state = page.evaluate(MEASURE)
        case = (width, theme, profile)
        assert not state["errors"], (case, state["errors"])
        assert len(state["menu"]) == len(baseline) == 4
        for before, after in zip(baseline, state["menu"], strict=True):
            assert all(abs(a - b) <= .5 for a, b in zip(before, after, strict=True)), (case, "menu shifted")
        assert sorted(state["buttons"]) == sorted(COMMANDS)
        edition, cpu, run = profile
        assert state["labels"] == ["Autograde-Station-R10.49.54.pyz",
                                   f"Autograde-Server-R10.49.54-{edition}-ubuntu-{cpu}.zip",
                                   f"~/qa54-{edition}-{cpu}-{run}/result/RESULT.html"], case
        if profile not in expected:
            syntax(state["commands"], profile, fingerprint, tmp)
            expected[profile] = state["commands"]
        assert state["commands"] == expected[profile], (case, "command changed across layouts")
        if CAPTURES.get((width, theme)) == profile:
            page.evaluate("document.activeElement.blur()")
            expect(page.locator('nav a[aria-current="location"]')).to_have_attribute("href", "#files")
            assert page.locator("nav a:hover").count() == 0
            height = page.evaluate("document.documentElement.scrollHeight")
            captures[width] = page.screenshot(full_page=True, animations="disabled")
            assert captures[width][16:24] == width.to_bytes(4, "big") + height.to_bytes(4, "big")

    for href in STEPS:
        anchor = page.locator(f'nav a[href="{href}"]')
        if theme == "light":
            anchor.click()
        else:
            anchor.focus()
            page.keyboard.press("Enter")
        expect(page.locator(href)).to_be_in_viewport()
        assert page.evaluate("location.hash") == href
        expect(page.locator('nav a[aria-current="location"]')).to_have_attribute("href", href)
        if href != "#files":
            key = href[1:] + "-code"
            page.evaluate("window.lastCopy = null")
            page.locator(f'button[data-copy="{key}"]').click()
            page.wait_for_function("window.lastCopy !== null")
            assert page.evaluate("window.lastCopy") == expected[PROFILES[-1]][key] + "\n", (width, theme, key, "copy")
    page.evaluate("window.denyCopy = true")
    page.locator('button[data-copy="classroom-code"]').click()
    expect(page.locator("#status")).to_contain_text("Ctrl+C")
    assert page.evaluate("getSelection().toString()") == expected[PROFILES[-1]]["classroom-code"]
    page.evaluate("window.denyCopy = false")


def run(output, channel, fingerprint):
    if output.exists() or output.is_symlink():
        raise FileExistsError("Choose a new evidence directory")
    sys.path.insert(0, str(ROOT))
    try:
        from scripts.classroom_station_guide import render
    finally:
        sys.path.pop(0)
    html = render(fingerprint)
    expected, captures, problems = {}, {}, []
    with TemporaryDirectory() as tmp, sync_playwright() as pw:
        target = Path(tmp).resolve() / "guide.html"
        target.write_bytes(html)
        url = target.as_uri()
        browser = pw.chromium.launch(channel=channel, args=["--disable-background-networking"])
        ctx = browser.new_context(locale="ko-KR", offline=True, reduced_motion="reduce", service_workers="block")
        ctx.set_default_timeout(5000)
        ctx.add_init_script(MOCK)
        ctx.on("request", lambda req: problems.append("external request") if req.url.split("#")[0] != url else None)
        ctx.route("**/*", lambda route: route.continue_() if route.request.url.split("#")[0] == url else route.abort())
        page = ctx.new_page()
        page.on("websocket", lambda _: problems.append("websocket"))
        page.on("pageerror", lambda _: problems.append("page error"))
        page.on("console", lambda msg: problems.append("console error") if msg.type == "error" else None)
        page.goto(url)
        assert not problems, problems[:3]
        assert page.locator("nav a").evaluate_all("links => links.map(a => a.getAttribute('href'))") == STEPS
        for key, values in CONTROLS.items():
            field = page.locator(f"select#{key}")
            assert field.input_value() == values[0]
            assert field.locator("option").evaluate_all("nodes => nodes.map(n => n.value)") == values
        for theme, width in product(THEMES, WIDTHS):
            inspect(page, width, theme, expected, fingerprint, tmp, captures)
            assert not problems, (theme, width, problems[:3])
        version = browser.version
        ctx.close()
        browser.close()
    assert not problems and len(expected) == len(PROFILES) and set(captures) == {390, 1100}
    data = dict(release="R10.49.54", chrome=version, station_sha256=fingerprint, guide_sha256=sha256(html).hexdigest(),
                layout_only=True, field_rehearsal=False, production_approved=False, themes=THEMES, widths=WIDTHS,
                profiles=len(expected), views=len(expected) * len(THEMES) * len(WIDTHS), controls=CONTROLS,
                horizontal_overflow=0, clipped_labels=0, menu_shifts=0, steps=STEPS, keyboard=True,
                clipboard="simulated success and denial",
                syntax="bash -n", syntax_checks=len(expected) * len(COMMANDS), commands_executed=False,
                network_requests=0, console_errors=0, page_errors=0)
    output.mkdir(mode=0o700)
    for width, png in captures.items():
        (output / f"guide-{width}.png").write_bytes(png)
    (output / "guide-layout.json").write_text(json.dumps(data, sort_keys=True, indent=2) + "\n", encoding="utf-8")
    print(f"{data['views']} layouts, {data['syntax_checks']} syntax checks, no commands executed, no network")


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--channel", default="chrome")
    parser.add_argument("--sha256", required=True)
    args = parser.parse_args()
    if not __debug__ or not re.fullmatch("[0-9a-f]{64}", args.sha256):
        parser.error("Enable assertions and provide a lowercase 64-digit SHA-256 fingerprint")
    run(args.output, args.channel, args.sha256)
