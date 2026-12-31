"""Test the offline version-specific classroom recipient screen in Chrome, one unopened ZIP at a time.

Use Python 3.12 -IB and an independently supplied VERIFY.html digest. A single
disposable Ed25519 key signs both pinned catalogs. The key is removed before
Chrome starts. No real identity, private key or signature goes in the report.
"""

import json
import os
import re
import shutil
import subprocess
import sys
from argparse import ArgumentParser
from hashlib import sha256
from itertools import product
from pathlib import Path
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
original = sys.path[:]
sys.path[:0] = [str(HERE), str(ROOT)]
try:
    import check_portal_intake as legacy
    from check_classroom55_receipt_cli import INVENTORIES

    from scripts.delivery_signature import verify as signature
    from scripts.institution_receiving.receive import authorize
    from scripts.qa_files import _cli_path, _read, _require
finally:
    sys.path[:] = original

INDEX = {
    55: "12f7d09464f604541be1798c880be759a579e402c018f32855d5bc06921e4da8",
    56: "a3779e8449a491b42484994ef44f29fb26fbf1419332e520ff081aa55cdae75e",
    57: "fdf978c9756c917968194cf939c65e518a13fd0f43323b864f7a55517487fb24",
    58: "75d9e723034c535995d1f8647e8096c6de119c31167024964c7c1719ddfab90b",
    59: "d606d92b3feef15b7210e59f687551b4f3d34b8f2046136809531b66c52195e8",
}
TASKS = ("classroom", "server", "update")
WIDTHS = (320, 375, 390, 560, 561, 768, 800, 801, 1024, 1366)
THEMES = ("light", "dark")
FIELDS = ("manifest", "signature", "publisher", "archive", "fingerprint")
NAMES = {
    "manifest": "delivery.json",
    "signature": "delivery.json.sig",
    "publisher": "publisher.pub",
}


def digest(data):
    return sha256(data).hexdigest()


def sources(options):
    """Check before signing. Never trust a catalog just because it came with the UI."""
    number = options.release
    version = f"R10.49.{number}"
    classroom = "Autograde-Classroom-" + version
    html = _read(options.tool / "VERIFY.html", 1 << 20)
    _require(digest(html) == options.sha256, "Unexpected browser tool")
    catalogs = {}
    for name, pin in INVENTORIES[number].items():
        raw = _read(options.tool / "manifests" / name / "delivery.json", 64 << 10)
        _require(digest(raw) == pin, "Unexpected " + name + " manifest")
        catalogs[name] = raw
    index = _read(ROOT / f"docs/testing/assets/classroom{number}/media.sha256", 4096)
    _require(digest(index) == INDEX[number], "Review the independent Classroom inventory")
    pins = legacy.unique(
        [(n, h) for h, n in (line.split("  ") for line in index.decode().splitlines())]
    )
    paths = {}
    for target, edition in product(legacy.TARGETS, legacy.EDITIONS):
        name = f"{classroom}-{edition}-{target}.zip"
        row = signature._select(catalogs["classroom"], name, "institution")
        assert (
            row["release"] == version and row["sha256"] == pins[name] and row["chunks"]
        )
        path = options.media / classroom / name
        signature._check_content(path, row)
        paths["classroom", target, edition] = path
    assert len(json.loads(catalogs["classroom"])["artifacts"]) == len(paths) == 6
    # Reuse the independent source verifier without changing the shared version table.
    from unittest.mock import patch
    extra = {56: ("ee483bdc3cd5e889c22a69975622addec65d21398a2b710a189c8ebb51aecd1b",
                  "984e550494ba5138b61a5f1457d4b3d5bf555a5aabbb543a3106c992e5b0814e",
                  INVENTORIES[56]["server"]),
             57: ("1f43b0e463cf302291d6d49667c1547946972e49d907c49b0a145b9ce6720b6e",
                  "cdb2ee93fcb662a130ce3a267c739d3e2b3b8f0ac85af88771ee0f975167cc8f",
                  INVENTORIES[57]["server"]),
             58: ("9e682f5083a1fbdee17ef03cb85efc611f5635f4e736c5f9d0fe35e4ee18755e",
                  "f69adbfee34b7759b54757e9291602058b644b855811146695e634f1159ffed0",
                  INVENTORIES[58]["server"]),
             59: ("77cef15bc6374289d6982e04e821df2f3546990f9c51d1a0dba61ebcf229f83a",
                  "1906973d9d35bced71dfbf859345d580a54af76e4c291ff7a1efb172745ce928",
                  INVENTORIES[59]["server"])}
    with patch.dict(legacy.PINS, extra):
        servers = legacy.verify_inputs(options.media, catalogs["server"], number)
    for choice, path in servers.items():
        key = ("server", *choice) if choice else ("update", None, None)
        paths[key] = path
    assert len({p.name for p in paths.values()}) == len(paths) == 13
    return html, catalogs, paths


