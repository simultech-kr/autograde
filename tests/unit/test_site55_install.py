"""Mac .55 install harness checks with simulated Nginx, setup and seat subprocesses only."""
from contextlib import contextmanager, nullcontext
from datetime import timedelta
from hashlib import sha256
from importlib.util import module_from_spec, spec_from_file_location
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import time
from types import SimpleNamespace

import pytest


if sys.platform not in ("darwin", "linux"):
    pytest.skip("Institutional install fixtures use POSIX paths", allow_module_level=True)

ROOT = Path(__file__).resolve().parents[2]
SPEC = spec_from_file_location("site55_check", ROOT / "tests/isolated/check_site55_install.py")
site = module_from_spec(SPEC)
SPEC.loader.exec_module(site)


@pytest.fixture
def case(tmp_path, monkeypatch):
    base = tmp_path.resolve()
    media = base / "media"
    media.mkdir()
    tool = base / site.APPLICATION
    tool.write_bytes(b"not executable")
    c = SimpleNamespace(base=base, events=[], fault=None, copies={}, portal="https://127.0.0.1:49201",
                        api="https://127.0.0.1:49202", context=object(), running=None, visit=None)
    c.args = SimpleNamespace(media=media, edition="standard", tool=tool, sha256=sha256(tool.read_bytes()).hexdigest(),
                             output=base / "new-results")
    c.command = ["--media", str(media), "--tool", str(tool), "--sha256", c.args.sha256,
                 "--edition", "standard", "--output", str(c.args.output)]
    monkeypatch.setenv("SSL_CERT_FILE", "private-host-ca")
    monkeypatch.setenv("HTTPS_PROXY", "private-host-proxy")
    monkeypatch.setattr(site.app, "exclusive_rehearsal", nullcontext)
    monkeypatch.setattr(site.app.upgrade, "host", lambda: "macos-arm64")
    monkeypatch.setattr(site, "TemporaryDirectory", lambda **kw: TemporaryDirectory(dir=base))

    def issue(stage):
        normal = stage.name == "seat-tls"
        assert site.classroom_https.timedelta(hours=2) == (timedelta(days=30) if normal else timedelta(hours=2))
        assert site.classroom_https.timedelta(minutes=5) == timedelta(minutes=5)
        (stage / "ca.pem").write_text("normal" if normal else "two-hour")
        return c.context if normal else object()

    def inputs(folder, work, number, edition, target):
        assert folder == media and number == 55 and target == "macos-arm64"
        tools = work / "Autograde-Server-Operations-R10.49.55"
        tools.mkdir()
        (tools / "START.html").write_bytes(b"test setup page")
        return edition

    @contextmanager
    def proxy(root, config, env, web):
        assert c.running is None
        assert Path(env["SSL_CERT_FILE"]).read_text() == "two-hour"
        assert web.public_base_url == c.portal
        seat = web.demo_tls_context is c.context
        if seat:
            assert config.parent == root.parent.parent / "seat-tls"
            updated = c.nginx
            for name in ("leaf.pem", "leaf.key"):
                updated = updated.replace(str(root.parent / name), str(config.parent / name))
            assert config.read_text() == updated
        else:
            assert config == root / "config/nginx.conf" and config.read_text() == c.nginx
        c.running = "seat" if seat else "original"
        c.events.append(c.running)
        try:
            yield
        finally:
            c.running = None

    def run_trial(stage, edition):
        # Keep app.trial and its two account hook scopes real, but replace all external operations.
        print("private console details", file=sys.stderr)
        os.write(2, b"private native output\n")
        report = json.loads((ROOT / f"docs/testing/assets/portal55/mac-install/{edition}.json").read_bytes())
        report["page_sha256"] = sha256(b"test setup page").hexdigest()
        c.original_report = report
        c.account = report.pop("account_checks")
        root = stage / "s"
        (root / "config").mkdir(parents=True)
        env = {"SSL_CERT_FILE": str(stage / "ca.pem"), "DOCKER_HOST": "private-host-docker"}
        web = SimpleNamespace(public_base_url=c.portal, demo_tls_context=site.app.install._certificate(stage))
        for index in range(2):
            if index and c.fault == "missing":
                break
            api = c.api
            if index and c.fault == "api":
                api = "https://127.0.0.1:49205"
            if c.fault == "offsite":
                api = "https://example.invalid:49202"
            if c.fault == "same":
                api = c.portal
            profile = dict(web_url=c.portal, api_url=api)
            (root / "deployment.json").write_text(json.dumps(profile))
            config = root / "config/nginx.conf"
            c.nginx = "".join(
                f'listen {url[8:]} ssl;\nssl_certificate "{stage}/leaf.pem";\nssl_certificate_key "{stage}/leaf.key";\n'
                for url in (c.portal, api))
            if c.fault == "listener":
                c.nginx += "listen 443 ssl;\n"
            config.write_text(c.nginx)
            if index and c.fault == "ca":
                (stage.parent / "seat-tls/ca.pem").write_text("other CA")
            if index and c.fault == "tool":
                (stage.parent / "seats" / site.APPLICATION).write_text("other tool")
            with site.app.install._proxy(root, config, env, web):
                assert c.running == "original" and config.read_text() == c.nginx
                if index:
                    site.app.install.verify_recovered(None, web, api, inspect_admin=lambda *a: None)
                    site.app.install._portal_navigation(root, None, None, "synthetic")
        if c.fault == "trial":
            report["extra"] = "private data"
        return report

    def run(cmd, env, cwd, timeout, stdin, stdout, stderr):
        assert cmd[:3] == [sys.executable, "-ISB", cwd / site.APPLICATION]
        assert cmd[3:7] == ["--portal-url", c.portal, "--api-url", c.api] and cmd[-1] == "--json"
        assert cmd[7] == "--visit"
        c.visit = c.visit or cmd[8]
        assert cmd[8] == c.visit
        assert Path(env["SSL_CERT_FILE"]).read_text() == "normal"
        assert "DOCKER_HOST" not in env and "HTTPS_PROXY" not in env
        assert env["HOME"] == str(cwd) == env["TMPDIR"] and os.environ["SSL_CERT_FILE"] == "private-host-ca"
        assert timeout == 120 and stdin == stderr == subprocess.DEVNULL and stdout == subprocess.PIPE
        if cmd[9] == "--compare":
            assert c.running is None and cmd[10:12] == [cwd / "seat-A.json", cwd / "seat-B.json"]
            c.events.append("compare")
            rows = site.receipt.compare(*map(site.receipt.read, cmd[10:12]), visit=c.visit,
                                        portal=c.portal, api=c.api, now=int(time.time()))
            response = dict(action="compare", release=site.VERSION, checks=rows, passed=True, production_approved=False)
            if c.fault == "changed":
                cmd[10].write_text("private changed output")
            if c.fault == "compare":
                response["passed"] = False
            return SimpleNamespace(returncode=0, stdout=site.receipt.encode(response))
        assert c.running == "seat" and cmd[9] == "--seat" and cmd[11] == "--report"
        seat, path = cmd[10], cmd[12]
        c.events.append(seat)
        assert path == cwd / f"seat-{seat}.json" and not path.exists()
        checks = dict.fromkeys(site.LABELS, "ok")
        if c.fault == "warning":
            checks["public_api"] = "certificate_warning"
        data = site.receipt.create(c.visit, seat, c.portal, c.api, checks, int(time.time()))
        if seat == "B":
            if c.fault == "run":
                data["run"] = json.loads(c.copies["A"])["run"]
            elif c.fault == "extra":
                data["secret"] = "private data"
            elif c.fault == "time":
                data["checked_at"] -= 10
            elif c.fault == "target":
                data["target"] = "0" * 64
            elif c.fault == "approval":
                data["production_approved"] = True
            elif c.fault == "fail":
                raise RuntimeError("private failure details")
        raw = site.receipt.encode(data)
        path.write_bytes(raw)
        c.copies[seat] = raw
        return SimpleNamespace(returncode=int(c.fault == "exit"), stdout=raw if c.fault != "stdout" else b"private")

    monkeypatch.setattr(site.classroom_https, "_certificate", issue)
    monkeypatch.setattr(site.app.install, "_certificate", issue)
    monkeypatch.setattr(site.app, "inputs", inputs)
    monkeypatch.setattr(site.app.install, "run_trial", run_trial)
    monkeypatch.setattr(site.app.install, "_proxy", proxy)
    monkeypatch.setattr(site.app.install, "_portal_navigation", lambda *args, **kwargs: {})
    monkeypatch.setattr(site.app.install, "verify_recovered",
                        lambda *args, inspect_admin: inspect_admin(None, None))
    monkeypatch.setattr(site.app.accounts, "probes", lambda *args: c.account["starts"][0])
    monkeypatch.setattr(site.app.accounts, "administrator", lambda *args: c.account["admin"])
    monkeypatch.setattr(site.app.accounts, "verify_teacher", lambda teacher: None)
    monkeypatch.setattr(site, "subprocess", SimpleNamespace(run=run, DEVNULL=subprocess.DEVNULL, PIPE=subprocess.PIPE))
    return c


