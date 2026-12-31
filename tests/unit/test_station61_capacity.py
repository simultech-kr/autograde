"""Station capacity uses its authenticated client and synthetic identities only."""
from contextlib import contextmanager
import json
import os
import subprocess
import sys
from types import SimpleNamespace

import pytest

from scripts import station61_capacity as capacity

pytestmark = pytest.mark.skipif(os.name != "posix", reason="private Ubuntu runner requires POSIX paths")


@pytest.fixture
def args(tmp_path):
    root = tmp_path.resolve()
    return ["--media", str(root / "media"), "--work", str(root / "ag-setup-load"),
            "--output", str(root / "report"), "--edition", "standard", "--target", "ubuntu-amd64"]


@pytest.mark.parametrize("extra", [
    [], ["--students", "21"], ["--students", "40", "--students", "20"], ["--students", "20", "--preflight"]
])
def test_malformed_cli_never_echoes_arguments(args, extra):
    child = subprocess.run([sys.executable, "-IB", capacity.__file__, *args, *extra],
                           stdin=subprocess.DEVNULL, capture_output=True, timeout=15)
    assert child.returncode == 1
    assert child.stderr == b""
    assert child.stdout == b'{"ok":false,"code":"usage"}\n'


def summary(opts):
    n = opts.students
    return dict(release="R10.49.61", target=opts.target, edition=opts.edition, students=n,
                synthetic=True, physical_seats=False, external_google_account_tested=False,
                production_approved=False, clean_stop=True, metrics=dict(previous_verified=n, portal_results=2*n),
                refresh=dict(samples=2*n))


def stub_load(monkeypatch, events, fault=""):
    for name in ("autograde", "check_fast_classroom_upgrade"):
        monkeypatch.delitem(sys.modules, name, raising=False)
    if fault == "early":
        monkeypatch.setitem(sys.modules, "autograde", SimpleNamespace(__file__="/checkout/autograde/__init__.py"))

    def load():
        events.append("setup")
        location = ("/checkout" if fault == "wrong_client" else capacity.QA)
        monkeypatch.setitem(sys.modules, "check_fast_classroom_upgrade",
                            SimpleNamespace(__file__=f"{location}/check_fast_classroom_upgrade.py"))

    def run(work, opts):
        events.append("pin")
        wheel = work / ("src" if fault == "wrong_wheel" else "wheel") / "autograde" / "__init__.py"
        wheel.parent.mkdir(parents=True)
        wheel.touch()
        monkeypatch.setitem(sys.modules, "autograde", SimpleNamespace(__file__=str(wheel)))
        if fault != "bypass":
            check.set_up_modules()
        if fault == "repeat":
            check.set_up_modules()
        events.append("waves")
        return summary(opts)

    check = SimpleNamespace(__file__=str(capacity.QA / "check_capacity_release.py"), set_up_modules=load)
    location = "/checkout" if fault == "wrong_driver" else capacity.QA
    driver = SimpleNamespace(__file__=f"{location}/refresh_capacity.py", exercise=run)
    monkeypatch.setitem(sys.modules, "check_capacity_release", check)
    monkeypatch.setitem(sys.modules, "refresh_capacity", driver)
    monkeypatch.setattr(capacity.station, "engine", lambda target, env: events.append("engine"))


@pytest.mark.parametrize("students,target,edition", [("20", "ubuntu-amd64", "standard"), ("40", "ubuntu-arm64", "google")])
def test_capacity_load_under_exclusive_lock_with_pinned_client(args, monkeypatch, students, target, edition):
    events = []
    stub_load(monkeypatch, events)
    args[-3] = edition
    args[-1] = target
    args += ["--students", students]
    opts = capacity.arguments(args)
    monkeypatch.setattr(capacity, "sys", SimpleNamespace(version_info=(3, 12), flags=SimpleNamespace(isolated=True),
                                                       dont_write_bytecode=True, modules=sys.modules))
    monkeypatch.setattr(capacity.os, "getuid", lambda: 1000)
    monkeypatch.setattr(capacity.os, "geteuid", lambda: 1000)
    for check in ("host_check", "paths", "media"):
        monkeypatch.setattr(capacity.station, check, lambda _, name=check: events.append(name))
    monkeypatch.setattr(capacity.station, "tools", lambda: {})

    @contextmanager
    def lock():
        events.append("lock")
        yield
        assert opts.output.exists()
        events.append("unlock")

    monkeypatch.setitem(sys.modules, "institution_guard", SimpleNamespace(exclusive_rehearsal=lock))
    assert capacity.main(args) == {"ok": True, "code": "passed"}
    assert events == ["host_check", "paths", "media", "lock", "pin", "setup", "engine", "waves", "engine", "unlock"]
    assert json.loads(opts.output.read_text()) == summary(opts)


@pytest.mark.parametrize("fault", ["early", "wrong_driver", "wrong_wheel", "wrong_client", "bypass", "repeat"])
def test_driver_provenance_and_setup_cannot_be_bypassed(args, monkeypatch, fault):
    opts = capacity.arguments([*args, "--students", "20"])
    opts.work.mkdir()
    stub_load(monkeypatch, [], fault)
    with pytest.raises(capacity.Stop, match="^qa$"):
        capacity.exercise(opts, {})
    assert not opts.output.exists()


def test_report_can_hold_long_queue_without_overwrite(args):
    opts = capacity.arguments([*args, "--students", "40"])
    report = dict(summary(opts), observations=[1] * 40000)
    capacity.publish(opts, report)
    assert opts.output.stat().st_size > 64 << 10
    with pytest.raises(capacity.Stop, match="^receipt$"):
        capacity.publish(opts, summary(opts))
    assert json.loads(opts.output.read_text()) == report


@pytest.mark.parametrize("alter", [
    dict(physical_seats=True), dict(clean_stop=False), dict(production_approved=True),
    dict(metrics=dict(previous_verified=19, portal_results=40)), dict(refresh=dict(samples=39)),
    dict(target="ubuntu-arm64"), dict(latency=float("nan")), dict(timeline="x" * (1 << 20)),
])
def test_rejects_invalid_capacity_evidence(args, alter):
    opts = capacity.arguments([*args, "--students", "20"])
    with pytest.raises(capacity.Stop, match="^receipt$"):
        capacity.publish(opts, dict(summary(opts), **alter))
    assert not opts.output.exists()
