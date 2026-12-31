"""Exercise the workshop adapter with the original student Pyodide bytes, offline in Chrome."""
from argparse import ArgumentParser
from base64 import b64encode
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic

from playwright.sync_api import sync_playwright


ROOT = Path(__file__).resolve().parents[2]
PRACTICE = ROOT.parent / "output/Autograde-Python-Tariff-25/student/practice.html"
STUDENT_HASH = "1a9cb04fe924928d2dbd94272caa9c8e4a5617204833495a9d27e67409a3bc2a"


def csp_hash(text):
    return b64encode(sha256(text.encode()).digest()).decode()


def fixture(student):
    raw = student.read_bytes()
    assert sha256(raw).hexdigest() == STUDENT_HASH
    original = json.loads(raw.partition(b'<script type="application/json" id="data">')[2].partition(b"</script>")[0])
    data = {key: original[key] for key in ("version", "assets", "bridge", "worker")}
    assert data["version"] == "3.12.7"
    bridge = data["bridge"].removeprefix("<script>").removesuffix("</script>")
    assert csp_hash(bridge) == "v07bWOZsCPfYz53U8/pRyPz2jTPNlIKTbX6CIg9fq0Q="
    body = 'const runtimeData = JSON.parse(document.getElementById("runtime").textContent);\n'
    body += (ROOT / "scripts/bicycle_workshop_runtime.js").read_text(encoding="utf-8")
    assert "</script" not in body.lower()
    encoded = json.dumps(data, separators=(",", ":")).replace("<", r"\u003c")
    csp = ("default-src 'none'; base-uri 'none'; form-action 'none'; connect-src 'none'; "
           f"frame-src 'self'; worker-src blob:; script-src 'sha256-{csp_hash(body)}' "
           f"'sha256-{csp_hash(bridge)}' 'wasm-unsafe-eval'")
    return (f'<!doctype html><meta charset="utf-8"><meta http-equiv="Content-Security-Policy" content="{csp}">'
            f'<body><script type="application/json" id="runtime">{encoded}</script><script>{body}</script></body>')


def exercise(page):
    def run(code, inputs):
        result = page.evaluate("([code, input]) => runWorkshopPython(code, input)", [code, inputs])
        assert not page.locator("iframe").count()
        return result

    # Distinct globals are insufficient: module mutations must not persist either.
    assert run("import builtins\nprint(input(), getattr(builtins, 'seen', 0))\nbuiltins.seen = 1", ["첫째", "둘째"]) == [
        {"stdout": text + " 0\n", "error": "", "line": None, "lineText": ""} for text in ("첫째", "둘째")
    ]
    rows = run("def fee(n):\r\n    print('계산')\r\n    return 20 // n\r\nprint(fee(int(input())))", ["0", "5"])
    assert rows[0]["stdout"] == "계산\n" and rows[0]["error"].startswith("ZeroDivisionError:")
    assert rows[0]["line"] == 3 and rows[0]["lineText"] == "    return 20 // n"
    assert rows[1] == {"stdout": "계산\n4\n", "error": "", "line": None, "lineText": ""}
    syntax, = run("x = 2\nif x\n    pass", [""])
    assert syntax["error"].startswith("SyntaxError:") and syntax["line"] == 2 and syntax["lineText"] == "if x"
    too_long, = run("print('x' * 8193)", [""])
    assert "8,192" in too_long["error"] and len(too_long["stdout"]) <= 8192

    invalid = page.evaluate("""async () => {
      const limit = "x".repeat(24001);
      const fails = [];
      for (const [code, inputs] of [
        ["  ", [""]], [limit, [""]], ["pass", [limit]], ["pass", []],
        ["pass", new Array(33).fill("")], ["pass", [0]], ["pass", new Array(1)]
      ]) {
        try { await runWorkshopPython(code, inputs); }
        catch (error) { fails.push(error.message); }
      }
      return fails;
    }""")
    assert len(invalid) == 7 and all(invalid)

    # Cancel a non-yielding loop, immediately retry and verify that the old
    # frame cannot resolve the retry or start another case after cancellation.
    stop = page.evaluate("""async () => {
      const controller = new AbortController();
      const reason = e => e.name;
      const pending = runWorkshopPython("while True: pass", ["", ""], controller.signal).catch(reason);
      const frame = document.querySelector("iframe");
      const overlap = await runWorkshopPython("pass", [""]).catch(reason);
      await new Promise(r => setTimeout(r, 800));
      controller.abort();
      const pre = runWorkshopPython("pass", [""], controller.signal).catch(reason);
      const retry = runWorkshopPython("print(42)", [""]);
      return [frame.sandbox.value, frame.isConnected, overlap, await pending, await pre, (await retry)[0].stdout];
    }""")
    assert stop == ["allow-scripts", False, "Error", "AbortError", "AbortError", "42\n"]
    assert page.evaluate("""async () => {
      const run = runWorkshopPython("while True: pass", [""]).catch(e => e.name);
      dispatchEvent(new PageTransitionEvent("pagehide", {persisted:true}));
      return await run;
    }""") == "AbortError"
    assert not page.locator("iframe").count()
    start = monotonic()
    assert page.evaluate('runWorkshopPython("while True: pass", [""]).catch(e => e.name)') == "TimeoutError"
    elapsed = monotonic() - start
    assert 11.5 <= elapsed < 18 and not page.locator("iframe").count()
    assert run("print('완료')", [""])[0]["stdout"] == "완료\n"
    assert page.evaluate("!localStorage.length && !sessionStorage.length")
    return round(elapsed, 2)


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--student", type=Path, default=PRACTICE)
    args = parser.parse_args()
    if not __debug__:
        parser.error("Run without -O")
    errors = []
    with TemporaryDirectory() as tmp, sync_playwright() as playwright:
        path = Path(tmp) / "workshop.html"
        path.write_text(fixture(args.student), encoding="utf-8")
        uri = path.resolve().as_uri()
        browser = playwright.chromium.launch(channel="chrome", args=["--disable-background-networking"])
        context = browser.new_context(offline=True, service_workers="block")
        context.on("request", lambda r: errors.append(r.url[:80]) if r.url != uri and
                   not r.url.startswith("blob:null/") else None)
        context.on("console", lambda m: errors.append(m.text[:160]) if m.type == "error" else None)
        page = context.new_page()
        page.on("pageerror", lambda e: errors.append(str(e)[:160]))
        page.goto(uri)
        elapsed = exercise(page)
        assert not errors, errors
        print(json.dumps(dict(chrome=browser.version, offline=True, timeout_seconds=elapsed,
                              errors=errors, original_sha256=STUDENT_HASH)))
        browser.close()


if __name__ == "__main__":
    main()
