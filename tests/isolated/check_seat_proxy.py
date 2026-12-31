"""Exercise the institution Nginx template for a 60-seat shared-IP sign-out.

Only loopback TLS and synthetic echo upstreams are used. Each request wave is
sent on 60 preconnected clients. The schedule also sends follow-up requests
after a 429 to measure each independent route's capacity under the same burst.
"""
from argparse import ArgumentParser
from contextlib import ExitStack
from hashlib import sha256
from http.client import HTTPSConnection
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import time

from classroom_https import LOOPBACK, ROOT, RUNTIME_DIRECTORIES, _certificate, _stop
from deployment_config import _render_nginx
from test_shared_lab_proxy import _backend, _bind, _burst, _reserve, _wait


BEFORE = {
    "nginx-autograde-portal.conf.example": "9ca09f67496a96597e0109f4eff062185aa22eea927a3414c200c9dda01a2b5d",
    "nginx-autograde-next.locations.conf.example": "f5571cd9b457499dd9bdd3d73187a194f84739f49a2c20d7e639c20ae6b6975a",
}
WAVES = (
    ("results", "GET", "/courses/py101/results"),
    ("session", "GET", "/student/api/session?course_key=py101"),
    ("logout", "POST", "/student/logout"),
    ("login_page", "GET", "/student/login"),
)
SEATS = 60


def configure(folder, baseline, upstreams, public):
    config = folder / "config"
    config.mkdir()
    pins = {}
    for name in BEFORE:
        data = ((baseline or ROOT / "config") / name).read_bytes()
        pins[name] = sha256(data).hexdigest()
        (config / name).write_bytes(data)
    if baseline and pins != BEFORE:
        raise ValueError("The baseline must match the original installation templates")
    profile = dict(web_url=f"https://{LOOPBACK}:{public[0]}", api_url=f"https://{LOOPBACK}:{public[1]}",
                   tls_certificate=str(folder / "leaf.pem"), tls_key=str(folder / "leaf.key"),
                   allowed_cidrs=[LOOPBACK + "/32"])
    main, locations = _render_nginx(profile, folder, folder)
    for name in RUNTIME_DIRECTORIES:
        (folder / name).mkdir(mode=0o700, parents=True, exist_ok=True)
    main = re.sub(r"^user [^\n]+;\n", "", main, flags=re.MULTILINE)
    for port in public:
        main = main.replace(f"listen {port} ssl;", f"listen {LOOPBACK}:{port} ssl;")
    # Observe whether Nginx, rather than the application, rejected the request.
    main = main.replace("limit_req_status 429;", "limit_req_status 429;\n    add_header X-Lab-Rate $limit_req_status always;")
    rendered = []
    for name, text in (("nginx.conf", main), ("nginx-next.locations.conf", locations)):
        for origin, local in zip((18081, 18080, 18082), upstreams, strict=True):
            text = text.replace(f"{LOOPBACK}:{origin}", f"{LOOPBACK}:{local}")
        rendered.append(text)
        (config / name).write_text(text, encoding="utf-8")
    both = "\n".join(rendered)
    assert re.findall(r"(?m)^\s*listen\s+([^;]+);", both) == [f"{LOOPBACK}:{p} ssl" for p in public]
    assert set(re.findall(r"(?m)^\s*proxy_pass\s+([^;]+);", both)) == {f"http://{LOOPBACK}:{p}" for p in upstreams}
    assert re.findall(r"(?m)^\s*include\s+([^;]+);", both) == [f'"{config}/nginx-next.locations.conf"']
    return config / "nginx.conf", pins


def exercise(binary, baseline):
    with ExitStack() as stack:
        folder = Path(stack.enter_context(tempfile.TemporaryDirectory(prefix="ag-seat-proxy-"))).resolve()
        tls = _certificate(folder)
        upstreams = [_backend(stack, name) for name in ("web", "api", "next")]
        with _bind(_reserve) as web, _bind(_reserve) as api:
            public = web.getsockname()[1], api.getsockname()[1]
            conf, pins = configure(folder, baseline, upstreams, public)
        child = subprocess.Popen([binary, "-p", str(folder) + "/", "-c", str(conf),
                                  "-g", "daemon off; master_process off;"], cwd=folder)
        stack.callback(_stop, child)
        for port in public:
            _wait(child, port, tls)
        clients = []
        for _ in range(SEATS):
            conn = HTTPSConnection(LOOPBACK, public[0], context=tls, timeout=10)
            stack.callback(conn.close)
            conn.connect()
            clients.append(conn)
        counts = {}
        start = time.monotonic()
        for name, method, path in WAVES:
            decisions = _burst(clients, path, "web", method=method, allow_limit=True)
            limited = decisions.count("REJECTED")
            counts[name] = {"method": method, "path": path, "http_200": SEATS - limited, "http_429": limited}
        elapsed = round((time.monotonic() - start) * 1000)
        assert child.poll() is None
    assert not folder.exists()
    ok = all(row["http_429"] == 0 for row in counts.values())
    if baseline:
        assert counts["results"]["http_200"] == SEATS
        assert counts["logout"]["http_429"] > 0, counts
    else:
        assert ok, counts
    return dict(baseline=bool(baseline), seats=SEATS, elapsed_ms=elapsed, counts=counts, synthetic=True,
                template_sha256=pins, loopback_tls=True, scratch_removed=True, all_requests_passed=ok,
                production_approved=False)


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", type=Path, help="Directory containing the two original pinned templates")
    parser.add_argument("--output", type=Path, help="Optional new report file")
    args = parser.parse_args()
    if not __debug__ or os.name != "posix" or os.geteuid() == 0:
        parser.error("Run under an unprivileged POSIX account with Python assertions enabled")
    local = ROOT / "build/python-class-demo/test-native-nginx-1.31.10/commands/nginx"
    result = exercise(local if local.is_file() else "nginx", args.baseline)
    data = json.dumps(result, indent=2, sort_keys=True) + "\n"
    if args.output:
        with args.output.open("x", encoding="utf-8") as stream:
            stream.write(data)
    print(data, end="")


if __name__ == "__main__":
    main()