def sign(work, catalogs):
    """Use OpenSSH with neither the user's HOME nor any SSH agent."""
    with TemporaryDirectory(dir=work) as temp:

        def ssh(*args, data=b""):
            return subprocess.run(
                ["/usr/bin/ssh-keygen", *args],
                input=data,
                capture_output=True,
                check=True,
                timeout=20,
                cwd=temp,
                env={
                    "PATH": "/usr/bin:/bin",
                    "LC_ALL": "C",
                    "HOME": temp,
                    "SSH_ASKPASS_REQUIRE": "never",
                },
            ).stdout

        def proof(raw, namespace=legacy.NAMESPACE):
            return ssh(
                "-Y",
                "sign",
                "-f",
                "test",
                "-n",
                namespace,
                "-O",
                "hashalg=sha512",
                data=raw,
            )

        ssh("-q", "-t", "ed25519", "-C", "synthetic", "-N", "", "-f", "test")
        fingerprint = ssh("-lf", "test.pub", "-E", "sha256").decode().split()[1]
        public = b" ".join((Path(temp) / "test.pub").read_bytes().split()[:2]) + b"\n"
        headers = {
            name: authorize(raw, proof(raw), public, fingerprint)
            for name, raw in catalogs.items()
        }
        wrong = proof(catalogs["server"], "autograde-practice-v1@simultech-kr")
    assert not Path(temp).exists()
    return headers, fingerprint, wrong


def file(name, data):
    return {"name": name, "mimeType": "application/octet-stream", "buffer": data}


def packet(proofs, pin, task, archive):
    header = proofs["classroom" if task == "classroom" else "server"]
    return {
        **{key: file(name, header[name]) for key, name in NAMES.items()},
        "archive": archive,
        "fingerprint": pin,
    }


def put(page, field, value):
    control = page.locator("#" + field)
    if field == "fingerprint":
        control.fill(value)
    else:
        control.set_input_files(value)


def fill(page, values):
    for field in FIELDS:
        put(page, field, values[field])
    state(page, "idle")


def state(page, expected):
    expect(page.locator('#status[role="status"]')).to_have_attribute(
        "data-state", expected, timeout=30000
    )
    results = page.locator("#results")
    expect(results).to_have_count(1)
    if expected == "pass":
        expect(results).to_be_visible()
        expect(results).to_contain_text("START.html")
        expect(page.locator("#message")).to_have_text(
            page.locator("#expected-name").text_content()
        )
    else:
        expect(results).to_be_hidden()


def empty(page):
    state(page, "idle")
    assert page.evaluate(
        "ids => ids.every(id => !document.getElementById(id).value)", list(FIELDS)
    )


def snapshot(page):
    # Return identities only to check that unrelated inputs survive a correction.
    return page.evaluate(
        """ids => ids.map(id => {
        const e = document.getElementById(id);
        return e.type === 'file' ? [...e.files].map(f => [f.name, f.size, f.lastModified]) : e.value;
    })""",
        list(FIELDS),
    )


def change(page, task):
    link = page.locator(f'nav a[href="#{task}"]')
    link.focus()
    page.keyboard.press("Enter")
    expect(page.locator('nav a[aria-current="page"]')).to_have_attribute(
        "href", "#" + task
    )
    for field in ("target", "edition"):
        assert page.locator("#" + field).is_disabled() == (task == "update")


