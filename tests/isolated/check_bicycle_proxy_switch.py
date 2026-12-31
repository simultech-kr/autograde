"""Verify the packaged proxy candidate with disposable Nginx, TLS and a loopback-only synthetic backend."""
from __future__ import annotations

from argparse import ArgumentParser
from contextlib import closing
from hashlib import sha256
from http.client import HTTPSConnection
from http.server import BaseHTTPRequestHandler, HTTPServer
from io import BytesIO
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tarfile
from tempfile import TemporaryDirectory
from threading import Thread
from time import sleep
from zipfile import ZipFile

from classroom_https import LOOPBACK, ROOT, RUNTIME_DIRECTORIES, _certificate, _ports, _stop, render_installation

PRIOR = "68c14dd6eb7600a9269922c3b268c359da1bb585ed5505e3a643c338c2474c00"
SCRIPT = "bd18a0e603f14b6915a59c5252bf8e8ad108efb3803f9eedc51ff8c5db8fa3ed"
TEMPLATE = "config/nginx-autograde-portal.conf.example"
INCLUDE = "config/nginx-autograde-next.locations.conf.example"
IMAGE = "docker.io/library/autograde-kit-python-312-457e0286fc132c45@sha256:" + "1" * 64


class Synthetic(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(204)
        self.end_headers()

    do_POST = do_GET

    def log_message(self, *args):
        pass


def exercise(root, profile, config, port, context, upstream, test):
    # Only run our child, bind to 127.0.0.1 and route to our mock. No access
    # to the school's sockets or to backend listeners used by other tests.
    text, users = re.subn(r"^user [^\n]+;\n", "", config, flags=re.M)
    text, listeners = re.subn(r"listen (\d+) ssl;", r"listen 127.0.0.1:\1 ssl;", text)
    assert users == 1 and listeners == 2
    assert re.findall(r"^\s*listen\s+([^;]+);", text, re.M) == [
        f"127.0.0.1:{profile[k].rsplit(':', 1)[1]} ssl" for k in ("web_url", "api_url")]
    for n in (18080, 18081, 18082):
        text = text.replace(f"127.0.0.1:{n}", f"127.0.0.1:{upstream}")
    path = root / f"trial-{test}.conf"
    path.write_text(text, encoding="utf-8")
    command = ["nginx", "-p", str(root) + "/", "-c", path, "-g", "daemon off;"]
    subprocess.run([*command, "-t"], check=True, capture_output=True, timeout=10)
    proc = subprocess.Popen(command, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    try:
        with closing(HTTPSConnection(LOOPBACK, port, context=context, timeout=3)) as conn:
            for _ in range(80):
                assert proc.poll() is None
                try:
                    conn.connect()
                    break
                except ConnectionRefusedError:
                    sleep(.05)
            else:
                raise AssertionError("Disposable Nginx did not start")

            def request(url, method="GET"):
                conn.request(method, url)
                reply = conn.getresponse()
                reply.read()
                return reply.status

            # One origin, one keep-alive connection. No accounts, credentials,
            # student contents or actual login requests are needed here.
            codes = [request("/courses/pyintro/login") for _ in range(36)]
            assert codes == [204] * 36, codes
            result = request("/courses/pyintro/instructor/assignments/import", "POST")
            second = request("/courses/pyintro/instructor/gradebook/import", "POST")
            assert request("/courses/pyintro/login") == 204
            return dict(students=len(codes), assignment=result, gradebook=second)
    finally:
        _stop(proc)
        proc.stderr.close()


def check(kit):
    assert sha256((kit / "proxy-review.py").read_bytes()).hexdigest() == SCRIPT
    old = ROOT.parent / "output/Autograde-Python-Classroom-R10.49.32/Autograde-Python-Update-R10.49.32.zip"
    body = old.read_bytes()
    assert sha256(body).hexdigest() == PRIOR
    with ZipFile(BytesIO(body)) as archive:
        packaged = archive.read("server/standard.tar.gz")
    with TemporaryDirectory(prefix="ag-proxy-") as name, HTTPServer((LOOPBACK, 0), Synthetic) as server:
        temp = Path(name).resolve()
        root = temp / "institution"
        (root / "config").mkdir(mode=0o700, parents=True)
        for directory in RUNTIME_DIRECTORIES:
            (root / directory).mkdir(parents=True, exist_ok=True)
        with tarfile.open(fileobj=BytesIO(packaged), mode="r:gz") as members:
            prefix = "Autograde-Institution-Python/source/"
            profile = json.load(members.extractfile(prefix + "config/deployment/institution-macos.example.json"))
            for item in (TEMPLATE, INCLUDE):
                dest = temp / "old" / item
                dest.parent.mkdir(exist_ok=True, parents=True)
                dest.write_bytes(members.extractfile(prefix + item).read())
        tls = _certificate(temp)
        web, api = _ports(2)
        profile.update(install_dir=str(root), web_url=f"https://127.0.0.1:{web}",
                       api_url=f"https://127.0.0.1:{api}", allowed_cidrs=["127.0.0.1/32"],
                       tls_certificate=str(temp / "leaf.pem"), tls_key=str(temp / "leaf.key"),
                       runner_image=IMAGE)
        (root / "deployment.json").write_text(json.dumps(profile))
        installed = render_installation(profile, temp / "old", root)
        for key in ("config/nginx.conf", "config/nginx-next.locations.conf"):
            (root / key).write_text(installed[key])
        out = temp / "new.conf"
        result = json.loads(subprocess.check_output([
            sys.executable, "-ISB", kit / "proxy-review.py", "--root", root, "--candidate", out], timeout=10))
        assert result["ok"] and result["result"]["status"] == "review-needed"
        assert result["result"]["candidate_written"] and not result["result"]["installed_files_changed"]
        assert out.read_text() == render_installation(profile, kit / "proxy", root)["config/nginx.conf"]
        # Keep the include within the disposable root. Only test paths routed
        # by the main config, but also isolate all fallback upstream addresses.
        include = root / "config/nginx-next.locations.conf"
        adjusted = re.sub(r"127\.0\.0\.1:1808[012]", f"127.0.0.1:{server.server_port}", include.read_text())
        include.write_text(adjusted)
        thread = Thread(target=server.serve_forever, kwargs={"poll_interval": .05}, daemon=True)
        thread.start()
        try:
            actual = {label: exercise(root, profile, config, web, tls, server.server_port, label)
                      for label, config in (("before", installed["config/nginx.conf"]), ("candidate", out.read_text()))}
        finally:
            server.shutdown()
            thread.join(timeout=3)
        assert (root / "config/nginx.conf").read_text() == installed["config/nginx.conf"]
        for route in ("assignment", "gradebook"):
            assert actual["before"][route] == 429 and actual["candidate"][route] == 204, actual
        return actual


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("--kit", type=Path, required=True)
    if not __debug__ or os.geteuid() == 0:
        cli.error("Use a non-root account and enable assertions")
    print(json.dumps(check(cli.parse_args().kit.resolve(strict=True))))

