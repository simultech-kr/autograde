"""Offline production Next.js and Nginx test with two verified release source profiles.

Run from the repository on the prepared Apple Silicon host with
.cache/asgi-acceptance/bin/python -IB tests/isolated/check_portal_health_live.py --media ../output
"""
from argparse import ArgumentParser
from contextlib import contextmanager
from hashlib import sha256
from http.client import HTTPConnection, HTTPSConnection, HTTPException
import json
import os
from pathlib import Path
import platform
import re
import runpy
import shutil
import signal
import subprocess
import sys
from tempfile import TemporaryDirectory
import time

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE), str(ROOT)]
from classroom_https import LOOPBACK, RUNTIME_DIRECTORIES, _certificate, _ports
from scripts.deploy.deployment_config import _render_nginx
from scripts.portal_health.engine import inspect_portal
from scripts.qa_files import _cli_path, _read

MANIFESTS = {
    "3405e7cc80d5": "6bcb22045a5da2e3e146004898ab7008cfcc9debf0c29e4f9e4e382a5b6129f7",
    "e0d6c0c18db4": "cdd2a5ac4ef4ce0916516e547c2f06a9cc413fc56433269b3a0fa99ee53e1604",
}
NODE_HOME = ROOT / ".cache/node-v26.13.0-darwin-arm64"
NODE = NODE_HOME / "bin/node"
NPM = NODE_HOME / "lib/node_modules/npm/bin/npm-cli.js"
PROXY = ROOT / "build/python-class-demo/test-native-nginx-1.31.10"
NGINX = PROXY / "commands/nginx"
TOOLS = {
    NODE: "533bd644c5ae0e0ea3a80e433aad16b817447ccba1e1eea701875eac80cb75d4",
    NPM: "8e5f6f3429f8cdbe693cdc29904e9d5a7b127a494bd15c804bd54c7403bfcbe7",
    NGINX: "81fb06677206dd4b1e92573b434d59040e73df4fa95eee8d40d72fe1677a31f6",
    PROXY / "nginx/1.31.10/bin/nginx": "29550b7e555bbb26b5a3cac774bb1a85b097eefc3ede94efcbfa013f5463a63c",
}
NEXT = "node_modules/next/dist/bin/next"
GOOD = {"health": "ok", "instructor": "ok", "student": "ok"}
CASES = {
    "healthy": "ok", "js_missing": "js_http_404", "css_missing": "css_http_404",
    "student_redirect": "http_302", "js_stale": "js_mismatch", "css_stale": "css_mismatch",
    "repaired": "ok",
}


def sources(media):
    inventories = []
    for edition, pin in MANIFESTS.items():
        path = media / ("Autograde-Portal-Review-" + edition) / "candidate/source/inputs.json"
        raw = _read(path, 2 << 20)
        assert sha256(raw).hexdigest() == pin, "release manifest"
        inputs = json.loads(raw)["inputs"]["installation"]
        inventories.append({key: value for key, value in inputs.items()
                            if key.startswith(("web/", "config/nginx", "scripts/deploy/web_vendor/"))
                            or key in ("scripts/next_semver_rebuild.py", "scripts/deploy/deployment_config.py",
                                       "src/autograde/maintenance_notice.js", "src/autograde/instructor_seat.js",
                                       "src/autograde/web_tokens.css")})
    assert inventories[0] == inventories[1] and len(inventories[0]) == 153
    assert sum(name.startswith("web/") for name in inventories[0]) == 142
    payload = {name: _read(ROOT / name, 2 << 20) for name in inventories[0]}
    assert {name: sha256(raw).hexdigest() for name, raw in payload.items()} == inventories[0]
    for binary, pin in TOOLS.items():
        assert binary.resolve(strict=True) == binary and binary.is_file()
        with binary.open("rb") as stream:
            digest = sha256()
            for block in iter(lambda: stream.read(1 << 20), b""):
                digest.update(block)
            assert digest.hexdigest() == pin, "host tool"
    return payload


