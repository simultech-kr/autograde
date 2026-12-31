"""Inspect two real Mac package trees and Next.js through a disposable HTTPS proxy.

Run .cache/asgi-acceptance/bin/python -IB tests/isolated/check_inspection_mac.py
--media ../output --tool /absolute/path/to/Inspect.pyz on the prepared Apple Silicon Mac.
Only the anonymous Python endpoints and installed-state metadata are synthetic.
"""
from argparse import ArgumentParser
from contextlib import ExitStack
from hashlib import sha256
from http.client import HTTPConnection, HTTPException
import json
import os
from pathlib import Path
import platform
import re
import secrets
import signal
import subprocess
import sys
from tempfile import TemporaryDirectory
import time
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE), str(ROOT)]
import check_installed_pack_mac as trial
from institution_guard import exclusive_rehearsal
from scripts.qa_files import _cli_path, _read

live = trial.live
HOST = live.LOOPBACK
PROOF = ROOT / "docs/testing/assets/grade194/mac.json"
PROOF_PIN = "502d3056fd065b1fa68293203d8db63ec24d9d132a34eef6edcf4d9df59d2a2c"

# Run from the reviewed installation's venv. No authorization, accounts,
# real login or deployment database. Only the documented anonymous GETs.
BACKEND = r"""
import json, sys, uvicorn
port = int(sys.argv[1])
api = sys.argv[2]
assert port in (18080, 18081)

async def app(scope, receive, send):
    path = scope["path"]
    headers = [(b"cache-control", b"no-store")]
    mime = b"application/json"
    status = 200
    if scope["method"] != "GET" or scope["query_string"]:
        status, data = 405, {}
    elif path == "/readyz":
        data = {"status": "ready"}
    elif port == 18080 and path == "/v1/healthz":
        data = {"status": "ok", "service": "autograde-ide-api", "contract_version": "1"}
    elif port == 18081 and path == "/student/api/bootstrap":
        data = dict(ok=True, result=dict(authenticated=False, student=None, courses=[],
                                         api_base_url=api, csrf="qa-placeholder"))
        headers.append((b"set-cookie", b"autograde_member_entry=qa-placeholder; Path=/student; "
                                       b"Max-Age=600; Secure; HttpOnly; SameSite=Lax"))
    elif port == 18081 and path == "/instructor/login":
        mime = b"text/html"
        data = (b'<form method="post" action="/instructor/login"><input name="csrf"><input name="username">'
                b'<input name="password"><input name="factor"></form>')
        headers.append((b"set-cookie", b"autograde_instructor_entry=qa-placeholder; Path=/instructor/login; "
                                       b"Max-Age=600; Secure; HttpOnly; SameSite=Strict"))
    else:
        status, data = 404, {}
    body = data if isinstance(data, bytes) else json.dumps(data).encode()
    headers.extend([(b"content-type", mime), (b"content-length", str(len(body)).encode())])
    await send(dict(type="http.response.start", status=status, headers=headers))
    await send(dict(type="http.response.body", body=body))

uvicorn.run(app, host="127.0.0.1", port=port, lifespan="off", access_log=False, proxy_headers=False,
            loop="asyncio", http="h11", ws="none")
"""


def _prepare(media, root, env):
    payload = live.sources(media)
    del payload["web/README.md"]
    manifests = {}
    for edition in trial.EDITIONS:
        room = root / edition
        room.mkdir(mode=0o700)
        manifests[edition] = trial.source(media, room, edition, payload)
    # The existing helpers use a local npm cache and hash-locked wheels.
    # The extra sandbox also denies external fallback during the Next build.
    child = live.child

    def offline(command, cwd, environment):
        return child(["/usr/bin/sandbox-exec", "-p", "(version 1) (allow default) (deny network*)", *command],
                     cwd, environment)

    with patch.object(live, "child", offline):
        live.prepare(root, payload, env)
        for edition in trial.EDITIONS:
            trial.offline(media, root, edition)
            trial.install_python(root / edition, env)
    return manifests


def _wait(proc, port):
    for _ in range(100):
        assert proc.poll() is None, "Uvicorn exited"
        conn = HTTPConnection(HOST, port, timeout=2)
        try:
            conn.request("GET", "/readyz")
            response = conn.getresponse()
            if response.status == 200 and json.loads(response.read(1024)) == {"status": "ready"}:
                return
        except (OSError, HTTPException):
            pass
        finally:
            conn.close()
        time.sleep(.1)
    raise RuntimeError("No local Uvicorn readiness response")


