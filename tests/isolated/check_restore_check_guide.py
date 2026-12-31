"""Run the standalone semester restore guide with in-memory synthetic ZIPs and offline Chrome."""
from argparse import ArgumentParser
from base64 import b64encode
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from playwright.sync_api import expect, sync_playwright

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[1])]
from restore_check_samples import sample
from scripts.qa_files import _read

WIDTHS = (320, 390, 680, 681, 960, 1366)
THEMES = ("light", "dark")
SLOTS = ("before", "after")


def _alter(raw, reason):
    """Use a valid ZIP container even when the grade table or inventory is wrong."""
    buffer = BytesIO()
    with ZipFile(BytesIO(raw)) as original, ZipFile(buffer, "w") as target:
        for info in original.infolist():
            data = original.read(info)
            if reason == "empty" and info.filename.endswith("/main.py"):
                continue
            if reason == "empty" and info.filename == "manifest.json":
                doc = json.loads(data)
                doc["file_inventory"]["files"] = []
                data = json.dumps(doc, ensure_ascii=False).encode()
            elif reason == "inventory" and info.filename == "manifest.json":
                doc = json.loads(data)
                del doc["file_inventory"]
                data = json.dumps(doc, ensure_ascii=False).encode()
            elif reason == "grades" and info.filename == "grades.csv":
                data = data.replace(b",100,100", b",101,101", 1)
            target.writestr(info, data)
    return buffer.getvalue()


def _private(page):
    # Include hidden elements, labels, data attributes and file inputs, not just visible text.
    assert page.evaluate(r"""async () => {
      const html = document.querySelector('main').outerHTML;
      if (/probe-private|9980\d\d|모의 학생|py101-0|python01|2026-10-10|main\.py|students\/|# example|# revised|sha256:|[0-9a-f]{64}/i.test(html))
        return false;
      if ([...document.querySelectorAll('input[type=file]')].some(el => el.files.length || el.value)) return false;
      return !localStorage.length && !sessionStorage.length && !window.name &&
        !(await indexedDB.databases()).length && (!globalThis.caches || !(await caches.keys()).length);
    }""")


def _layouts(page):
    backgrounds = set()
    for theme in THEMES:
        page.emulate_media(media="screen", color_scheme=theme)
        for width in WIDTHS:
            page.set_viewport_size(dict(width=width, height=900))
            layout = page.evaluate("""async () => {
              await document.fonts.ready;
              const root = document.documentElement;
              const [a,b] = [...document.querySelectorAll('.pair')].map(el => el.getBoundingClientRect());
              const controls = [...document.querySelectorAll('button,summary,.pair,#totals,#result,h1,h2,p,li')]
                .filter(el => el.getClientRects().length);
              return {
                fit:root.scrollWidth <= root.clientWidth + 1 && controls.every(el => {
                  const box = el.getBoundingClientRect();
                  return box.left >= -1 && box.right <= root.clientWidth + 1 &&
                    el.scrollWidth <= el.clientWidth + 1 && el.scrollHeight <= el.clientHeight + 1;
                }),
                columns:Math.abs(a.top-b.top) < 1 && a.right <= b.left && Math.abs(a.width-b.width) < 1,
                stacked:a.bottom <= b.top && Math.abs(a.left-b.left) < 1 && Math.abs(a.width-b.width) < 1,
                background:getComputedStyle(document.body).backgroundColor
              };
            }""")
            assert layout["fit"] and layout["stacked" if width <= 680 else "columns"], (width, theme)
            backgrounds.add(layout["background"])
    assert len(backgrounds) == 2
    page.emulate_media(media="screen", color_scheme="light")


def _input(page, slot):
    assert slot in SLOTS
    return page.locator(f"#{slot} input[type=file], input[type=file]#{slot}")


def _select(page, slot, files):
    _input(page, slot).set_input_files([
        dict(name=f"probe-private-{i}.zip", mimeType="application/zip", buffer=data)
        for i, data in enumerate(files)
    ])


def _dispatch(page, slot, files, action):
    # Inspect the pending state in the SAME task as selection. A real worker
    # cannot finish its message delivery in between these DOM operations.
    result = _input(page, slot).evaluate("""(input, [encoded,action]) => {
      const transfer = new DataTransfer();
      encoded.forEach((data,i) => transfer.items.add(new File(
        [Uint8Array.from(atob(data), x => x.charCodeAt(0))], 'probe-private-'+i+'.zip',
        {type:'application/zip'})));
      if (action === 'drop') {
        const target = input.closest('.pair').querySelector('.drop');
        for (const event of ['dragenter','dragover','drop']) {
          target.dispatchEvent(new DragEvent(event, {bubbles:true, cancelable:true, dataTransfer:transfer}));
        }
      } else {
        input.files = transfer.files;
        input.dispatchEvent(new Event('change', {bubbles:true}));
      }
      const {reason,status} = document.querySelector('#result').dataset;
      const staleBlocked = status !== 'pass' && reason === 'reading' && document.querySelector('#print').disabled;
      if (action === 'clear') document.querySelector('#clear').click();
      return staleBlocked;
    }""", [[b64encode(raw).decode("ascii") for raw in files], action])
    assert result


def _outcome(page, reason, *, printable=False):
    target = page.locator("#result")
    status = {"waiting": "waiting", "matched": "pass"}.get(reason, "warning")
    expect(target).to_have_attribute("data-reason", reason, timeout=12000)
    expect(target).to_have_attribute("data-status", status)
    if printable:
        expect(page.locator("#print")).to_be_enabled()
        expect(page.locator("#totals")).to_be_visible()
        expect(page.locator("#totals")).to_contain_text("40명")
    else:
        expect(page.locator("#print")).to_be_disabled()
    _private(page)


