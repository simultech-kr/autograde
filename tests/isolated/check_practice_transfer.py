"""Exercise the actual student ZIP reader over broken loopback HTTP responses in Chrome."""
from contextlib import contextmanager
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from io import BytesIO
import json
import os
from pathlib import Path
import subprocess
import sys
from threading import Event, Thread
from time import monotonic
from zipfile import ZipFile, ZipInfo

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.qa_files import _read

MODULES = ("features/student/workbench.ts", "features/student/model.ts", "features/student/client.ts",
           "lib/portalTime.ts", "lib/courseLabel.ts")
STRIP = """
import { stripTypeScriptTypes } from 'node:module';
import { readFileSync } from 'node:fs';
const sources = JSON.parse(readFileSync(0, 'utf8'));
console.log(JSON.stringify({version:process.version, modules:sources.map(s=>stripTypeScriptTypes(s))}));
"""
# The function receives no injected fetcher. Chrome owns the HTTP request, stream and AbortSignal.
LOAD = """async () => {
    const {fetchPracticeZip} = await import('/features/student/workbench.ts');
    const {StudentApiError} = await import('/features/student/client.ts');
    const {StudentContractError} = await import('/features/student/model.ts');
    window.start = (name) => {
        const controller = new AbortController();
        window.cancelRead = () => controller.abort();
        if (name === 'cancel_before') controller.abort();
        window.transfer = fetchPracticeZip('synthetic', name, 'fixture + &', controller.signal).then(
            async blob => {
                const digest = await crypto.subtle.digest('SHA-256', await blob.arrayBuffer());
                const hex = Array.from(new Uint8Array(digest), x => x.toString(16).padStart(2,'0')).join('');
                return {type:blob.type, bytes:blob.size, sha256:hex};
            },
            error => {
                if (error instanceof StudentApiError) return {code:error.code,status:error.status};
                if (error instanceof StudentContractError) return {code:'contract'};
                if (error === controller.signal.reason && controller.signal.aborted) return {code:'aborted'};
                if (error instanceof TypeError) return {code:'network'};
                return {code:'unexpected'};
            }
        );
    };
}"""


def _source():
    return [_read(ROOT / "web/src" / name, 512 << 10) for name in MODULES]


def _modules(sources):
    result = subprocess.run(["node", "--no-warnings", "--input-type=module", "-e", STRIP],
                            env={"PATH": os.environ["PATH"]}, check=True, timeout=20, capture_output=True,
                            input=json.dumps([v.decode() for v in sources]).encode())
    output = json.loads(result.stdout)
    assert not result.stderr
    return output["version"], {"/" + name: text.encode() for name, text in
                               zip(MODULES, output["modules"], strict=True)}


def _zip(label):
    stream = BytesIO()
    with ZipFile(stream, "w") as archive:
        archive.writestr(ZipInfo("main.py"), b"# " + label * 65536 + b"\nprint('example')\n")
    return stream.getvalue()


FINAL, FIRST = _zip(b"B"), _zip(b"A")
SIZE = 16384
OK = dict(type="application/zip", bytes=len(FINAL), sha256=sha256(FINAL).hexdigest())
DENIED = dict(code="practice_download_failed", status=403)
CASES = {
    "complete": (["full"], OK),
    "restart": (["cut", "full"], OK),
    "interrupted": (["cut", "cut"], dict(code="practice_download_interrupted", status=0)),
    "forbidden": (["deny"], DENIED),
    "changed_permission": (["cut", "deny"], DENIED),
    "cancel_before": ([], dict(code="aborted")),
    "cancel_body": (["cancel"], dict(code="aborted")),
    "cancel_retry": (["cut", "cancel"], dict(code="aborted")),
    "no_headers": (["close"], dict(code="network")),
    "wrong_type": (["html"], dict(code="contract")),
    "invalid_zip": (["broken"], dict(code="contract")),
}
PATHS = {"/student/api/course/synthetic/assignments/" + name + "/practice.zip": name for name in CASES}


