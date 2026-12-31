"""Validate the isolated source and guest receipts without boot, Docker or service operations."""
from hashlib import sha256
import json
import os
from pathlib import Path
import runpy
from types import SimpleNamespace

import pytest

if os.name != "posix":
    pytest.skip("The isolated ARM64 field guest requires POSIX", allow_module_level=True)

FILE = Path(__file__).resolve().parents[1] / "isolated/classroom_vm/practice/field_engine_guest.py"


def test_only_the_vm_builder_can_provide_inputs():
    guest = runpy.run_path(str(FILE))
    assert guest["PINS"] is None
    with pytest.raises(ValueError, match="Guest check failed"):
        guest["guard"]()
    assert guest["DISK_SIZE"] == 1048576
    assert guest["HEADER"] == b"Autograde field engine QA\n"
    assert guest["CAP"] == 1536 << 20
    assert "PATH=/opt/node/bin:/usr/bin:/bin:/usr/sbin:/sbin" in guest["user"]("nginx")


@pytest.mark.parametrize("change", [
    "valid", "alias", "hardlink", "missing", "unexpected", "oversize", "failed", "unfinished", "approved", "owner",
])
def test_report_files_are_ordinary_complete_records_from_the_guest_account(tmp_path, monkeypatch, change):
    guest = runpy.run_path(str(FILE))
    folder = tmp_path.resolve() / "standard"
    folder.mkdir()
    record = dict(passed=change != "failed", scratch_removed=change != "unfinished",
                  production_approved=change == "approved")
    (folder / "summary.json").write_text(json.dumps(record))
    (folder / "verified.json").write_text("{}")
    html = folder / "RESULT.html"
    if change in ("alias", "hardlink"):
        other = tmp_path / "other"
        other.write_text("separate report")
        (html.symlink_to if change == "alias" else html.hardlink_to)(other)
    elif change != "missing":
        html.write_text("x" * ((256 << 10) + 1) if change == "oversize" else "report")
    if change == "unexpected":
        (folder / "work-data").mkdir()

    # Keep the host's actual aliases, link counts, types and sizes. Simulate only the guest account ID.
    original = Path.stat

    def guest_stat(path, **kwargs):
        meta = original(path, **kwargs)
        if path == folder or path.parent == folder:
            uid = 0 if change == "owner" and path == html else 1000
            return SimpleNamespace(st_uid=uid, st_mode=meta.st_mode, st_size=meta.st_size, st_nlink=meta.st_nlink)
        return meta

    with monkeypatch.context() as context:
        context.setattr(Path, "stat", guest_stat)
        if change != "valid":
            with pytest.raises(ValueError, match="Guest check failed"):
                guest["evidence"](folder)
            return
        observed, hashes = guest["evidence"](folder)
    assert observed == record
    assert hashes == {path.name: sha256(path.read_bytes()).hexdigest() for path in folder.iterdir()}


def test_trial_diagnostics_never_print_child_output(monkeypatch, tmp_path, capsys):
    guest = runpy.run_path(str(FILE))
    namespace = guest["exercise"].__globals__
    monkeypatch.setitem(namespace, "HOME", tmp_path)
    result = SimpleNamespace(returncode=1, stdout=b"private-session-value\n", stderr=b"engine Traceback: secret")
    monkeypatch.setitem(namespace, "run", lambda *args, **kw: result)
    with pytest.raises(ValueError, match="Field command failed"):
        guest["exercise"]("google")
    assert capsys.readouterr().out.splitlines() == [
        "[FIELD] google trial", "[FIELD] google trial failed rc=1", "[FIELD] diagnostic engine",
    ]