@pytest.mark.parametrize("edition", ["standard", "google"])
def test_normal_seat_then_short_lived_issuer_on_each_original_listener(case, edition):
    case.args.edition = edition
    results = site.trial(case.args, case.base)
    assert case.events == ["seat", "A", "original", "seat", "B", "original", "compare"]
    assert list(results) == ["trial.json", "seat-A.json", "seat-B.json"]
    assert results["trial.json"] == case.original_report
    assert results["trial.json"]["portal_and_api_history"] == [60, 100, 60]
    assert results["seat-A.json"]["target"] == results["seat-B.json"]["target"]
    assert results["seat-A.json"]["run"] != results["seat-B.json"]["run"]
    assert site.classroom_https.timedelta is timedelta and os.environ["SSL_CERT_FILE"] == "private-host-ca"
    assert case.running is None


@pytest.mark.parametrize("issue", ["api", "same", "offsite", "listener", "ca", "tool", "trial", "missing",
                                  "run", "extra", "time", "target", "approval", "fail", "exit", "stdout",
                                  "compare", "changed", "warning"])
def test_incorrect_or_unpaired_evidence_never_succeeds_and_hooks_are_restored(case, issue):
    case.fault = issue
    proxy, original_path = site.app.install._proxy, sys.path
    expected = {"missing": AssertionError, "fail": RuntimeError,
                "warning": site.SeatError, "compare": site.SeatError}.get(issue, ValueError)
    with pytest.raises(expected):
        site.trial(case.args, case.base)
    assert site.classroom_https.timedelta is timedelta and site.app.install._proxy is proxy
    assert sys.path is original_path and case.running is None
    assert os.environ["SSL_CERT_FILE"] == "private-host-ca"
    assert not case.args.output.exists()