@contextmanager
def _server(modules, seen, gates, errors):
    class Fixture(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def respond(self, mime, body, *, code=200, size=None):
            self.send_response(code)
            self.send_header("Content-Type", mime)
            self.send_header("Content-Length", str(size if size is not None else len(body)))
            self.send_header("Connection", "close")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Security-Policy",
                             "default-src 'none'; connect-src 'self'; script-src 'self'; img-src data:")
            self.end_headers()
            self.wfile.write(body)
            self.wfile.flush()

        def do_GET(self):
            assert self.headers["Host"] == host
            if self.path == "/":
                self.respond("text/html", b'<!doctype html><link rel="icon" href="data:,">')
            else:
                self.respond("text/javascript", modules[self.path])

        def do_POST(self):
            assert self.headers["Host"] == host and self.headers["Origin"] == "http://" + host
            assert not self.headers.get("Cookie") and not self.headers.get("Authorization")
            assert self.headers.get_content_type() == "application/x-www-form-urlencoded"
            expected = b"csrf=fixture+%2B+%26"
            assert int(self.headers["Content-Length"]) == len(expected)
            assert self.rfile.read(len(expected)) == expected
            name = PATHS[self.path]
            index = len(seen[name])
            mode = CASES[name][0][index]
            seen[name].append(mode)
            if mode == "close":
                self.close_connection = True
            elif mode == "deny":
                self.respond("application/json", b'{"ok":false}', code=403)
            elif mode in ("cut", "cancel"):
                # The prefix differs from the retry. Wait for Chrome to see these bytes
                # before closing the socket early, so the fetch itself has resolved.
                self.respond("application/zip", FIRST[:SIZE], size=len(FIRST))
                assert gates[name, index].wait(10)
            elif mode == "html":
                self.respond("text/html", b"<html></html>")
            elif mode == "broken":
                self.respond("application/zip", FINAL[:-22] + bytes(22))
            else:
                assert mode == "full"
                self.respond("application/zip", FINAL)

    class Loopback(ThreadingHTTPServer):
        def handle_error(self, request, client_address):
            errors.append("fixture")

    with Loopback(("127.0.0.1", 0), Fixture) as server:
        host = "127.0.0.1:" + str(server.server_port)
        thread = Thread(target=server.serve_forever, kwargs={"poll_interval": .05}, daemon=True)
        thread.start()
        try:
            yield "http://" + host
        finally:
            for gate in gates.values():
                gate.set()
            server.shutdown()
            thread.join(3)
            assert not thread.is_alive()


def _exercise(page, context, origin, modules, seen, gates, errors):
    allowed = {origin + p: "GET" for p in ("/", *modules)}
    allowed.update({origin + p: "POST" for p in PATHS})
    requests = []

    def restrict(route):
        if allowed.get(route.request.url) != route.request.method:
            errors.append("unexpected request")
            return route.abort()
        requests.append(route.request.url)
        route.continue_()

    context.route("**/*", restrict)
    page.on("pageerror", lambda error: errors.append("script"))
    assert page.goto(origin + "/").ok
    page.evaluate(LOAD)
    assert set(requests) == {url for url in allowed if allowed[url] == "GET"}
    cdp = context.new_cdp_session(page)
    cdp.send("Network.enable")
    sizes = {}
    cdp.on("Network.dataReceived", lambda event: sizes.update({
        event["requestId"]: sizes.get(event["requestId"], 0) + event["dataLength"]}))
    for path, name in PATHS.items():
        sequence, expected = CASES[name]
        before = len(requests)
        sizes.clear()
        page.evaluate("name => window.start(name)", name)
        for index, mode in enumerate(sequence):
            if mode not in ("cut", "cancel"):
                continue
            deadline = monotonic() + 5
            while list(sizes.values()).count(SIZE) < index + 1:
                assert not errors and monotonic() < deadline, (name, index, "partial body")
                page.wait_for_timeout(10)
            if mode == "cancel":
                page.evaluate("() => window.cancelRead()")
            gates[name, index].set()
        result = page.evaluate("""() => Promise.race([window.transfer,
             new Promise(resolve => setTimeout(() => resolve({code:'timeout'}), 5000))])""")
        assert result == expected, (name, "unexpected outcome")
        assert requests[before:] == [origin + path] * len(sequence)
        assert seen[name] == sequence and not errors, name
    assert not context.cookies() and len(context.pages) == 1


def run():
    sources = _source()
    node, modules = _modules(sources)
    assert FINAL[:SIZE] != FIRST[:SIZE] and len(FINAL) == len(FIRST) > SIZE
    seen, errors = {name: [] for name in CASES}, []
    gates = {(name, index): Event() for name, (modes, _) in CASES.items()
             for index, mode in enumerate(modes) if mode in ("cut", "cancel")}
    with _server(modules, seen, gates, errors) as origin, sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="chrome", args=[
            "--disable-background-networking", "--disable-component-update", "--no-proxy-server",
            "--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1"])
        try:
            version = browser.version
            context = browser.new_context(service_workers="block", accept_downloads=False)
            _exercise(context.new_page(), context, origin, modules, seen, gates, errors)
            context.close()
        finally:
            browser.close()
    assert not errors and _source() == sources
    return dict(passed=True, production_approved=False, external_requests=0, loopback=True, chrome=version,
                node=node, source_sha256={name: sha256(raw).hexdigest()
                                           for name, raw in zip(MODULES, sources, strict=True)},
                zip_sha256=OK["sha256"], zip_bytes=len(FINAL), partial_bytes=SIZE,
                scenarios={name: dict(requests=len(seen[name]), result=result.get("code", "complete"))
                           for name, (_, result) in CASES.items()})


if __name__ == "__main__":
    if not (__debug__ and sys.flags.isolated and sys.flags.dont_write_bytecode and len(sys.argv) == 1):
        raise SystemExit("Use python -IB tests/isolated/check_practice_transfer.py")
    print(json.dumps(run(), sort_keys=True))
