"""Test the installed standard portal's readiness UI, not a fixture or the source checkout.

A pinned operator ZIP is unpacked into a private, throw-away install. Chrome
sees only loopback HTTPS. MFA and backup contents never leave this test.
Do not run against an existing server or supply a deployment address.
"""
import argparse
from base64 import b64encode
from contextlib import contextmanager
from hashlib import sha256
from http.client import HTTPSConnection
from io import BytesIO
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import ssl
import subprocess
import sys
import time
from types import SimpleNamespace
from urllib.parse import urlsplit

from cryptography import x509
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from playwright.sync_api import expect, sync_playwright

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE), str(ROOT), str(ROOT / "src")]

from autograde.instructor_sessions import totp
from classroom_https import _ports
from institution_guard import check_ports, exclusive_rehearsal
from portal_station_rotation import _issue, _reload, _processes
from scripts.faculty_live import IMAGE
from scripts.portal_installer.prepare import verified_server
from test_institution_outage import _loopback
from test_python_institution_install import _check_release, _init_account, _proxy


WORK = ROOT / "build/installed48"
OPS = "/instructor/operations"
RUN = OPS + "/readiness"
STATUS = RUN + "/status"
IDS = ["next", "external", "portal", "workers", "backup", "validation", "exports"]
MENU = ["담당 수업", "교과목·분반 관리", "서버·실습실 운영"]


@contextmanager
def _scratch():
    # The supervisor's private socket path must fit in 100 bytes on macOS.
    folder = WORK / secrets.token_hex(2)
    if len(os.fsencode(folder / "s/run/control.sock")) > 100:
        raise ValueError("Use a shorter checkout path for this isolated test")
    folder.mkdir(mode=0o700)
    try:
        yield folder
    finally:
        shutil.rmtree(folder)


def _unpack(args, stage):
    if not args.operator.is_file() or args.operator.stat().st_size > 16 << 20:
        raise ValueError("Expected a standard trial operator ZIP")
    data = args.operator.read_bytes()
    if sha256(data).hexdigest() != args.operator_sha256:
        raise ValueError("Operator ZIP pin mismatch")
    files = verified_server(BytesIO(data), "standard", args.server_sha256)
    operator = stage / "Autograde-Portal-standard.zip"
    operator.write_bytes(data)
    subprocess.run([sys.executable, "-ISB", operator.name, "--prepare", "portal-standard"],
                   cwd=stage, capture_output=True, timeout=30, check=True)
    folder = stage / "portal-standard/Autograde-Institution-Python"
    assert {p.relative_to(folder).as_posix(): p.read_bytes()
            for p in folder.rglob("*") if p.is_file()} == files
    return folder / "source"


def _offline(stage, cache):
    env = {key: os.environ[key] for key in ("PATH", "LANG", "LC_ALL", "USER", "HOME") if key in os.environ}
    def docker(*args):
        return subprocess.check_output(["docker", *args], env=env, text=True, timeout=10).strip()

    context = docker("context", "show")
    assert re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", context)
    assert docker("context", "inspect", context, "--format", "{{.Endpoints.docker.Host}}").startswith("unix:///")
    assert docker("image", "inspect", IMAGE, "--format", "{{.Os}}/{{.Architecture}}") == "linux/arm64"
    shutil.copytree(cache / "npm/_cacache", stage / "npm/_cacache")
    env.update(SSL_CERT_FILE=str(stage / "ca.pem"), DOCKER_CONTEXT=context, PIP_CONFIG_FILE=os.devnull,
               PIP_NO_INDEX="1", PIP_DISABLE_PIP_VERSION_CHECK="1", PIP_NO_CACHE_DIR="1",
               PIP_FIND_LINKS=(cache / "wheels").as_uri(), npm_config_cache=str(stage / "npm"),
               npm_config_offline="true", NEXT_TELEMETRY_DISABLED="1", npm_config_userconfig=os.devnull,
               PYTHONDONTWRITEBYTECODE="1", TMPDIR=str(stage))
    return env


@contextmanager
def _started(run):
    check_ports()
    started = run("start")
    try:
        assert started["running"] and all(started["checks"].values())
        yield
    finally:
        assert run("stop")["portal_shutdown"] == "clean"
        assert not run("status")["running"]
        check_ports()


