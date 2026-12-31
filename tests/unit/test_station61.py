"""Check the two-file Ubuntu site entry point, including the treatment of private scratch."""
import json
import os
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

if sys.platform not in ("darwin", "linux"):
    pytest.skip("Ubuntu checker uses POSIX descriptors", allow_module_level=True)

from scripts import build_station61 as builder, station61 as field

ASSETS = Path(__file__).resolve().parents[2] / "docs/testing/assets"
EDITIONS = ("standard", "google")


def sample(edition, directory="ubuntu-dr71"):
    return json.loads((ASSETS / directory / (edition + ".json")).read_bytes())


def specification(cpu="arm64"):
    kits = builder.gate.base._compact(builder.release)
    names = {ed: f"{builder.SERVER}-{ed}-ubuntu-{cpu}.zip" for ed in EDITIONS}
    return dict(cpu=cpu, release=builder.VERSION,
                servers={name: dict(edition=ed, sha256=builder.release.DELIVERIES[name]) for ed, name in names.items()},
                capacity=dict(wheel=builder.release.WHEEL, setup=builder.release.SETUP_PIN,
                              kits={ed: kits[f"Autograde-Compact-{ed}-ubuntu-{cpu}.zip"] for ed in EDITIONS}),
                receipts={ed: builder.expected(ed, cpu) for ed in EDITIONS})


@pytest.mark.parametrize("options", [
    "", "--server s", "--preflight", "--verify-result d --server s", "--verify-only --server s --preflight",
    "--server s --preflight --install-grader", "--server s --verify-only --install-grader",
    "--server a --server b --verify-only", "--verify-result a --verify-result b", "--server a --verify-on",
    "--server s --capacity a", "--server s --capacity a --students 21", "--server s --students 40 --rehearse d",
    "--server s --capacity x --capacity y --students 20", "--server s --capacity d --students 20 --students 40",
    "--verify-result d --install-grader", "--server s --rehearse a --rehearse b",
])
def test_no_ambiguous_or_destructive_mode(options, capsys):
    with pytest.raises(SystemExit) as exc:
        field.parse(options.split())
    assert exc.value.code == 2 and capsys.readouterr().err.strip() == field.HINTS["usage"]


@pytest.mark.parametrize("mode", ["--verify-only", "--preflight", "--rehearse new --install-grader",
                                   "--capacity new --students 20", "--capacity new --students 40 --install-grader"])
def test_distinct_operations(mode):
    parsed = field.parse(["--server", "media.zip", *mode.split()])
    assert parsed.server == Path.cwd() / "media.zip"
    assert parsed.install_grader == ("--install-grader" in mode)
    if parsed.capacity:
        assert parsed.students in (20, 40) and parsed.capacity == Path.cwd() / "new"
    assert field.parse(["--verify-result", "report"]).verify_result == Path.cwd() / "report"


@pytest.mark.parametrize("fault", ["none", "alias", "changed", "hardlink", "name"])
def test_incoming_media_is_not_replaced(tmp_path, fault):
    parent = tmp_path.resolve()
    path = parent / "trial.zip"
    spec = dict(release="R10.49.61", servers={path.name: dict(edition="google", sha256=field.digest(b"server"))})
    source = parent / "private.zip"
    source.write_bytes(b"server")
    if fault == "alias":
        path.symlink_to(source)
    elif fault == "hardlink":
        os.link(source, path)
    elif fault == "name":
        path = source
    else:
        path.write_bytes(b"server" if fault == "none" else b"other")
    if fault == "none":
        (parent / "media").mkdir()
        assert field.server(path, spec, parent) == "google"
        assert (parent / "media" / builder.SERVER / path.name).read_bytes() == b"server"
    else:
        with pytest.raises(field.Stop, match="^server$"):
            field.server(path, spec)
    assert source.read_bytes() == b"server"


@pytest.mark.parametrize("issue,permission,expected", [
    ("engine", True, "engine"), ("tools", True, "tools"), ("grader", False, "needs_grader"),
    ("grader", True, None), (None, True, None),
])
def test_only_install_on_verified_missing_image(monkeypatch, issue, permission, expected):
    child = Mock(side_effect=[field.Stop(issue), None] if issue else [None])
    monkeypatch.setattr(field, "child", child)
    missing, grader = Mock(), Mock()
    monkeypatch.setattr(field.base, "missing_image", missing)
    monkeypatch.setattr(field.base, "grader", grader)
    args = ("python", Path("work"), {}, {}, "standard", permission)
    if expected is None:
        field.prepare(*args)
    else:
        with pytest.raises(field.Stop, match="^" + expected + "$"):
            field.prepare(*args)
    install = issue == "grader" and permission
    assert missing.called == (issue == "grader")
    assert [call.args[-1] for call in grader.call_args_list] == (["--verify-only", "--install"] if install else [])
    assert child.call_count == 1 + int(install)