def choose(page, choice, archive):
    task, target, edition = choice
    change(page, task)
    if task != "update":
        page.select_option("#target", target)
        page.select_option("#edition", edition)
    expect(page.locator("#expected-name")).to_have_text(archive.name)
    empty(page)


def shot(page, out, name, pin):
    # No unmasked capture is ever written, including during a failed attempt.
    page.evaluate("window.scrollTo({top:0,behavior:'instant'})")
    body = page.locator("body").inner_text()
    assert pin not in body and pin[7:19] not in body and pin[-12:] not in body
    assert not re.search(
        r"file:/|/Users/|/private/|/home/|ssh-ed25519 |SHA256:[A-Za-z0-9+/]{43}", body
    )
    size = page.viewport_size
    height = page.evaluate("document.documentElement.scrollHeight")
    page.set_viewport_size(dict(size, height=height))
    page.evaluate("window.scrollTo({top:0,behavior:'instant'})")
    footer = page.locator("footer").bounding_box()
    assert footer["y"] + footer["height"] <= height + 1
    field = page.locator("#fingerprint")
    page.screenshot(
        path=out / (name + ".png"),
        animations="disabled",
        mask=[field] if field.input_value() else [],
        mask_color="#64748b",
    )
    page.set_viewport_size(size)


MEASURE = """() => {
 const $ = s => document.querySelector(s), all = s => [...document.querySelectorAll(s)];
 const rect = el => el.getBoundingClientRect();
 const pos = el => {const r=rect(el); return [r.x,r.y,r.width,r.height].map(Math.round)};
 const near = (a,b) => Math.abs(a-b)<=1;
 const errors=[], links=all("nav a"), left=rect($("#settings")), right=rect($("#inputs"));
 window.scrollTo({top:0,behavior:'instant'});
 if(document.documentElement.scrollWidth>innerWidth+1) errors.push("page overflow");
 for(const el of all("header,nav,nav a,main,aside,section,h2,p,label,button,.pick,select,#fingerprint,#expected-name,.feedback,.chosen")){
   if (!el.offsetWidth) continue;
   const r=rect(el), id=el.id || el.className || el.tagName;
   if(r.left<-.5 || r.right>innerWidth+.5 || (el.id!=="fingerprint" && el.scrollWidth>el.clientWidth+1))
     errors.push("clip "+id);
   if(el.matches("button,select,nav a,.pick,#fingerprint") && (r.width<44 || r.height<44))
     errors.push("target "+id);
 }
 if(links.length!==3 || links.some(a=> !near(rect(a).top,rect(links[0]).top)
      || !near(rect(a).width,rect(links[0]).width) || !near(rect(a).height,rect(links[0]).height)))
   errors.push("top navigation");
 if(innerWidth>800){
   if(!near(left.top,right.top) || left.right>=right.left) errors.push("panels");
 } else if(!near(left.left,right.left) || !near(left.width,right.width) || left.bottom>=right.top)
   errors.push("stack");
 const selects=all("#settings select").map(rect);
 if(innerWidth<=800 && innerWidth>560 ? !near(selects[0].y, selects[1].y)
    : !near(selects[0].x, selects[1].x)) errors.push("selectors");
 const picks=all("#inputs .fields .pick").map(rect);
 if(innerWidth>560 && (!near(picks[0].y,picks[1].y)||!near(picks[2].y,picks[3].y))) errors.push("file rows");
 if(!near(rect($("#reset")).top,rect($("#verify")).top)) errors.push("buttons");
 return {errors,tabs:links.map(pos),left:Math.round(left.x),theme:getComputedStyle(document.documentElement).colorScheme};
}"""


def geometry(page, memo=None):
    page.evaluate("window.scrollTo({top:0,behavior:'instant'})")
    info = page.evaluate(MEASURE)
    assert not info["errors"], (page.viewport_size["width"], info["errors"])
    if memo is not None:
        assert info == memo, "Menu or settings left edge moved"
    return info


