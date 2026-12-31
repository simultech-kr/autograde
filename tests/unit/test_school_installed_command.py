"""Exercise the single-observation Installed-Pack command with synthetic package rows."""
from io import StringIO
import json
from pathlib import Path
import signal
import sys
from types import SimpleNamespace

import pytest

if sys.platform not in ("darwin", "linux"):
    pytest.skip("POSIX installation tools only", allow_module_level=True)

from scripts.school_installed import command


@pytest.fixture
def lab(tmp_path, monkeypatch):
    base = tmp_path.resolve()
    source = base / "installation"
    tool = base / "tool" / "Installed-Pack.pyz"
    source.mkdir()
    tool.parent.mkdir()
    tool.touch()
    app = dict(name="school-autograde", ecosystem="python", version="1", status="present",
               path="lib/python3.12/site-packages/school-autograde.dist-info",
               license="", manifest_sha256="a"*64, first_party=True, dev=False, optional=False)
    row = dict(app, ecosystem="npm", name="sample", path="node_modules/sample", first_party=False)
    spec = dict(edition="standard", target="macos-arm64", installer="1"*64, reference="2"*64,
                python={}, npm={"node_modules/sample": ["1", False]})
    state = SimpleNamespace(base=base, site=SimpleNamespace(RELEASE="3d1ca87cd4ba"), source=source,
                            dest=base / "점검 결과", tool=tool, rows=[app, row], spec=spec, reads=0)
    def inspect(root, site, profiles):
        assert root == source and site == state.site and profiles == {}
        state.reads += 1
        return state.rows, spec

    def run(*args, prompt=False):
        monkeypatch.setattr(sys, "argv", [str(tool), *([] if prompt else ["--root", str(source)]),
                                         *map(str, args)])
        return command.main(state.site, {})

    monkeypatch.setattr(command, "_eligible", lambda: True)
    monkeypatch.setattr(command.packages, "inspect", inspect)
    state.run = run
    return state


@pytest.mark.parametrize("prompt", [True, False])
def test_pair_uses_same_observation_and_formats(lab, monkeypatch, capsysbinary, prompt):
    monkeypatch.setattr(sys, "stdin", StringIO(str(lab.source) + "\n"))
    before = signal.getsignal(signal.SIGALRM)
    assert lab.run("--save", lab.dest, prompt=prompt) == 0
    assert signal.getsignal(signal.SIGALRM) == before and lab.reads == 1
    out, err = capsysbinary.readouterr()
    assert bool(err) == prompt
    assert out == (lab.dest / "review.json").read_bytes()
    assert json.loads(out)["code"] == "ok"
    assert out == command.inspection.encode(json.loads(out))
    cdx = (lab.dest / "installed.cdx.json").read_bytes()
    assert cdx == command.packages.report.encode(command.packages.inventory(lab.rows, lab.spec, lab.site.RELEASE))
    assert set(p.name for p in lab.dest.iterdir()) == {"review.json", "installed.cdx.json"}
    assert all(p.stat().st_mode & 0o077 == 0 for p in [lab.dest, *lab.dest.iterdir()])
    assert str(lab.base).encode() not in out + cdx


def test_no_legacy_mode_changes(lab, capsysbinary):
    assert lab.run() == 0
    assert json.loads(capsysbinary.readouterr().out)["code"] == "ok"
    assert lab.run("--cyclonedx") == 0
    assert json.loads(capsysbinary.readouterr().out)["specVersion"] == "1.6"
    assert lab.reads == 2 and not lab.dest.exists()


def test_differences_never_create_a_cyclonedx_file(lab, capsysbinary):
    lab.rows[1]["status"] = "mismatch"
    assert lab.run("--save", lab.dest) == 1
    assert list(lab.dest.iterdir()) == [lab.dest / "review.json"]
    out, _ = capsysbinary.readouterr()
    assert out == (lab.dest / "review.json").read_bytes() and json.loads(out)["code"] == "difference"
    assert lab.run("--cyclonedx") == 1 and not capsysbinary.readouterr().out


@pytest.mark.parametrize("args", [("--save",), ("--save", "/one", "--save", "/two"),
                                   ("--root", "/again"), ("--save", "/one", "--cyclonedx"),
                                   ("--cyclonedx", "--cyclonedx"), ("--sa", "/short"),
                                   ("--extra", "not-for-stderr")])
def test_cli_usage_errors_never_invoke_reader(lab, capsysbinary, args):
    with pytest.raises(SystemExit) as exc:
        lab.run(*args)
    assert exc.value.code == 2 and lab.reads == 0
    out, err = capsysbinary.readouterr()
    assert not out and b"not-for-stderr" not in err


@pytest.mark.parametrize("where", ["exists", "site", "tool", "relative", "parent", "alias", "broken"])
def test_unsafe_output_rejected_before_scan(lab, where, capsysbinary):
    dest = lab.dest
    if where == "exists":
        dest.mkdir()
    elif where == "site":
        dest = lab.source / "work"
    elif where == "tool":
        dest = lab.tool.parent / "work"
    elif where == "relative":
        dest = Path("relative")
    elif where == "parent":
        dest = lab.source / "../sibling"
    elif where == "alias":
        (lab.base / "alias").symlink_to(lab.base)
        dest = lab.base / "alias/another"
    elif where == "broken":
        dest.symlink_to(lab.base / "missing")
    assert lab.run("--save", dest) == 2
    assert not capsysbinary.readouterr().out and lab.reads == 0


def test_output_appears_while_observing(lab, monkeypatch, capsysbinary):
    def scan(*args):
        lab.dest.mkdir()
        (lab.dest / "original").write_bytes(b"untouched")
        return lab.rows, lab.spec
    monkeypatch.setattr(command.packages, "inspect", scan)
    assert lab.run("--save", lab.dest) == 2
    assert not capsysbinary.readouterr().out
    assert list(lab.dest.iterdir()) == [lab.dest / "original"]
    assert (lab.dest / "original").read_bytes() == b"untouched"


@pytest.mark.parametrize("exception", [OSError("private-folder"), ValueError("private-folder"),
                                      KeyboardInterrupt(), command.packages.Stopped("timeout")])
def test_aborted_inspection_has_no_report_or_paths(lab, monkeypatch, capsysbinary, exception):
    def abort(*args):
        raise exception
    monkeypatch.setattr(command.packages, "inspect", abort)
    assert lab.run("--save", lab.dest) == 2
    out, err = capsysbinary.readouterr()
    assert err and not out and b"private-folder" not in err and not lab.dest.exists()


def test_no_output_after_partial_write(lab, monkeypatch, capsysbinary):
    def abort(fd):
        raise OSError
    monkeypatch.setattr(command.inspection.os, "fsync", abort)
    assert lab.run("--save", lab.dest) == 2
    assert not capsysbinary.readouterr().out and not lab.dest.exists()
    assert not list(lab.base.glob(".inspection-*"))