@pytest.mark.parametrize("response,rc", [
    (b'{"ok":true,"ok":false,"code":"grader"}', 1), (b'{"ok":1,"code":"passed"}', 0),
    (b'{"ok":true,"code":"passed","log":"secret"}', 0), (b'{"ok":true,"code":"passed"}', 1),
    (b'{"ok":true,"code":"ready"}', 0), (b'{"ok":false,"code":"capacity_passed"}', 1),
    (b'{"ok":false,"code":"secret"}', 1), (b" " * 513, 0),
])
def test_child_protocol_fails_closed(monkeypatch, response, rc):
    run = Mock(return_value=SimpleNamespace(stdout=response, returncode=rc))
    monkeypatch.setattr(field.subprocess, "run", run)
    with pytest.raises(field.Stop) as exc:
        field.child("py", Path("/work"), {}, dict(cpu="amd64"), "standard", preflight=False, students=40)
    assert str(exc.value) in {"trial", "internal", "receipt"}
    cmd, = run.call_args.args
    assert cmd[-2:] == ["--students", "40"] and cmd[2].name == "station61_capacity.py"


def test_outer_capacity_command_conforms_to_real_web_class_guard(monkeypatch, tmp_path):
    monkeypatch.syspath_prepend(str(ASSETS.parents[2] / "tests/isolated"))
    from institution_capacity import _guard
    from scripts import station61_capacity

    run = Mock(return_value=SimpleNamespace(stdout=b'{"ok":true,"code":"passed"}', returncode=0))
    monkeypatch.setattr(field.subprocess, "run", run)
    for n in (20, 40):
        field.child("py", tmp_path, {}, dict(cpu="arm64"), "standard", preflight=False, students=n)
        command, = run.call_args.args
        opts = station61_capacity.arguments(list(map(str, command[3:])))
        assert opts.work == tmp_path / "ag-setup-load"
        servers = [SimpleNamespace(public_base_url=f"https://127.0.0.1:{port}") for port in (18080, 18081)]
        _guard(*servers, opts.work / "server/data", n)
        with pytest.raises(ValueError):
            _guard(*servers, tmp_path / "run/server/data", n)


@pytest.mark.parametrize("ed", EDITIONS)
@pytest.mark.parametrize("cpu", ["arm64", "amd64"])
def test_detached_receipts_are_not_emulator_results(ed, cpu):
    row, spec = sample(ed), specification(cpu)
    if cpu == "amd64":
        # Only a schema fixture. Software-emulated receipts must retain their own classification.
        row.update(target="ubuntu-amd64", grader=builder.station_media.station.image_for(cpu),
                   kit_sha256=spec["capacity"]["kits"][ed])
    assert field.receipt(field.encode(row), spec, ed) == row
    for changes in (dict(elapsed_seconds=False), dict(elapsed_seconds=-1), dict(tcg=True), dict(restored=1),
                    dict(kit_sha256="0" * 64), dict(production_approved=True), dict(previous_best=60)):
        with pytest.raises(field.Stop, match="^receipt$"):
            field.receipt(field.encode(row | changes), spec, ed)


@pytest.mark.parametrize("artifact", ["RESULT.html", "receipt.json", "verified.json", "summary.json", "extra", "pin"])
@pytest.mark.parametrize("directory", ["ubuntu-dr71", "ubuntu-68/capacity40"])
def test_recheck_requires_same_checker_and_complete_report(tmp_path, artifact, directory):
    folder, spec = tmp_path.resolve(), specification()
    row, pin = sample("standard", directory), "d" * 64
    for name, data in field.outputs(row, spec, pin).items():
        field.write(folder / name, data)
    assert field.recheck(folder, spec, pin) == "standard"
    if artifact == "pin":
        pin = "e" * 64
    else:
        with (folder / artifact).open("ab") as out:
            out.write(b"X")
    with pytest.raises(field.Stop, match="^receipt$"):
        field.recheck(folder, spec, pin)