def layout(page, output, pin):
    expect(page.locator("nav a")).to_have_count(3)
    assert page.locator("nav a").evaluate_all("a=>a.map(e=>e.hash.slice(1))") == list(
        TASKS
    )
    for width, theme in product(WIDTHS, THEMES):
        page.set_viewport_size({"width": width, "height": 900})
        page.emulate_media(color_scheme=theme)
        memo = None
        for task in TASKS:
            change(page, task)
            if task != "update":
                page.select_option("#target", "ubuntu-amd64")
                page.select_option("#edition", "google")
            empty(page)
            memo = geometry(page, memo)
            assert memo["theme"] == theme
            if (task, width, theme) == ("classroom", 1366, "light"):
                shot(page, output, "classroom-1366", pin)


def verify(page, expected, field=None):
    before = snapshot(page)
    page.locator("#verify").click()
    state(page, expected)
    if field:
        invalid = page.locator('[aria-invalid="true"]')
        expect(invalid).to_have_count(1)
        expect(invalid).to_be_focused()
        if isinstance(field, str):
            field = (field,)
        assert invalid.get_attribute("id") in field
        assert snapshot(page) == before, "Failed verification discarded inputs"
    else:
        expect(page.locator('[aria-invalid="true"]')).to_have_count(0)
    geometry(page)


def good_archives(page, paths, proofs, pin, out):
    for index, (choice, path) in enumerate(paths.items()):
        width = (1366, 320, 801, 390, 560, 1024)[index % 6]
        page.set_viewport_size({"width": width, "height": 900})
        page.emulate_media(color_scheme=THEMES[index % 2])
        choose(page, choice, path)
        fill(page, packet(proofs, pin, choice[0], path))
        verify(page, "pass")
        if index in (0, 7):
            shot(page, out, "verified-1366" if index == 0 else "server-dark-320", pin)


def damaged_files(work, update):
    damaged = work / update.name
    shutil.copyfile(update, damaged)
    with damaged.open("r+b") as stream:
        stream.seek(-1, 2)
        value = stream.read(1)[0]
        stream.seek(-1, 2)
        stream.write(bytes([value ^ 1]))
    wrong = work / "renamed.zip"
    shutil.copyfile(update, wrong)
    return damaged, wrong


def invalid_cases(page, proofs, pin, namespace, paths, work, out):
    update = paths["update", None, None]
    values = packet(proofs, pin, "update", update)
    other = packet(
        proofs, pin, "classroom", paths["classroom", "macos-arm64", "google"]
    )
    damaged, wrong = damaged_files(work, update)
    changed_pin = "SHA256:" + ("B" if pin[7] == "A" else "A") + pin[8:]
    pub = proofs["server"]["publisher.pub"]
    bad_pub = pub[:-2] + (b"B" if pub[-2:-1] == b"A" else b"A") + b"\n"
    cases = {
        "wrong_fingerprint": ("fingerprint", changed_pin),
        "malformed_fingerprint": ("fingerprint", "no-fingerprint"),
        "publisher_replaced": ("publisher", file("publisher.pub", bad_pub)),
        "private_key_label": (
            "publisher",
            file("publisher.pub", b"-----BEGIN OPENSSH PRIVATE KEY-----\n"),
        ),
        "different_manifest": ("manifest", other["manifest"]),
        "manifest_changed": (
            "manifest",
            file("delivery.json", proofs["server"]["delivery.json"] + b"\n"),
        ),
        "signature_for_classroom": ("signature", other["signature"]),
        "practice_namespace": ("signature", file("delivery.json.sig", namespace)),
        "renamed": ("archive", wrong),
        "last_byte": ("archive", damaged),
        "truncated": ("archive", file(update.name, b"incomplete")),
        "installer_for_update": (
            "archive",
            paths["server", "ubuntu-arm64", "standard"],
        ),
    }
    # Each field is changed after success. It must immediately invalidate the
    # old success, while a single correction recovers the remaining fields.
    for name, (field, replacement) in cases.items():
        put(page, field, replacement)
        state(page, "idle")
        verify(page, "fail", field)
        if name == "last_byte":
            shot(page, out, "damaged-archive-1366", pin)
        put(page, field, values[field])
        state(page, "idle")
        verify(page, "pass")
    return list(cases)