def _probe(tool, room, env, *, online=False, success=True, save=None, expect=None):
    edition = expect or room.name
    cmd = [sys.executable, "-ISB", tool, "--root", room, "--expect", edition]
    ticket = None
    if online:
        cmd.append("--online")
    if save:
        ticket = secrets.token_hex(16)
        cmd.extend(["--save", save, "--ticket", ticket])
        assert not os.path.lexists(save)
    with TemporaryDirectory(dir=room.parent) as tmp:
        proc = subprocess.run(cmd, env=env, cwd=tmp, stdin=subprocess.DEVNULL, capture_output=True, timeout=240)
        assert not os.listdir(tmp)
    if proc.returncode != int(not success) or proc.stderr:
        safe = json.loads(proc.stdout or b"{}")
        raise AssertionError((edition, online, proc.returncode, len(proc.stderr),
                              [safe.get(k) for k in ("installation", "packages", "portal", "internal", "https")]))
    row = json.loads(proc.stdout)
    assert proc.stdout == (json.dumps(row, sort_keys=True, separators=(",", ":")) + "\n").encode()
    assert row["schema"] == "autograde.inspection.v1" and row["release"] == trial.current.VERSION
    assert row["scope"] == ("live" if online else "local") and row["ticket"] == ticket
    assert row["ok"] is success and row["production_approved"] is False
    assert re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", row["checked_at"])
    assert not any(item in proc.stdout for item in (os.fsencode(room.parent), b"127.0.0.1", b"qa-placeholder",
                                                   b"Set-Cookie", b"autograde_member_entry", b"https://"))
    if not online:
        assert row["portal"] == row["routes"] == "not_checked" and row["internal"] is row["https"] is None
        assert row["rounds"] == {}
    if row["packages"] == "verified":
        assert (row["edition"], row["installation"], row["target"]) == (room.name, "verified", trial.TARGET)
        assert (row["present"], row["optional"], row["tools"], row["notices"]) == (
            trial.EDITIONS[room.name] + 67, 32, 1, 5)
    if save:
        names = {"report.json", "review.json"}
        if row["packages"] == "verified":
            names.add("installed.cdx.json")
        assert set(os.listdir(save)) == names and not save.stat().st_mode & 0o077
        assert all(not (save / name).stat().st_mode & 0o077 for name in names)
        assert _read(save / "report.json", 128 << 10) == proc.stdout
    return row


def _local(tool, room, env, proof):
    original = trial.snapshot(room)
    row = _probe(tool, room, env)
    assert row["packages"] == "verified"
    wrong = "google" if room.name == "standard" else "standard"
    row = _probe(tool, room, env, expect=wrong, success=False)
    assert row["installation"] == "edition" and row["packages"] == "not_checked"
    assert original == trial.snapshot(room)
    if room.name == "standard":
        file = room / "source/web/node_modules/client-only/index.js"
        assert file.resolve(strict=True) == file and file.stat().st_nlink == 1 and file.stat().st_size < 1 << 20
        content = file.read_bytes()  # client-only intentionally ships a zero-length entry point.
        folder = room.parent / "different"
        try:
            file.write_bytes(content + b"\n// disposable package test\n")
            row = _probe(tool, room, env, save=folder, success=False)
            assert (row["installation"], row["packages"]) == ("verified", "difference")
            review = json.loads(_read(folder / "review.json", 128 << 10))
            assert [r["name"] for r in review["components"] if r["status"] == "mismatch"] == ["client-only"]
        finally:
            file.write_bytes(content)
    folder = room.parent / ("local-" + room.name)
    row = _probe(tool, room, env, save=folder)
    assert row["packages"] == "verified"
    digest = sha256(_read(folder / "installed.cdx.json", 256 << 10)).hexdigest()
    assert digest == proof["editions"][room.name]["cdx_sha256"]
    return digest


