"""Exercise the shipped anonymous portal probe on two loopback-only TLS ports."""
from collections import Counter
from hashlib import sha256
import json
import os
from pathlib import Path
import ssl
import subprocess
import sys
from tempfile import TemporaryDirectory

import pytest

from scripts.build_public_check import build
from tests.isolated.portal_station_rotation import _issue
from tests.unit.site55_loopback import _listener, _populate


@pytest.mark.parametrize("legacy", [False, True], ids=["entry-cookie", "legacy-session-cookie"])
def test_portable_seat_diagnostic_checks_real_tls_and_anonymous_login(tmp_path, legacy):
    with TemporaryDirectory(dir=tmp_path) as folder:
        stage = Path(folder).resolve()
        tool = stage / "Autograde-Portal-Check.pyz"
        record = build(tool, with_portal=True)
        assert record["sha256"] == sha256(tool.read_bytes()).hexdigest()
        _issue(stage)
        tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        tls.load_cert_chain(stage / "leaf.pem", stage / "leaf.key")
        env = {name: os.environ[name] for name in ("PATH", "SystemRoot", "TEMP", "TMP") if name in os.environ}
        env["SSL_CERT_FILE"] = str(stage / "ca.pem")
        with _listener(tls) as (portal, web, pages), _listener(tls) as (api, service, health):
            _populate(web, service, api)
            if legacy:
                # The old anonymous form issued a site-wide session cookie.
                web["/instructor/login"][3]["Set-Cookie"] = (
                    "autograde_instructor_session=PRIVATE; Path=/; HttpOnly; Secure; Max-Age=600; SameSite=Strict"
                )
            child = subprocess.run(
                [sys.executable, "-ISB", tool, "--portal-url", portal, "--api-url", api, "--json"],
                cwd=stage, env=env, stdin=subprocess.DEVNULL, capture_output=True, timeout=35,
            )

    assert child.returncode == (2 if legacy else 0)
    assert not child.stderr and len(child.stdout.splitlines()) == 1
    assert Counter(path for path, _ in pages) == Counter(web.keys())
    assert Counter(path for path, _ in health) == Counter(service.keys())
    assert all("Cookie" not in headers and "Authorization" not in headers for _, headers in pages + health)
    assert all(value not in child.stdout.lower() for value in (
        b"127.0.0.1", b"private", b"set-cookie:", b"autograde_instructor_", b"autograde_member_entry",
    ))

    reply = json.loads(child.stdout)
    assert reply["ok"] is not legacy
    report = reply["result"]
    assert report["schema"] == "autograde-portal-access-v1" and report["scope"] == "anonymous_https"
    assert report["production_approved"] is False
    assert report["state"] == ("error" if legacy else "ok")
    assert set(report["checks"]) == {"public_web", "public_next", "public_api", "ide_api"}
    assert all(row["code"] == "ok" and row["http_status"] == 200 for row in report["checks"].values())
    expected = dict.fromkeys(("instructor_portal", "student_portal", "instructor_login",
                              "student_bootstrap", "javascript", "stylesheet"), "ok")
    if legacy:
        expected["instructor_login"] = "cookie_policy"
        assert any("Set-Cookie" in action for action in report["actions"])
    else:
        assert not report["actions"]
    assert report["portal"] == expected