def cancel(page, update):
    # Let Chrome calculate the real last chunk. Delay delivery of that one
    # result to deterministically reset the screen before the final paint.
    page.evaluate(
        """last => {
      const subtle=crypto.subtle, original=subtle.digest.bind(subtle);
      subtle.digest=async (algorithm,data) => {
        const value=await original(algorithm,data);
        if(data.byteLength===last){
          subtle.digest=original;
          await new Promise(done=>{window.finishCheck=done;document.documentElement.dataset.paused="true";});
        }
        return value;
      };
    }""",
        update.stat().st_size % legacy.CHUNK,
    )
    page.locator("#verify").click()
    expect(page.locator("html")).to_have_attribute("data-paused", "true", timeout=20000)
    state(page, "busy")
    expect(page.locator("#verify")).to_be_disabled()
    page.locator("#reset").click()
    empty(page)
    page.evaluate("""async () => {
        window.finishCheck();
        await new Promise(done=>requestAnimationFrame(()=>requestAnimationFrame(done)));
    }""")
    empty(page)


def bundled_files(page, proofs, pin, paths, work):
    """Choose unordered FileLists, including the original full-size ZIP."""
    archive = paths["update", None, None]
    wrong = paths["server", "ubuntu-amd64", "google"]
    originals = []
    for name, data in proofs["server"].items():
        original = work / name
        original.write_bytes(data)
        originals.append(original)
    copies = work / "copy"
    copies.mkdir(mode=0o700)
    extra = copies / "extra.txt"
    extra.write_text("test")
    duplicate = copies / originals[0].name
    shutil.copyfile(originals[0], duplicate)
    bundle = page.locator("#bundle")
    assert bundle.get_attribute("multiple") is not None
    cases = {
        "duplicate_file": [*originals, duplicate],
        "unknown_file": [*originals, extra],
        "missing_file": originals[1:],
        "multiple_zips": [*originals, archive, wrong],
        "wrong_group_zip": [*originals, wrong],
    }
    for selected in cases.values():
        put(page, "fingerprint", pin)
        put(page, "archive", archive)
        bundle.set_input_files(selected)
        state(page, "fail")
        expect(bundle).to_be_focused()
        expect(bundle).to_have_attribute("aria-invalid", "true")
        assert snapshot(page) == [[], [], [], [], ""]
        geometry(page)
    for count in (4, 3):
        bundle.set_input_files(
            [archive, *originals[::-1]] if count == 4 else originals[::-1]
        )
        state(page, "idle")
        old = snapshot(page)
        assert (
            old[-1] == ""
            and all(len(item) == 1 for item in old[:3])
            and len(old[3]) == count - 3
        )
        if count == 3:
            put(page, "archive", archive)
        put(page, "fingerprint", pin)
        verify(page, "pass")
    return list(cases)


def transitions(page, proofs, pin, paths):
    change(page, "classroom")
    empty(page)
    verify(page, "fail", "target")
    page.select_option("#target", "ubuntu-arm64")
    verify(page, "fail", "edition")
    page.select_option("#edition", "standard")
    values = packet(
        proofs, pin, "classroom", paths["classroom", "ubuntu-arm64", "standard"]
    )
    for field in ("manifest", "signature", "publisher", "archive", "fingerprint"):
        if field == "archive":
            put(page, "fingerprint", pin)
        if field == "fingerprint":
            put(page, field, "")
        verify(page, "fail", field)
        put(page, field, values[field])
        state(page, "idle")
    page.locator("#fingerprint").press("Enter")
    state(page, "pass")
    for field, value in (("target", "macos-arm64"), ("edition", "google")):
        page.select_option("#" + field, value)
        empty(page)
        if field == "edition":
            values["archive"] = paths["classroom", "macos-arm64", "standard"]
        fill(page, values)
        verify(page, "fail", "archive")
    change(page, "server")
    empty(page)
    page.go_back()
    expect(page.locator("nav a[aria-current]")).to_have_attribute("href", "#classroom")
    empty(page)
    page.go_forward()
    expect(page.locator("nav a[aria-current]")).to_have_attribute("href", "#server")
    empty(page)