def _live(tool, room, env, ports, tls, config, locations, digest):
    root = room.parent
    front, api, node, *backends = ports
    include = root / "config/nginx-next.locations.conf"
    original = config.read_text()
    listen = f"listen {HOST}:{api} ssl;"
    assert original.count(listen) == 1
    cmd = [live.NGINX, "-p", str(root) + "/", "-c", config, "-g", "daemon off; master_process off;"]
    scenarios = ("healthy", "css_missing", "api_route", "repaired") if room.name == "standard" else ("healthy",)
    with ExitStack() as stack:
        children = []
        for port in backends:
            args = [room / ".venv/bin/python", "-IB", "-c", BACKEND, str(port), f"https://{HOST}:{api}"]
            proc = stack.enter_context(live.child(args, root, env))
            children.append(proc)
            _wait(proc, port)
        app = stack.enter_context(live.child([live.NODE, live.NEXT, "start", "-H", HOST, "-p", str(node)],
                                            room / "source/web", env))
        live.wait_ready(app, node)
        for scenario in scenarios:
            include.write_text(live.alter(locations, "css_missing") if scenario == "css_missing" else locations)
            broken = original.replace(listen, listen + "\n    location = /v1/healthz { return 404; }")
            config.write_text(broken if scenario == "api_route" else original)
            with live.child(cmd, root, env) as proxy:
                live.wait_ready(proxy, front, tls)
                good = scenario in ("healthy", "repaired")
                save = root / ("online-" + room.name) if scenario == "healthy" else None
                row = _probe(tool, room, env, online=True, success=good, save=save)
                assert row["packages"] == "verified" and row["internal"] == []
                delivered = (dict(live.GOOD, student="css_http_404", instructor="css_http_404")
                             if scenario == "css_missing" else live.GOOD)
                assert row["rounds"] == dict(before=live.GOOD, https=delivered, after=live.GOOD)
                if good:
                    assert row["portal"] == "ok" and row["routes"] == "passed" and row["https"] == []
                    if save:
                        assert digest == sha256(_read(save / "installed.cdx.json", 256 << 10)).hexdigest()
                elif scenario == "api_route":
                    assert row["portal"] == "ok" and row["routes"] == "failed" and row["https"] == ["api_route"]
                else:
                    assert row["portal"] == "https" and row["routes"] == "failed"
                    assert set(row["https"]) == {"student_portal", "instructor_portal"}
                assert all(p.poll() is None for p in [*children, app, proxy])
    assert config.read_text() == original and include.read_text() == locations
    return list(scenarios)


def check(media: Path, tool: Path) -> dict:
    assert __debug__ and sys.flags.isolated and sys.flags.dont_write_bytecode and sys.version_info[:2] == (3, 12)
    assert sys.platform == "darwin" and platform.machine() == "arm64" and os.getuid() == os.geteuid() != 0
    proof = _read(PROOF, 8192)
    assert sha256(proof).hexdigest() == PROOF_PIN
    raw = _read(tool, 4 << 20)
    results = {}
    with exclusive_rehearsal(), TemporaryDirectory(dir="/private/tmp", prefix="ag-inspect-") as tmp:
        root = Path(tmp).resolve(strict=True)
        private = root / "tool/Inspect.pyz"
        trial.put(private, raw)
        env = trial.environment(root)
        manifests = _prepare(media, root, env)
        tls = live._certificate(root)
        (root / "empty-ca").mkdir(mode=0o700)
        env.update(SSL_CERT_FILE=str(root / "ca.pem"), SSL_CERT_DIR=str(root / "empty-ca"))
        ports = [*live._ports(2), 18082, 18081, 18080]
        assert len(set(ports)) == 5
        config, locations = live.settings(root, ports)
        origin = root / "web"
        for edition, manifest in manifests.items():
            room = root / edition
            for name in ("node_modules", ".next"):
                (origin / name).rename(room / "source/web" / name)
            origin = room / "source/web"
            trial.metadata(room, manifest)
            file = room / "deployment.json"
            profile = json.loads(file.read_bytes())
            profile.update(web_url=f"https://{HOST}:{ports[0]}", api_url=f"https://{HOST}:{ports[1]}",
                           tls_certificate=str(root / "leaf.pem"), tls_key=str(root / "leaf.key"),
                           allowed_cidrs=[HOST + "/32"], google_client_enabled=edition == "google")
            trial.deploy.write_json(file, profile)
            digest = _local(private, room, env, json.loads(proof))
            live_checks = _live(private, room, env, ports, tls, config, locations, digest)
            results[edition] = dict(local=True, wrong_edition_refused=True, live=live_checks,
                                    cdx_sha256=digest, package_difference_tested=edition == "standard")
        assert _read(private, len(raw)) == raw == _read(tool, len(raw))
    assert not os.path.lexists(root)
    return dict(passed=True, platform=trial.TARGET, release=trial.current.VERSION, editions=results,
                tool_sha256=sha256(raw).hexdigest(), production_approved=False, simulated_installation_state=True,
                loopback_only=True, anonymous_api_fixture=True, real_authentication=False, real_packages=True,
                web_builds=1, next="16.4.6", nginx="1.31.10", temporary_removed=True)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ("media", "tool"):
        parser.add_argument("--" + name, type=_cli_path, required=True)
    args = parser.parse_args()
    os.umask(0o077)
    for sig in (signal.SIGTERM, signal.SIGHUP):
        signal.signal(sig, signal.default_int_handler)
    print(json.dumps(check(args.media, args.tool), sort_keys=True, indent=2))