@pytest.mark.parametrize("failure", ["none", "trial", "write", "replaced"])
def test_scratch_cleanup_follows_only_verified_artifacts(monkeypatch, tmp_path, failure):
    # Use the real directory-descriptor guards against a private pytest sandbox on either POSIX host.
    home = tmp_path.resolve()
    result, scratch = home / "report", home / "ag-test"
    real_open = os.open

    def open_local(path, *args, **kwargs):
        return real_open(home if path == "/tmp" else path, *args, **kwargs)

    def make_local(*, prefix, dir):
        assert dir == "/tmp" and prefix == "ag-"
        scratch.mkdir(mode=0o700)
        return str(scratch)

    def run_trial(*args, **kwargs):
        (scratch / "result.json").write_bytes(field.encode(sample("standard")))
        if failure == "trial":
            raise field.Stop("trial")
        if failure == "replaced":
            scratch.rename(home / "moved")
            scratch.mkdir(mode=0o700)
            (scratch / "result.json").write_bytes(field.encode(sample("standard")))
            (scratch / "unknown").write_text("unchanged")

    monkeypatch.setattr(field.os, "open", open_local)
    monkeypatch.setattr(field, "mkdtemp", make_local)
    monkeypatch.setattr(field.sys, "flags", SimpleNamespace(isolated=True, no_site=True))
    monkeypatch.setattr(field.sys, "dont_write_bytecode", True)
    monkeypatch.setattr(field.os, "getuid", lambda: 1000)
    monkeypatch.setattr(field.os, "geteuid", lambda: 1000)
    monkeypatch.setattr(field, "prepare", Mock())
    monkeypatch.setattr(field.base, "prerequisites", Mock())
    monkeypatch.setattr(field.base, "engine", Mock())
    monkeypatch.setattr(field.base, "qa_python", Mock(return_value="py"))
    monkeypatch.setattr(field, "program", Mock(return_value="e" * 64))
    monkeypatch.setattr(field, "server", Mock(return_value="standard"))
    monkeypatch.setattr(field, "child", run_trial)
    if failure == "write":
        monkeypatch.setattr(field, "write", Mock(side_effect=OSError("full")))
    options = field.parse(["--server", str(home / "server.zip"), "--rehearse", str(result), "--json"])
    args = options, specification(), home / "test.pyz"
    if failure == "none":
        assert field.run(*args) == ("passed", "standard")
        assert not scratch.exists() and json.loads((result / "summary.json").read_bytes())["scratch_removed"] is True
    else:
        with pytest.raises(field.Stop, match={"write": "receipt", "trial": "trial", "replaced": "cleanup"}[failure]):
            field.run(*args)
        assert (scratch / "result.json").exists() and not (result / "summary.json").exists()
        if failure == "replaced":
            assert (scratch / "unknown").read_text() == "unchanged" and (home / "moved/result.json").is_file()


@pytest.mark.parametrize("cpu", ["arm64", "amd64"])
def test_isolated_program_from_real_media(tmp_path, cpu):
    media = os.environ.get("AUTOGRADE_SOURCE_TEST_KITS")
    if not media or sys.version_info[:2] != (3, 12) or not os.getuid():
        pytest.skip("Use the private source kits on an unprivileged Python 3.12 host")
    folder, media = tmp_path.resolve(), Path(media)
    spec, program, _ = builder.kit(media, cpu)
    path = folder / spec["file"]
    field.write(path, program)
    pin = field.digest(program)
    assert field.program(path, spec) == pin

    def call(*args):
        proc = subprocess.run([sys.executable, "-ISB", path, "--json", *args], cwd=folder,
                              capture_output=True, timeout=45, check=False)
        status = json.loads(proc.stdout)
        assert not proc.stderr and proc.returncode == int(not status["ok"])
        assert status["production_approved"] is status["signed"] is status["external_google_account_tested"] is False
        return status["code"]

    for name in spec["servers"]:
        assert call("--server", media / builder.SERVER / name, "--verify-only") == "verified"
    if cpu == "arm64":
        for prefix in ["ubuntu-dr71", "ubuntu-68/capacity40"]:
            result = folder / Path(prefix).name
            result.mkdir()
            for name, raw in field.outputs(sample("google", prefix), spec, pin).items():
                field.write(result / name, raw)
            assert call("--verify-result", result) == "rechecked"
            (result / "RESULT.html").write_bytes(b"tampered")
            assert call("--verify-result", result) == "receipt"
    wrong = folder / next(iter(spec["servers"]))
    wrong.write_bytes(b"changed")
    assert call("--server", wrong, "--verify-only") == "server"