def _status(page, origin, code=200):
    # Use the browser's cookies and forbid redirects, including before MFA.
    result = page.evaluate("""async url => {
        const r = await fetch(url, {redirect: 'error', cache: 'no-store'});
        return [r.status, r.headers.get('Cache-Control'), await r.json()];
    }""", origin + STATUS)
    assert result[0] == code and "no-store" in result[1].lower()
    if code != 200:
        assert "checks" not in result[2]
        return
    return result[2]


def _login(page, origin, password, enrolled):
    assert page.goto(origin + "/instructor/login").ok
    _status(page, origin, 401)
    try:
        login = page.locator('form[action="/instructor/login"]')
        login.locator("[name=username]").fill("owner")
        login.locator("[name=password]").fill(password)
        if enrolled:
            seed, used = enrolled
            wait = (used + 1) * 30 - time.time()
            assert wait <= 31
            if wait > 0:
                time.sleep(wait + .2)
            login.locator("[name=factor]").fill(totp(seed, int(time.time()) // 30))
        login.locator("button").click()
        if not enrolled:
            page.wait_for_url(origin + "/instructor/account")
            _status(page, origin, 403)
            page.locator('form[action="/instructor/account/mfa"] button').click()
            seed = page.locator("code").filter(has_text=re.compile("^[A-Z2-7]{32}$")).inner_text()
            confirm = page.locator('form[action="/instructor/account/mfa/confirm"]')
            used = int(time.time()) // 30
            confirm.locator("[name=factor]").fill(totp(seed, used))
            confirm.locator("button").click()
            assert len(page.locator("pre").inner_text().strip().splitlines()) == 8
            page.get_by_role("link", name="수업 관리로 이동", exact=True).click()
        page.wait_for_url(origin + "/instructor")
    except Exception:
        raise RuntimeError("MFA sign-in failed" if enrolled else "MFA enrollment failed") from None
    menu = page.locator("header .ag-primary a")
    expect(menu).to_have_text(MENU)
    menu.last.click()
    page.wait_for_url(origin + OPS)
    expect(menu).to_have_text(MENU)
    expect(menu.last).to_have_attribute("aria-current", "page")
    assert _status(page, origin)["state"] == "not_checked"
    return seed, used


def _capture(page, panel, dest, theme, width):
    page.emulate_media(color_scheme=theme)
    page.set_viewport_size(dict(width=width, height=3900))
    page.evaluate("window.scrollTo(0, 0)")
    assert panel.evaluate("""el => {
        const box = el.getBoundingClientRect();
        return box.left >= -1 && box.right <= innerWidth+1 && box.bottom <= innerHeight &&
          document.documentElement.scrollWidth <= innerWidth+1 &&
          Array.from(el.querySelectorAll('article,summary,p,a,button,ol,ul,li,span,form')).every(node =>
            !node.clientWidth || node.scrollWidth <= node.clientWidth + 1);
    }"""), (width, theme)
    panel.screenshot(path=dest, animations="disabled")
    page.set_viewport_size(dict(width=1366, height=920))
    page.emulate_media(color_scheme="light")


def _check(page, origin, phase, dest):
    panel = page.locator("[data-readiness-panel]")
    submit = panel.locator("[data-readiness-submit]")
    expected = {"new": {"backup": "warning"}, "app_404": {"portal": "error"}, "restored": {}}[phase]
    target = "attention" if expected else "ready"
    before = panel.get_attribute("data-readiness-checked-at")
    expect(submit).to_be_enabled(timeout=40_000)
    if phase == "restored":
        panel.get_by_role("checkbox", name="Python 3.12 예제 채점 포함").check()
    with page.expect_response(origin + RUN) as reply:
        submit.click()
    assert reply.value.status == 303 and reply.value.request.method == "POST"
    page.wait_for_url(origin + OPS + "#classroom-readiness")
    expect(panel).to_have_attribute("data-readiness-current", "true", timeout=58_000)
    snapshot = _status(page, origin)
    assert snapshot["checked_at"] and snapshot["checked_at"] != before
    checks = {c["id"]: c for c in snapshot["checks"]}
    states = {key: c["state"] for key, c in checks.items()}
    assert states == dict(dict.fromkeys(IDS, "ok"), **expected), (phase, states)
    assert snapshot["state"] == target == panel.get_attribute("data-readiness-state")
    assert panel.locator("article").evaluate_all("xs => xs.map(x => x.dataset.readinessCard)") == IDS
    for key, item in checks.items():
        card = panel.locator(f'[data-readiness-card="{key}"]')
        expect(card).to_have_attribute("data-readiness-state", states[key])
        expect(card.locator("[data-readiness-summary]")).to_have_text(item["summary"])
    assert sum("HTTP 200" in d for d in checks["external"]["details"]) == 4
    portal = checks["portal"]
    assert len(portal["details"]) == 6
    if phase == "app_404":
        assert "/app · 경로 없음 (404)" in portal["details"][0]
        panel.locator('[data-readiness-jump="portal"]').press("Enter")
        issue = panel.locator("#readiness-portal")
        expect(issue.locator("summary")).to_be_focused()
        expect(issue.locator("[data-readiness-actions]")).to_contain_text("Nginx")
        expect(issue.locator("[data-readiness-details]")).to_contain_text("404")
        _capture(page, panel, dest / "app-404.png", "light", 1366)
        _capture(page, panel, dest / "app-404-mobile.png", "dark", 375)
    else:
        assert all(row.endswith("· 정상") for row in portal["details"])
        if phase == "new":
            panel.locator('[data-readiness-jump="backup"]').press("Enter")
            expect(panel.locator("#readiness-backup summary")).to_be_focused()
            _capture(page, panel, dest / "before-backup.png", "light", 1366)
        elif phase == "restored":
            expect(panel.locator("[data-readiness-issues]")).to_be_hidden()
            assert "정답 100점, 오답 0점" in checks["validation"]["summary"]
            _capture(page, panel, dest / "ready.png", "light", 1366)
    print("Verified", phase, target, file=sys.stderr, flush=True)
    return dict(state=target, checks=states, external_http_200=4, portal_details=portal["details"])


def _http(web, status):
    deadline = time.monotonic() + 10
    port = urlsplit(web.public_base_url).port
    while time.monotonic() < deadline:
        connection = HTTPSConnection("127.0.0.1", port, context=web.demo_tls_context, timeout=4)
        try:
            connection.request("GET", "/app")
            if connection.getresponse().status == status:
                return
        finally:
            connection.close()
        time.sleep(.1)
    raise RuntimeError("Nginx did not switch /app")


@contextmanager
def _with_outage(stage, root, web):
    """Reload only the private proxy. Keep the same worker pool and administrator session."""
    assert stage.parent == WORK and root == stage / "s"
    pids = _processes(root)
    conf = (root / "config/nginx.conf").read_text()
    assert re.findall(r'^pid "([^"]+)";', conf, flags=re.M) == [str(root / "run/nginx.pid")]
    locations = root / "config/nginx-next.locations.conf"
    baseline = locations.read_text()
    assert baseline.count("location = /app {") == 1
    try:
        locations.write_text(baseline.replace("location = /app {", "location = /app {\n    return 404;"))
        _reload(root)
        _http(web, 404)
        yield
    finally:
        locations.write_text(baseline)
        _reload(root)
        _http(web, 200)
        assert _processes(root) == pids


def _admin_test(run, stage, root, env, web, ports, password, dest):
    leaf = x509.load_pem_x509_certificate((stage / "leaf.pem").read_bytes())
    public = leaf.public_key().public_bytes(Encoding.DER, PublicFormat.SubjectPublicKeyInfo)
    key = b64encode(sha256(public).digest()).decode("ascii")
    origin = web.public_base_url
    config = _loopback(root, ports)
    results, errors, submissions = {}, [], []
    enrolled = None
    def local(route):
        request = route.request
        if not request.url.startswith(origin + "/"):
            errors.append("Non-loopback request")
            return route.abort()
        if request.url == origin + RUN and request.method == "POST":
            submissions.append(True)
        route.continue_()

    with sync_playwright() as pw, pw.chromium.launch(channel="chrome", chromium_sandbox=True,
            args=["--ignore-certificate-errors-spki-list=" + key]) as browser:
        for turn in ("new", "after_backup"):
            if turn == "after_backup":
                backup = stage / "backup"
                backup.mkdir(mode=0o700)
                saved = run("backup", "--destination", backup)
                assert saved["backup"] == "completed"
                assert sha256(Path(saved["archive"]).read_bytes()).hexdigest() == saved["sha256"]
                print("Backup completed and checked", file=sys.stderr, flush=True)
            with _started(run), _proxy(root, config, env, web), browser.new_context(
                    locale="ko-KR", service_workers="block", viewport=dict(width=1366, height=920)) as context:
                context.on("weberror", lambda _: errors.append("Chrome script error"))
                context.route("**/*", local)
                page = context.new_page()
                page.set_default_timeout(10_000)
                enrolled = _login(page, origin, password, enrolled)
                if turn == "new":
                    results[turn] = _check(page, origin, turn, dest)
                else:
                    with _with_outage(stage, root, web):
                        results["app_404"] = _check(page, origin, "app_404", dest)
                    _http(web, 200)
                    results["restored"] = _check(page, origin, "restored", dest)
                assert not errors, errors
        assert len(submissions) == 3
        return dict(scenarios=results, chrome=browser.version, mfa_enrolled=True, totp_after_restart=True,
                    anonymous_status=401, enrollment_status=403, backup_verified=True, clean_stops=2,
                    readiness_posts=len(submissions), result_to_action_keyboard=True,
                    isolated_python_scores=[100, 0], viewport_widths=[1366, 375])


def exercise(stage, args):
    source = _unpack(args, stage)
    _issue(stage)
    env = _offline(stage, args.offline)
    tls = ssl.create_default_context(cafile=str(stage / "ca.pem"))
    ports = _ports(2)
    web = SimpleNamespace(public_base_url=f"https://127.0.0.1:{ports[0]}", demo_tls_context=tls)
    root, profile = stage / "s", stage / "profile.json"
    settings = json.loads((source / "config/deployment/institution-macos.example.json").read_bytes())
    settings.update(install_dir=str(root), tls_certificate=str(stage / "leaf.pem"), tls_key=str(stage / "leaf.key"),
                    runner_image=IMAGE, web_url=web.public_base_url, api_url=f"https://127.0.0.1:{ports[1]}",
                    allowed_cidrs=["127.0.0.1/32"], google_client_enabled=False)
    profile.write_text(json.dumps(settings))
    cmd = [sys.executable, "-ESB", source / "scripts/deploy/deploy.py"]

    def run(action, *extra):
        child = subprocess.run([*cmd, action, "--profile", profile, *extra], cwd=source, env=env,
                               capture_output=True, timeout=550)
        if child.returncode:
            raise RuntimeError(f"Disposable trial failed during {action}")
        response = json.loads(child.stdout.splitlines()[-1])
        assert response["ok"]
        return response["result"]

    assert not run("plan")["will_change"] and not root.exists()
    assert run("install")["status"] == "installed"
    manifest = json.loads((source / ".autograde-source-manifest.json").read_bytes())
    release = settings["installation_id"] + "-" + sha256(json.dumps(manifest, sort_keys=True).encode()).hexdigest()[:16]
    _check_release(root, source, release, env)
    print("Installed and verified package", file=sys.stderr, flush=True)
    profile = root / "deployment.json"
    password = secrets.token_urlsafe(28)
    _init_account([*cmd, "init-admin", "--profile", profile, "--username", "owner", "--name", "수업 관리자"],
                  env, password)
    checks = _admin_test(run, stage, root, env, web, ports, password, args.output)
    wheel, = (source / "release").glob("*.whl")
    return dict(ok=True, edition="standard", operator_sha256=args.operator_sha256, server_sha256=args.server_sha256,
                installed_wheel_sha256=sha256(wheel.read_bytes()).hexdigest(), loopback=True, synthetic=True,
                platform="macos-arm64", production_approved=False, **checks)


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--operator", type=Path, required=True)
    parser.add_argument("--operator-sha256", required=True)
    parser.add_argument("--server-sha256", required=True)
    parser.add_argument("--offline", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if not __debug__ or sys.version_info[:2] != (3, 12) or os.geteuid() == 0 or sys.platform != "darwin":
        parser.error("Run Python 3.12 with assertions enabled as an unprivileged Mac user")
    if os.environ.get("DOCKER_HOST") or os.environ.get("DEBUG") or os.environ.get("PWDEBUG"):
        parser.error("Use the local engine and turn off Playwright debugging")
    for path in (args.operator, args.offline):
        if path != path.resolve(strict=True):
            parser.error("Use absolute paths without aliases")
    os.umask(0o077)
    WORK.mkdir(parents=True, exist_ok=True)
    if WORK != WORK.resolve(strict=True) or args.output.parent != WORK:
        parser.error("Use a new output directory under build/installed48")
    args.output.mkdir(mode=0o700)
    with exclusive_rehearsal(), _scratch() as stage:
        result = exercise(stage, args)
    (args.output / "check.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