@contextmanager
def child(args, cwd, env):
    proc = subprocess.Popen(args, cwd=cwd, env=env, start_new_session=True,
                            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        yield proc
    finally:
        if proc.poll() is None:
            for sig in (signal.SIGTERM, signal.SIGKILL):
                try:
                    os.killpg(proc.pid, sig)
                    proc.wait(timeout=10)
                    break
                except ProcessLookupError:
                    proc.wait(timeout=10)
                    break
                except subprocess.TimeoutExpired:
                    continue
            assert proc.poll() is not None


def prepare(root, payload, env):
    for name, body in payload.items():
        target = root / name
        target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        target.write_bytes(body)
    cache = ROOT / "build/python-professor-check/roll19/airgap/standard/npm/_cacache"
    shutil.copytree(cache, root / "npm/_cacache")
    web = root / "web"
    with child([NODE, NPM, "ci", "--include=dev", "--ignore-scripts", "--offline",
                "--no-audit", "--no-fund", "--cache", root / "npm"], web, env) as proc:
        assert proc.wait(timeout=180) == 0, "offline npm ci"
    patch = runpy.run_path(str(root / "scripts/next_semver_rebuild.py"))["apply"]
    vendor = root / "scripts/deploy/web_vendor"
    assert patch(web, vendor) == "applied"
    assert json.loads((web / "node_modules/next/package.json").read_bytes())["version"] == "16.4.6"
    with child([NODE, NEXT, "build", "--webpack"], web, env) as proc:
        assert proc.wait(timeout=360) == 0, "production web build"
    assert patch(web, vendor, verify=True) == "verified" and (web / ".next/BUILD_ID").is_file()


def settings(root, ports):
    front, api, node, python, ide = ports
    for name in RUNTIME_DIRECTORIES:
        (root / name).mkdir(parents=True, mode=0o700, exist_ok=True)
    profile = dict(web_url=f"https://{LOOPBACK}:{front}", api_url=f"https://{LOOPBACK}:{api}",
                   tls_certificate=str(root / "leaf.pem"), tls_key=str(root / "leaf.key"),
                   allowed_cidrs=[LOOPBACK + "/32"])
    main, locations = _render_nginx(profile, root, root)
    main = re.sub(r"^user [^\n]+;\n", "", main, flags=re.MULTILINE)
    for port in (front, api):
        main = main.replace(f"listen {port} ssl;", f"listen {LOOPBACK}:{port} ssl;")
    for old, new in ((18082, node), (18081, python), (18080, ide)):
        main, locations = [text.replace(f"{LOOPBACK}:{old}", f"{LOOPBACK}:{new}") for text in (main, locations)]
    both = main + "\n" + locations
    assert re.findall(r"(?m)^\s*listen\s+([^;]+);", both) == [f"{LOOPBACK}:{p} ssl" for p in (front, api)]
    assert set(re.findall(r"(?m)^\s*proxy_pass\s+([^;]+);", both)) == {f"http://{LOOPBACK}:{p}" for p in ports[2:]}
    config = root / "config/nginx.conf"
    config.write_text(main)
    return config, locations


def alter(original, scenario):
    if scenario in ("healthy", "repaired"):
        return original
    if scenario == "student_redirect":
        return "location = /app/student { return 302 /app; }\n" + original
    kind, fault = scenario.split("_")
    route = "location ^~ /app/_next/static/ {"
    assert original.count(route) == 1
    code = "404" if fault == "missing" else "200 '/* prior public build */'"
    rule = ("\n    types { application/javascript js; text/css css; }\n"
            f"    if ($uri ~* [.]{kind}$) {{ return {code}; }}")
    return original.replace(route, route + rule)


def wait_ready(proc, port, tls=None):
    for _ in range(150):
        assert proc.poll() is None, "process exited before health"
        conn = (HTTPSConnection(LOOPBACK, port, context=tls, timeout=2) if tls is not None
                else HTTPConnection(LOOPBACK, port, timeout=2))
        try:
            conn.request("GET", "/app/healthz")
            response = conn.getresponse()
            if response.status == 200 and json.loads(response.read(65537))["ok"] is True:
                return
        except (OSError, HTTPException):
            pass
        finally:
            conn.close()
        time.sleep(.1)
    raise RuntimeError("no local health response")


def exercise(root, env, *, healthy=None):
    tls = _certificate(root)
    ports = _ports(5)
    front, _, node, *_ = ports
    internal, public = f"http://{LOOPBACK}:{node}", f"https://{LOOPBACK}:{front}"
    config, good = settings(root, ports)
    locations = root / "config/nginx-next.locations.conf"
    web = root / "web"
    proxy_cmd = [NGINX, "-p", str(root) + "/", "-c", config, "-g", "daemon off; master_process off;"]
    checked = {}
    witnesses = set()

    def installed(path):
        assert path.startswith("/app/_next/static/")
        file = web / ".next" / path.removeprefix("/app/_next/")
        assert file.resolve(strict=True).is_relative_to(web / ".next/static")
        witnesses.add(path)
        return sha256(file.read_bytes()).hexdigest()

    with child([NODE, NEXT, "start", "-H", LOOPBACK, "-p", str(node)], web, env) as app:
        wait_ready(app, node)
        for name, expected in CASES.items():
            locations.write_text(alter(good, name))
            with child(proxy_cmd, root, env) as proxy:
                wait_ready(proxy, front, tls)
                result = inspect_portal(internal, public, tls_context=tls,
                                        installed_digest=installed if name == "repaired" else None)
                assert proxy.poll() is None and app.poll() is None
                ok = expected == "ok"
                delivered = dict(GOOD, student=expected,
                                 instructor="ok" if name == "student_redirect" else expected)
                assert result["ok"] is ok and result["code"] == ("ok" if ok else "https"), (name, result["code"])
                assert result["rounds"] == dict(before=GOOD, https=delivered, after=GOOD), (name, result["rounds"])
                checked[name] = result["rounds"]["https"]
                if name == "healthy" and healthy is not None:
                    healthy(web, internal, public, tls)
    assert good == locations.read_text() and {Path(p).suffix for p in witnesses} == {".js", ".css"}
    return dict(cases=checked, restored_assets_checked=len(witnesses), internal_before_after_ok=True)


def check(media, *, healthy=None):
    payload = sources(media)
    before = sha256((ROOT / "scripts/portal_health/engine.py").read_bytes()).hexdigest()
    with TemporaryDirectory(dir="/private/tmp", prefix="ag-portal-health-") as name:
        root = Path(name).resolve(strict=True)
        env = dict(PATH=f"{NODE.parent}:/usr/bin:/bin:/usr/sbin:/sbin", LANG="C.UTF-8", HOME=str(root),
                   TMPDIR=str(root) + "/", NEXT_TELEMETRY_DISABLED="1", NODE_ENV="production", CI="1")
        prepare(root, payload, env)
        results = exercise(root, env, healthy=healthy)
    assert not os.path.lexists(root) and payload == sources(media)
    assert before == sha256((ROOT / "scripts/portal_health/engine.py").read_bytes()).hexdigest()
    return dict(passed=True, release_manifests=MANIFESTS, identical_web_inputs=142, identical_nginx_templates=2,
                shared_web_sources=3,
                engine_sha256=before, node="26.13.0", nginx="1.31.10", next="16.4.6", semver_rebuilt=True,
                platform="darwin-arm64", production_approved=False, physical_ubuntu=False, loopback_only=True,
                temporary_removed=True, **results)


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--media", required=True, type=_cli_path)
    if not (__debug__ and sys.flags.isolated and sys.flags.dont_write_bytecode and sys.platform == "darwin"
            and platform.machine() == "arm64" and os.getuid() == os.geteuid() != 0):
        cli.error("Use the prepared Apple Silicon Mac with Python -IB as a regular user.")
    os.umask(0o077)
    for sig in (signal.SIGTERM, signal.SIGHUP):
        signal.signal(sig, signal.default_int_handler)
    print(json.dumps(check(cli.parse_args().media), sort_keys=True, indent=2))
