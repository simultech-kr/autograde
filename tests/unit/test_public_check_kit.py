"""No live servers, local credentials or classroom configuration for this portable tool."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import runpy
import stat
import subprocess
import sys
import zipfile

import pytest

from autograde import operations_public


ROOT = Path(__file__).resolve().parents[2]
BUILDER = ROOT / "scripts/build_public_check.py"
builder = runpy.run_path(str(BUILDER))
entry = runpy.run_path(str(ROOT / "scripts/public_check_entry.py"))
main = entry["main"]
PORTAL = "https://private-campus.invalid:20010"
API = "https://private-campus.invalid:20000"


def test_zip_is_reproducible_and_starts_without_checkout_or_site_packages(tmp_path):
    base = tmp_path.resolve()
    first, second = base / "시연 폴더" / "Autograde-Public-Check.pyz", base / "again.pyz"
    receipt = json.loads(subprocess.check_output(
        [sys.executable, "-IBS", BUILDER, "--output", first], cwd=base))
    root = base / "checkout"
    for name in builder["SOURCES"].values():
        source = root / name
        source.parent.mkdir(parents=True, exist_ok=True)
        source.write_bytes((ROOT / name).read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n"))
    (root / "src/autograde/__init__.py").write_bytes(b"raise ValueError('should not ship')")
    (root / "pilot.csv").write_bytes(b"sensitive")
    assert receipt == builder["build"](second, root=root)
    assert first.read_bytes() == second.read_bytes()
    assert receipt["sha256"] == hashlib.sha256(first.read_bytes()).hexdigest()
    assert receipt["files"] == 4
    with zipfile.ZipFile(first) as archive:
        assert archive.namelist() == sorted(("__main__.py", "autograde/__init__.py",
                                             "autograde/operations_probe.py", "autograde/operations_public.py"))
        assert archive.read("autograde/__init__.py") == b""
        for item in archive.infolist():
            assert stat.S_ISREG(item.external_attr >> 16)
            assert item.date_time == (1980, 1, 1, 0, 0, 0)
            assert b"sensitive" not in archive.read(item)
    with pytest.raises((FileExistsError, ValueError)):
        builder["build"](first)
    (base / "autograde.py").write_bytes(b"raise ValueError('should not load')")
    before = set(base.rglob("*"))
    for argv, rc in (([], 1), (["--help"], 0), (["--portal-url", PORTAL, "--api-url",
                                             "https://secret@private-campus.invalid", "--json"], 1)):
        process = subprocess.run([sys.executable, "-IBS", first, *argv], cwd=base,
                                 capture_output=True, text=True, timeout=10)
        assert process.returncode == rc and not process.stderr
        assert "private-campus" not in process.stdout and "secret" not in process.stdout
        if "--json" in argv:
            assert json.loads(process.stdout)["error"] == "invalid_arguments"
        else:
            assert "사용법" in process.stdout
    assert set(base.rglob("*")) == before


def test_build_refuses_linked_sources(tmp_path):
    root = tmp_path.resolve()
    for name in builder["SOURCES"].values():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes((ROOT / name).read_bytes())
    os.link(root / "scripts/public_check_entry.py", root / "alias")
    with pytest.raises(ValueError):
        builder["build"](root / "bad.pyz", root=root)
    assert not (root / "bad.pyz").exists()


@pytest.mark.parametrize("bad", [
    "", "http://private-campus.invalid", "https://", "https://x:0", "https://x:", "https://x:65536",
    "https://user:secret@x", "https://@x", "https://x?token=secret", "https://x?", "https://x#secret",
    "https://x/%2f", "https://x//", "https://x/app", "https://x\\secret", "https://x:443:80",
    "https://[::1]secret", "https://[fe80::1%25en0]", "https://[::]", "https://169.254.1.2",
    "https://[::ffff:169.254.1.2]", "https://224.0.0.1", "https://x\nsecret", "https://x..example",
    "https://127.1", "https://x%40example", "https://0x7f000001", "https://x "])
def test_no_probe_of_either_service_if_one_input_is_invalid(monkeypatch, capsys, bad):
    monkeypatch.setitem(main.__globals__, "check_public", lambda _: pytest.fail("unexpected connection"))
    for web, api in ((PORTAL, bad), (bad, API)):
        assert main(["--api-url", api, "--portal-url", web, "--json"]) == 1
        output = capsys.readouterr()
        assert not output.err and json.loads(output.out)["ok"] is False
        assert "private-campus" not in output.out and "secret" not in output.out


@pytest.mark.parametrize("extra", [
    ["--portal-url", "https://secret.invalid"], ["--json", "--json"], ["--config", "secret.csv"],
    ["--token=secret"], ["--help", "secret"], ["--api-url", "https://secret.invalid"]])
def test_unknown_or_repeated_flags_fail_without_leaks(monkeypatch, capsys, extra):
    monkeypatch.setitem(main.__globals__, "check_public", lambda _: pytest.fail("unexpected connection"))
    assert main(["--api-url", API, "--portal-url", PORTAL, *extra]) == 1
    output = capsys.readouterr()
    assert not output.err and "secret" not in output.out and "private-campus" not in output.out


@pytest.mark.parametrize(("case", "state", "status", "hint"), [
    ("ok", "ok", 0, "정상"),
    ("expired", "error", 2, "인증서가 만료"),
    ("renew", "warning", 2, "14일"),
    ("wrong_service", "error", 2, "IDE 서버 주소"),
    ("connection_failure", "error", 2, "DNS"),
])
def test_four_paths_match_the_operator_report(monkeypatch, capsys, case, state, status, hint):
    import time
    calls = []

    def probe(url, kind, timeout):
        calls.append((url, kind, timeout))
        if case == "expired" and kind == "next":
            return dict(code="tls_expired", subject="secret")
        if case == "wrong_service" and kind == "ide_api":
            return dict(code="invalid_response", http_status=200, payload="secret")
        if case == "connection_failure":
            raise OSError("secret")
        expiry = int(time.time()) + (300 if case == "renew" else 45 * 86400)
        return dict(state="ok", code="ok", http_status=200, tls_not_after=expiry, issuer="secret")

    monkeypatch.setattr(operations_public, "probe_health", probe)
    args = ["--api-url", API, "--portal-url", PORTAL.upper() + "/"]
    for format_args in ([], ["--json"]):
        calls.clear()
        assert main([*args, *format_args]) == status
        output = capsys.readouterr()
        assert not output.err and hint in output.out
        assert "private-campus" not in output.out.lower() and "secret" not in output.out
        assert calls == [(PORTAL + "/app/healthz", "next", 3), (PORTAL + "/readyz", "ready", 3),
                         (API + "/readyz", "ready", 3), (API + "/v1/healthz", "ide_api", 3)]
        if format_args:
            assert len(output.out.splitlines()) == 1
            payload = json.loads(output.out)
            assert payload["ok"] is (status == 0)
            assert payload["result"]["schema"] == "autograde-public-check-v1"
            assert payload["result"]["state"] == state
            assert len(payload["result"]["checks"]) == 4


def test_operator_exceptions_are_private_and_ip_literals_work(monkeypatch, capsys):
    calls = []

    def fail(values):
        calls.append(values)
        raise RuntimeError("secret")

    monkeypatch.setitem(main.__globals__, "check_public", fail)
    assert main(["--portal-url", "https://[::1]/", "--api-url", "https://127.0.0.1:8000", "--json"]) == 2
    assert calls == [{"web_public_base_url": "https://[::1]", "public_base_url": "https://127.0.0.1:8000"}]
    output = capsys.readouterr()
    assert not output.err and "secret" not in output.out and "127.0.0.1" not in output.out
    assert json.loads(output.out)["error"] == "check_failed"