@pytest.mark.parametrize("issue", ["sha256", "name", "symlink", "hardlink"])
def test_only_the_pinned_ordinary_tool_can_run(case, issue):
    tool = case.args.tool
    if issue == "name":
        case.args.tool = tool.rename(tool.with_name("Autograde-Seats-R10.49.54.pyz"))
    elif issue == "sha256":
        case.args.sha256 = sha256(b"other").hexdigest()
    elif issue == "symlink":
        tool.symlink_to(tool.rename(tool.with_name("other.pyz")))
    else:
        os.link(tool, tool.with_name("other.pyz"))
    with pytest.raises(ValueError):
        site.trial(case.args, case.base)
    assert case.events == []


@pytest.mark.parametrize("issue", [None, "warning", "extra", "fail", "compare"])
def test_cli_returns_only_fixed_codes_and_private_canonical_files(case, monkeypatch, capfd, issue):
    case.fault = issue
    monkeypatch.setattr(site, "sys", SimpleNamespace(executable=sys.executable, path=sys.path, stderr=sys.stderr,
                                                   version_info=(3, 12),
                                                   flags=SimpleNamespace(isolated=True, dont_write_bytecode=True)))
    monkeypatch.setattr(site, "os", SimpleNamespace(**{**vars(os), "getuid": lambda: 1000, "geteuid": lambda: 1000}))
    assert site.main(case.command) == int(issue is not None)
    out, err = capfd.readouterr()
    for secret in ("private", case.portal, case.api, case.visit, str(case.base)):
        assert secret not in out + err
    if issue:
        assert not case.args.output.exists()
        if issue == "warning":
            assert json.loads(err)["code"] == "certificate_warning"
        return
    assert json.loads(out)["physical_seats"] is False
    assert case.args.output.stat().st_mode & 0o077 == 0
    assert sorted(p.name for p in case.args.output.iterdir()) == ["seat-A.json", "seat-B.json", "trial.json"]
    for seat, raw in case.copies.items():
        assert site.receipt.read(case.args.output / f"seat-{seat}.json") == raw
    assert json.loads((case.args.output / "trial.json").read_bytes()) == case.original_report
    assert site.main(case.command) == 1
    assert case.events.count("compare") == 1


@pytest.mark.parametrize("origins", [
    (),
    ("https://127.0.0.1:21111", "https://127.0.0.1:21111"),
    ("https://example.test:20010", "https://127.0.0.1:20000"),
    ("https://127.0.0.1:443", "https://127.0.0.1:20000"),
])
def test_rehearsal_shutdown_probe_accepts_only_two_private_listeners(monkeypatch, origins):
    monkeypatch.setattr(site, "check_ports", lambda: None)
    with pytest.raises(ValueError):
        site._check_shutdown(origins)


def test_rehearsal_shutdown_requires_no_remaining_listener(monkeypatch):
    import socket

    seen = []
    monkeypatch.setattr(site, "check_ports", lambda: seen.append(True))
    with socket.socket() as first, socket.socket() as second:
        for listener in (first, second):
            listener.bind(("127.0.0.1", 0))
            listener.listen()
        origins = tuple(f"https://127.0.0.1:{s.getsockname()[1]}" for s in (first, second))
        with pytest.raises(OSError):
            site._check_shutdown(origins)
        first.close()
        with pytest.raises(OSError):
            site._check_shutdown(origins)
    site._check_shutdown(origins)
    assert seen == [True] * 3
