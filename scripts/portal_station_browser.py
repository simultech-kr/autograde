"""Anonymous, nonpersistent Chrome trial of the portal's actual sandbox contract."""
from __future__ import annotations

from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import stat
from urllib.parse import urlsplit
from zipfile import BadZipFile, ZipFile

from public_check_entry import origin

# A professor ZIP can contain private answers. Accept only the separately
# reviewed student handout. Never execute the HTML or load its lesson data.
LAB_PINS = frozenset({
    "b6a5767fc743a2de0afdf4012c780e472197bf9d246d57718300b5520b5c979f",
    "87acc332015485c058c44e7fa26310ff2551fcace6f25d2947973454598f6f6c",
})
CODES = frozenset({"ok", "not_checked", "wrong_lab", "missing_playwright", "chrome_start",
                   "chrome_portal", "chrome_login", "unexpected_network", "python_start",
                   "python_timeout", "python_result", "python_cleanup"})
_SCRIPT = r"""
  const signal = new AbortController().signal;
  const code = "n = int(input())\nprint((max(0, n - 30) + 9) // 10 * 500)";
  try {
    const rows = await runPublicExamples(runtime, code, ["30\n", "31\n", "41\n"], signal);
    if (rows.length !== 3 || !rows.every((r,i) =>
        !r.error && r.stdout.trim() === ["0","500","1000"][i])) return "python_result";
    return document.querySelector('iframe[src="/app/python-lab/frame"]') ? "python_cleanup" : "ok";
  } catch (e) {
    return e && String(e.message).includes("12초") ? "python_timeout" : "python_start";
  }
"""


def load_runtime(lab: Path):
    info = lab.lstat()
    if not stat.S_ISREG(info.st_mode) or not 0 < info.st_size <= 8 << 20:
        raise ValueError
    with lab.open("rb") as source:
        raw = source.read((8 << 20) + 1)
    if len(raw) != info.st_size or sha256(raw).hexdigest() not in LAB_PINS:
        raise ValueError
    with ZipFile(BytesIO(raw)) as archive:
        name = "Autograde-Python-Lab.html"
        if archive.namelist() != [name] or archive.getinfo(name).file_size > 20 << 20:
            raise ValueError
        page = archive.read(name)
    _, content = page.split(b'<script type="application/json" id="data">')
    settings = json.loads(content.split(b"</script>", 1)[0])
    return {key: settings[key] for key in ("version", "worker", "assets", "pyodide")}


def _same_site(url, portal):
    parsed = urlsplit(url)
    return parsed.scheme == "https" and origin("https://" + parsed.netloc).removesuffix(":443") == portal.removesuffix(":443")


def _exercise(browser, portal, runtime, runner):
    violation, frames = [], []
    context = browser.new_context(service_workers="block", accept_downloads=False, locale="ko-KR")
    try:
        def guard(route):
            request = route.request
            try:
                path = urlsplit(request.url).path
                if (request.method == "GET" and request.redirected_from is None and _same_site(request.url, portal)
                        and (path in {"/app/student", "/app/python-lab/frame", "/student/api/bootstrap", "/favicon.ico"}
                             or path.startswith("/app/_next/static/"))):
                    if path == "/app/python-lab/frame":
                        frames.append(True)
                    return route.continue_()
            except ValueError:
                pass
            violation.append(True)
            route.abort()
        context.route("**/*", guard)
        page = context.new_page()
        page.set_default_timeout(10_000)
        landing = page.goto(portal + "/app/student", wait_until="domcontentloaded", timeout=15_000)
        if not landing or landing.status != 200 or not _same_site(page.url, portal):
            return "chrome_portal"
        try:
            page.locator("form input[name=student_key]").first.wait_for(state="visible")
        except Exception:
            return "unexpected_network" if violation else "chrome_login"
        if violation:
            return "unexpected_network"
        # The only input is the public runtime. Use the actual shipped runner
        # and the HTTPS frame, so Chrome enforces the deployed page policies.
        # A second browser-side timer also covers failure before worker setup.
        expression = ("async runtime => { " + runner + "\n"
                      "return Promise.race([(async () => {" + _SCRIPT + "})(),"
                      "new Promise(resolve => setTimeout(()=>resolve('python_timeout'), 16000))]); }")
        outcome = page.evaluate(expression, runtime)
        if violation:
            return "unexpected_network"
        if outcome == "ok" and len(frames) != 1:
            return "python_start"
        return outcome if isinstance(outcome, str) and outcome in CODES else "python_result"
    finally:
        context.close()


def check(portal: str, lab: Path):
    try:
        runtime = load_runtime(lab)
    except (OSError, KeyError, BadZipFile, ValueError):
        return "wrong_lab"
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        return "missing_playwright"
    from station_runner import PROGRAM
    try:
        with sync_playwright() as p, p.chromium.launch(channel="chrome") as browser:
            try:
                return _exercise(browser, portal, runtime, PROGRAM)
            except Exception:
                return "chrome_portal"
    except Exception:
        return "chrome_start"
