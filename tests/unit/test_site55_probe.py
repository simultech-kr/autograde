"""Anonymous seat diagnostics. All TLS listeners and destinations are local."""
from collections import Counter
from importlib.util import module_from_spec, spec_from_file_location
import json
from pathlib import Path
import socket
import subprocess
import sys
import threading
import time

import pytest

from autograde import operations_portal, operations_probe, operations_public
from scripts.site55 import probe
from scripts.site55.catalog import GUIDANCE, LABELS
from test_public_tls_probe import _tls_server
from site55_loopback import _listener, _populate, STUDENT


ROOT = Path(__file__).resolve().parents[2]
PUBLIC = ("public_next", "public_web", "public_api", "ide_api")
ALL = PUBLIC + operations_portal.CHECKS
PORTAL = "https://127.0.0.1:20010"
API = "https://127.0.0.1:20000"


@pytest.mark.parametrize("days", [25, 14])
def test_isolated_python_two_origins_no_cookies_no_proxy_fixed_routes(tmp_path, monkeypatch, days):
    tls, _ = _tls_server(tmp_path, monkeypatch, ends=days)
    monkeypatch.setenv("HTTPS_PROXY", "http://private:PRIVATE@127.0.0.1:1")
    with _listener(tls) as (portal, web, pages), _listener(tls) as (api, service, health):
        _populate(web, service, api)
        code = ("import sys,json; sys.path[:0]=sys.argv[1:3]; from scripts.site55.probe import observe; "
                "print(json.dumps(observe(*sys.argv[3:])))")
        trial = subprocess.run([sys.executable, "-ISB", "-c", code, ROOT, ROOT / "src", portal, api],
                               capture_output=True, cwd=tmp_path, timeout=25)
    assert trial.returncode == 0 and trial.stderr == b""
    expected = dict.fromkeys(ALL, "ok")
    if days <= 14:
        expected.update(dict.fromkeys(PUBLIC, "certificate_warning"))
    assert json.loads(trial.stdout) == expected
    assert Counter(path for path, _ in pages) == Counter(web.keys())
    assert Counter(path for path, _ in health) == Counter(service.keys())
    for _, headers in pages + health:
        assert not any(headers.get_all(k) for k in ("Cookie", "Authorization", "Proxy-Authorization", "Referer"))


def test_untrusted_certificate_never_falls_back_to_cleartext(tmp_path, monkeypatch):
    tls, _ = _tls_server(tmp_path, monkeypatch, wrong_host=True)
    with _listener(tls) as (portal, _, pages), _listener(tls) as (api, _, health):
        codes = probe.observe(portal, api)
    assert not pages and not health
    assert all(codes[key] == "tls_name_mismatch" for key in PUBLIC)
    assert codes["instructor_login"] == "tls_error"
    assert codes["javascript"] == "not_checked"


def test_never_follow_redirect_advertised_api_or_cross_origin_asset(tmp_path, monkeypatch):
    tls, _ = _tls_server(tmp_path, monkeypatch, ends=25)
    with _listener(tls) as (portal, web, pages), _listener(tls) as (api, service, health):
        _populate(web, service, portal)  # bootstrap advertises the wrong port
        service["/v1/healthz"] = 302, "text/plain", "PRIVATE", {"Location": portal + "/private"}
        web["/instructor/login"][3].pop("Set-Cookie")
        status, kind, body, headers = web["/app/student"]
        web["/app/student"] = status, kind, body.replace(STUDENT, api + STUDENT), headers
        codes = probe.observe(portal, api)
    assert codes == dict(dict.fromkeys(ALL, "ok"), ide_api="redirect", student_portal="unsafe_asset",
                         student_bootstrap="api_mismatch", instructor_login="cookie_policy",
                         javascript="not_checked", stylesheet="not_checked")
    assert {path for path, _ in pages} == set(web) - {STUDENT}
    assert {path for path, _ in health} == set(service)