def workflow(browser, html, paths, proofs, pin, namespace, work, shots):
    private = work / "VERIFY.html"
    private.write_bytes(html)
    url = private.as_uri()
    errors = []
    with browser.new_context(
        offline=True, service_workers="block", locale="ko-KR", accept_downloads=False
    ) as context:
        context.set_default_timeout(6000)
        context.on(
            "request",
            lambda r: errors.append("external") if r.url.split("#")[0] != url else None,
        )
        context.on("weberror", lambda _: errors.append("script"))
        context.on(
            "console", lambda m: errors.append("console") if m.type == "error" else None
        )
        page = context.new_page()
        for event in ("download", "websocket", "popup", "worker"):
            page.on(event, lambda _, key=event: errors.append(key))
        page.goto(url)
        csp = page.locator('meta[http-equiv="Content-Security-Policy"]').get_attribute(
            "content"
        )
        assert "default-src 'none'" in csp and "connect-src 'none'" in csp
        empty(page)
        layout(page, shots, pin)
        good_archives(page, paths, proofs, pin, shots)
        rejected = invalid_cases(page, proofs, pin, namespace, paths, work, shots)
        rejected += bundled_files(page, proofs, pin, paths, work)
        cancel(page, paths["update", None, None])
        transitions(page, proofs, pin, paths)
        assert (
            not context.cookies()
            and page.evaluate("localStorage.length + sessionStorage.length") == 0
        )
        assert not page.evaluate("indexedDB.databases()")
        assert context.pages == [page]
    assert not errors, errors[:3]
    return rejected


def check(options):
    output = options.output
    _require(
        not os.path.lexists(output)
        and output.parent.resolve(strict=True) == output.parent
        and not any(output.is_relative_to(p) for p in (options.media, options.tool)),
        "Use a fresh report folder",
    )
    html, catalogs, paths = sources(options)
    with TemporaryDirectory(prefix="classroom-verification-") as tmp:
        work = Path(tmp).resolve()
        proofs, pin, namespace = sign(work, catalogs)
        shots = work / "screens"
        shots.mkdir(mode=0o700)
        with (
            sync_playwright() as pw,
            pw.chromium.launch(channel="chrome", chromium_sandbox=True) as browser,
        ):
            version = browser.version
            rejected = workflow(
                browser, html, paths, proofs, pin, namespace, work, shots
            )
        result = {
            "release": f"R10.49.{options.release}",
            "chrome": version,
            "offline": True,
            "external_requests": 0,
            "synthetic_signers": 1,
            "publisher_verified": False,
            "production_approved": False,
            "verifier_sha256": options.sha256,
            "manifest_sha256": INVENTORIES[options.release],
            "archives_verified": sorted(p.name for p in paths.values()),
            "rejected": rejected,
            "batch_selection": [3, 4],
            "input_correction": True,
            "reset_during_verification": True,
            "keyboard_navigation": True,
            "widths": WIDTHS,
            "themes": THEMES,
            "tasks": TASKS,
            "geometry_views": len(WIDTHS) * len(THEMES) * len(TASKS),
        }
        output.mkdir(mode=0o700)
        for screen in shots.glob("*.png"):
            shutil.copyfile(screen, output / screen.name)
        (output / "summary.json").write_text(
            json.dumps(result, sort_keys=True, indent=2) + "\n"
        )
    print(
        "Offline verification complete",
        len(paths),
        "ZIPs",
        len(rejected),
        "rejected cases",
    )


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Enable assertions")
    parser = ArgumentParser(allow_abbrev=False, description=__doc__)
    parser.add_argument("--sha256", required=True)
    parser.add_argument("--release", type=int, choices=tuple(INDEX), default=55)
    for option in ("--media", "--tool", "--output"):
        parser.add_argument(option, type=_cli_path, required=True)
    os.umask(0o077)
    try:
        check(parser.parse_args())
    except Exception as error:  # noqa: BLE001 - redact browser inputs below
        # Locator diagnostics may contain file names, real paths or current input values.
        import traceback

        lines = [
            f.lineno
            for f in traceback.extract_tb(error.__traceback__)
            if Path(f.filename) == Path(__file__)
        ]
        print(
            json.dumps(
                {"ok": False, "error": type(error).__name__, "locations": lines}
            ),
            file=sys.stderr,
        )
        sys.exit(1)