def exercise(page):
    def pair(phase, fault=None):
        return [sample(policy, phase, fault) for policy in ("best", "latest")]

    before, after = pair("before"), pair("after")
    expect(page.locator("#app")).to_be_visible()
    expect(page.locator("#startup")).to_be_hidden()
    _outcome(page, "waiting")
    for slot in SLOTS:
        assert _input(page, slot).evaluate("el => el.multiple")
    page.locator("summary").press("Enter")
    expect(page.locator("details ol")).to_be_visible()
    _layouts(page)
    page.locator("summary").press("Enter")
    _select(page, "before", before)
    expect(page.locator(".pair.ready")).to_have_count(1)
    _outcome(page, "waiting")
    _dispatch(page, "after", after[::-1], "drop")
    _outcome(page, "matched", printable=True)
    _layouts(page)

    # Test the button without opening the host's native print dialog.
    page.evaluate("() => {window.print = () => { window.printInvoked = true; };}")
    page.locator("#print").press("Enter")
    assert page.evaluate("window.printInvoked === true")
    page.emulate_media(media="print")
    for selector in (".pairs", "#print", "#clear", "details"):
        expect(page.locator(selector)).to_be_hidden()
    expect(page.locator("aside")).to_be_visible()
    _outcome(page, "matched", printable=True)
    page.emulate_media(media="screen")

    _dispatch(page, "after", pair("after", "corrupt"), "change")
    _outcome(page, "source")
    _layouts(page)
    failures = {
        "policies": [after[0], after[0]],
        "grades": [_alter(after[0], "grades"), after[1]],
        "inventory": [_alter(after[0], "inventory"), after[1]],
        "archive": [b"not-a-zip", after[1]],
        "scope": [pair("after", "changed")[0], after[1]],
    }
    for reason, files in failures.items():
        _select(page, "after", files)
        _outcome(page, reason)
        expect(page.locator(".pair.ready")).to_have_count(1)

    # Each failed replacement must leave the validated opposite slot intact.
    for reason, files in (("matched", after), ("changed", pair("after", "changed")),
                          ("scope", pair("after", "course")), ("reused", before)):
        _select(page, "after", files)
        _outcome(page, reason, printable=True)
    _select(page, "before", after)
    _outcome(page, "reversed", printable=True)
    _dispatch(page, "after", after, "clear")
    _outcome(page, "waiting")
    expect(page.locator(".pair.ready")).to_have_count(0)
    expect(page.locator("#totals")).to_be_hidden()
    _select(page, "after", after)
    expect(page.locator(".pair.ready")).to_have_count(1)
    _outcome(page, "waiting")
    _select(page, "before", before)
    _outcome(page, "matched", printable=True)
    page.locator("#clear").press("Enter")
    _outcome(page, "waiting")
    expect(page.locator("#totals")).to_be_hidden()
    for slot, pair_data in zip(SLOTS, (before, after)):
        _select(page, slot, [_alter(raw, "empty") for raw in pair_data])
        expect(page.locator(f"#{slot}.ready")).to_be_visible()
    expect(page.locator("#result")).to_have_attribute("data-reason", "matched")
    expect(page.locator("#result")).to_have_attribute("data-status", "warning")
    expect(page.locator("#summary")).to_contain_text("빈 제출물")
    _private(page)
    page.reload()
    _outcome(page, "waiting")
    expect(page.locator("#totals")).to_be_hidden()
    return sorted(["source", *failures])


def check(path):
    assert path.is_absolute() and path.resolve(strict=True) == path and path.suffix == ".html"
    source = _read(path, 4 << 20)
    uri, errors = path.as_uri(), []
    with TemporaryDirectory(prefix="ag-restore-check-") as temp, sync_playwright() as pw:
        with pw.chromium.launch(channel="chrome", chromium_sandbox=True, downloads_path=temp) as browser:
            ctx = browser.new_context(offline=True, service_workers="block", accept_downloads=False, locale="ko-KR")
            ctx.route("**/*", lambda r: r.continue_() if r.request.url == uri else r.abort())
            ctx.on("request", lambda r: errors.append("request") if r.url != uri else None)
            page = ctx.new_page()
            page.set_default_timeout(6000)
            page.on("pageerror", lambda _: errors.append("script"))
            page.on("console", lambda event: errors.append("console") if event.type == "error" else None)
            page.on("download", lambda _: errors.append("download"))
            page.on("websocket", lambda _: errors.append("socket"))
            page.goto(uri)
            failures = exercise(page)
            assert not ctx.cookies() and len(ctx.pages) == 1 and not errors, errors
            version = browser.version
            ctx.close()
    assert not os.path.lexists(temp) and _read(path, 4 << 20) == source
    return dict(passed=True, production_approved=False, synthetic=True, students=40, chrome=version,
                page_sha256=sha256(source).hexdigest(), external_requests=0, temporary_removed=True,
                layouts=len(WIDTHS) * len(THEMES) * 3, widths=list(WIDTHS), themes=list(THEMES),
                print_layout=True, print_button=True, cleared_pending=True, drop_checked=True,
                no_persistent_data=True, empty_warning=True, reload_cleared=True, rejected=failures, input_order_independent=True,
                comparisons=["matched", "changed", "scope", "reused", "reversed"])


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--page", type=Path, required=True)
    if not (__debug__ and sys.flags.isolated and sys.flags.dont_write_bytecode
            and sys.version_info[:2] == (3, 12) and os.getuid() == os.geteuid() != 0):
        cli.error("Use Python 3.12 -IB as a regular user.")
    os.umask(0o077)
    print(json.dumps(check(cli.parse_args().page), sort_keys=True, indent=2))