@pytest.mark.parametrize("bad", ["http://127.0.0.1", PORTAL + "/path", "https://user:PRIVATE@127.0.0.1",
                                  API + "?PRIVATE", "https://169.254.1.1", "https://127.1", PORTAL + "/",
                                  "https://[::1]", "https://127.0.0.1:443", None])
def test_neither_origin_is_contacted_if_one_is_invalid(monkeypatch, bad):
    attempted = []
    monkeypatch.setattr(socket, "getaddrinfo", lambda *args, **kw: attempted.append(args))
    assert probe.observe(PORTAL, bad) == probe.observe(bad, API) == dict.fromkeys(ALL, "invalid_target")
    assert not attempted


@pytest.mark.parametrize("sealed", [True, False], ids=["issued-55", "current"])
def test_deadline_covers_dns_and_assets_in_parallel(monkeypatch, sealed):
    # The issued kit reports a single deadline for the whole portal. The
    # current checker distinguishes the blocked route from unattempted work.
    if sealed:
        spec = spec_from_file_location("autograde.operations_portal_104955",
                                       ROOT / "tests/fixtures/upgrade/operations_portal_104955.py")
        checker = module_from_spec(spec)
        spec.loader.exec_module(checker)
        monkeypatch.setattr(probe, "operations_portal", checker)
    expected = dict.fromkeys(ALL, "timeout")
    if not sealed:
        expected.update({k: "not_checked" for k in operations_portal.CHECKS if k != "instructor_portal"})
    started, release = [], threading.Event()

    def stalled(*args, **kwargs):
        started.append(args)
        release.wait(4)
        raise socket.gaierror("PRIVATE")

    monkeypatch.setattr(socket, "getaddrinfo", stalled)
    monkeypatch.setattr(operations_public, "PROBE_TIMEOUT", .25)
    monkeypatch.setattr(probe, "_PORTAL_TIMEOUT", .25)
    start = time.monotonic()
    try:
        assert probe.observe(PORTAL, API) == expected
        assert len(started) == 5 and time.monotonic() - start < 2
    finally:
        release.set()


def test_each_verified_expiry_and_unknown_code_fails_closed(monkeypatch):
    now = 2_000_000_000

    def health(url, expected, *, timeout):
        assert timeout == operations_public.PROBE_TIMEOUT
        result = dict(state="ok", code="ok", http_status=200)
        if expected == "next":
            return result  # no verified certificate lifetime
        if expected == "ide_api":
            return dict(result, code="PRIVATE")
        return dict(result, tls_not_after=now + (14 * 86400 if url.startswith(API) else 0))

    monkeypatch.setattr(operations_probe, "probe_health", health)
    monkeypatch.setattr(probe.time, "time", lambda: now)
    pages = dict.fromkeys(operations_portal.CHECKS, "ok")
    pages.update(instructor_login="PRIVATE", javascript=["PRIVATE"])
    monkeypatch.setattr(operations_portal, "inspect_portal", lambda *args, **kw: pages)
    assert probe.observe(PORTAL, API) == dict(
        dict.fromkeys(ALL, "ok"), public_next="invalid_response", public_web="tls_expired",
        public_api="certificate_warning", ide_api="invalid_response", instructor_login="invalid_response",
        javascript="invalid_response")
    assert tuple(LABELS) == ALL and operations_public._REASONS.keys() <= GUIDANCE.keys()


def test_unexpected_backend_failures_never_expose_exceptions(monkeypatch, capsys):
    def broken(*args, **kwargs):
        raise RuntimeError("PRIVATE")

    monkeypatch.setattr(operations_probe, "probe_health", broken)
    monkeypatch.setattr(operations_portal, "inspect_portal", broken)
    assert probe.observe(PORTAL, API) == {
        **dict.fromkeys(PUBLIC, "connection_error"), **dict.fromkeys(operations_portal.CHECKS, "invalid_response")}
    assert capsys.readouterr() == ("", "")
