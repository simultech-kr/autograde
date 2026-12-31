"""Exercise the real upload location with an ephemeral TLS proxy and a synthetic class.

Run with --classroom-nginx native on a non-root POSIX test host. A local
classroom build can also use its private Nginx wrapper without a PATH change.
"""
from contextlib import ExitStack
from hashlib import sha256
import http.client
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

import pytest

from autograde import operations_probe
from autograde.operations_public import check_submission
from classroom_https import LOOPBACK, ROOT, _certificate, _stop
from test_shared_lab_proxy import _bind, _reserve, _wait

sys.path.insert(0, str(ROOT / "tests/integration"))
try:
    from test_codeoss_submission_precondition import (
        FIRST, FIRST_KEY, SECOND_KEY, _lookup, _records, accept, accepted, answers, changed, portal, site,
    )
finally:
    sys.path.pop(0)


@pytest.fixture
def tmp_path():
    # Retain neither student credentials nor the temporary TLS key between runs.
    with tempfile.TemporaryDirectory(prefix="ag-submit-") as root:
        yield Path(root).resolve()


def _upload_policy(api):
    host, port = api.server_address[:2]
    assert host == LOOPBACK and 0 < port < 65536
    template = (ROOT / "config/nginx-autograde-portal.conf.example").read_text()
    zone, = re.findall(r"(?m)^limit_req_zone .*zone=portal_api_uploads:.*;$", template)
    location, = re.findall(r"(?ms)^    location ~ \^/v1/assignments/[^\n]+\{\n.*?^    \}", template)
    assert re.findall(r"proxy_pass (.*?);", location) == ["http://127.0.0.1:18080"]
    return zone, location.replace("http://127.0.0.1:18080", f"http://{host}:{port}")


@pytest.fixture
def proxy(request, site, tmp_path, monkeypatch):
    choice = request.config.getoption("--classroom-nginx")
    binary = ROOT / "build/python-class-demo/test-native-nginx-1.31.10/commands/nginx"
    if choice == "native":
        binary = "nginx"
    elif choice or not binary.is_file():
        pytest.skip("Run with --classroom-nginx native to exercise the Nginx upload location")
    if os.name != "posix" or os.geteuid() == 0:
        pytest.skip("Use an unprivileged POSIX test account for native Nginx")

    tls = _certificate(tmp_path)
    monkeypatch.setattr(operations_probe, "_tls_context", lambda: tls)
    zone, upload = _upload_policy(site[1])
    policies = {
        "normal": "",
        "missing": 'proxy_set_header Autograde-Expected-Latest "";',
        "rewritten": "proxy_set_header Autograde-Expected-Latest none;",
        "no_key": 'proxy_set_header Idempotency-Key "";',
    }
    ports = {}
    lines = [
        "pid nginx.pid; error_log stderr crit; events { worker_connections 128; }",
        "http { access_log off; " + zone,
        "client_body_temp_path body; proxy_temp_path proxy; fastcgi_temp_path fastcgi;",
        "uwsgi_temp_path uwsgi; scgi_temp_path scgi;",
    ]
    with ExitStack() as sockets:
        for name, extra in policies.items():
            port = sockets.enter_context(_bind(_reserve)).getsockname()[1]
            ports[name] = port
            lines.extend([
                f"server {{ listen {LOOPBACK}:{port} ssl;",
                "ssl_certificate leaf.pem; ssl_certificate_key leaf.key;",
                upload if not extra else upload.replace("proxy_pass ", extra + "\n        proxy_pass "),
                "location / { return 404; } }",
            ])
        config = tmp_path / "nginx.conf"
        config.write_text("\n".join([*lines, "}"]))
    child = subprocess.Popen([binary, "-p", str(tmp_path) + "/", "-c", str(config),
                              "-g", "daemon off; master_process off;"], cwd=tmp_path)
    try:
        for port in ports.values():
            _wait(child, port, tls)
        yield ports, tls
    finally:
        _stop(child)


def test_readiness_and_submissions_use_the_same_upload_policy(site, answers, proxy):
    ports, tls = proxy
    token = accept(site)["access_token"]

    def submit(name, key, baseline, answer):
        digest = sha256(baseline.encode("ascii")).hexdigest()
        conn = http.client.HTTPSConnection(LOOPBACK, ports[name], context=tls, timeout=5)
        try:
            conn.request("POST", f"/v1/assignments/{FIRST}/submissions", answer, {
                "Authorization": "Bearer " + token, "Content-Type": "application/gzip",
                "Idempotency-Key": f"ag1~{key}~{digest}", "Autograde-Expected-Latest": baseline,
            })
            response = conn.getresponse()
            assert "no-store" in response.getheader("Cache-Control", "")
            return response.status, json.loads(response.read())
        finally:
            conn.close()

    before = _records(site)
    for name, port in ports.items():
        check = check_submission({"public_base_url": f"https://{LOOPBACK}:{port}"})
        states = check["checks"]
        # A proxy forcing "none" passes the first check but breaks resubmission.
        for kind, works in (("submission_initial", name in {"normal", "rewritten"}),
                            ("submission_guard", name == "normal")):
            assert states[kind]["http_status"] == (200 if works else 400)
            assert states[kind]["state"] == ("ok" if works else "error")
        if name != "normal":
            assert check["state"] == "error"
            advice = " ".join(check["actions"])
            assert "Autograde-Expected-Latest" in advice and "Idempotency-Key" in advice
    # Even a first upload with no existing receipts must reject a lost guard.
    status, reply = submit("missing", FIRST_KEY, "none", answers[0])
    assert status == 400 and reply["error"]["code"] == "invalid_expected_latest"
    assert _records(site) == before
    first = accepted(submit("normal", FIRST_KEY, "none", answers[0]))
    before = _records(site)
    files = set(site[4].root.rglob("*"))
    for name in ("missing", "rewritten", "no_key"):
        status, reply = submit(name, SECOND_KEY, first, answers[1])
        assert status == 400
        assert reply["error"]["code"] == ("invalid_idempotency_key" if name == "no_key" else "invalid_expected_latest")
    changed(submit("normal", SECOND_KEY, "none", answers[1]))
    assert _records(site) == before and set(site[4].root.rglob("*")) == files
    second = accepted(submit("normal", SECOND_KEY, first, answers[1]))
    assert first != second
    before = _records(site)
    assert accepted(submit("normal", FIRST_KEY, "none", answers[0]), replay=True) == first
    assert _lookup(site, token, FIRST_KEY, latest=second)["submission_id"] == first
    assert _records(site) == before
