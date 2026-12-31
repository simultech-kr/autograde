"""Test only the generated controller and isolated doubles, never a host service."""
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import subprocess
import sys
import tarfile
from types import SimpleNamespace

import pytest


if os.name != "posix":
    pytest.skip("Ubuntu guest controller", allow_module_level=True)
previous = sys.path[:]
try:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "isolated/classroom_vm"))
    import check_board_restore as board
    import emergency_guest as emergency
    import vault_guest as guest
finally:
    sys.path[:] = previous


PRIOR = dict(transfer="1"*64, archive="2"*64, proof="3"*64)
FILES = {guest.TOOL: b"test-only", emergency.TOOL: b"other-test"}


def controller(edition, prior):
    return emergency.adapt(board.controller(FILES, prior, edition)["controller.py"], edition)


@pytest.mark.parametrize("edition", ["standard", "google"])
@pytest.mark.parametrize("prior", [None, PRIOR])
def test_original_transfer_guards_and_actual_restoration_still_run(edition, prior):
    original = controller(edition, prior)
    code = guest.adapt(original, edition)
    assert guest.adapt(original, edition) == code and len(code) <= 65536
    assert code.split(b"def second_host():", 1)[1] == original.split(b"def second_host():", 1)[1]
    assert b'assert sha256(body).hexdigest() == PINS[item.name]' in code
    assert b'if not PRIOR:\n        targets[VAULT_TOOL.name] = VAULT_TOOL' in code
    assert code.count(b'"configure-google"') == int(edition == "google")
    assert b"reference" not in code and b'record = recover("reserve"' not in code
    assert b'check("source", archive, pin, expect="materials")' in code
    assert b'assert body == private_bytes(SETUP / name)' in code
    assert b'run("systemctl", "start", JOB, deny=True)' in code
    assert b'system("enable", "--now", TIMER)' in code
    assert guest.EVENTS[1] == emergency.EVENTS[1]


@pytest.mark.parametrize("drift", [
    b'record = recover("reserve"', b't.add(obj, arcname=name, recursive=False)',
    b'Path(SCRIPT).parent.mkdir(mode=0o755)', guest.TOOL.encode(), b"server-standard", b"def first():",
])
def test_unexpected_guest_changes_are_not_silently_replaced(drift):
    with pytest.raises(ValueError):
        guest.adapt(controller("standard", None).replace(drift, b"drift"), "standard")


def test_guest_transmits_only_externally_verified_generation_and_login(tmp_path, capsys):
    generation = tmp_path / "offsite"
    generation.mkdir()
    (generation / "archive.tar.gz").write_bytes(b"verified")
    (generation / "reserve.json").write_bytes(b'{"reserve":true}\n')
    (generation / "source.json").write_bytes(b'{"source":true}\n')
    (generation / "closure.json").write_bytes(b'{"closure":true}\n')
    (generation / "other.json").write_bytes(b"unexpected")
    handover = tmp_path / "lesson.json"
    handover.write_bytes(b"private login")
    ledger = {"archive_sha256": "a"*64, "source_sha256": sha256((generation / "source.json").read_bytes()).hexdigest(),
              "report_sha256": sha256((generation / "reserve.json").read_bytes()).hexdigest()}
    tmp = tmp_path / "archive.tar.gz"
    tmp.write_bytes(b"local copy")
    local = dict(archive=tmp, VAULT=tmp_path, HANDOVER=handover, BytesIO=BytesIO, tarfile=tarfile, sha256=sha256,
                 mark=lambda tag: None, vault_job=lambda: (generation, ledger), private_bytes=Path.read_bytes)
    exec("def send():\n" + guest._SOURCE + "    return data.getvalue(), pin, proof\n", local)
    body, archive, proof = local["send"]()
    assert archive == ledger["archive_sha256"] and proof == ledger["source_sha256"]
    with tarfile.open(fileobj=BytesIO(body), mode="r:gz") as t:
        assert t.getnames() == ["archive.tar.gz", "source.json", "closure.json", "reserve.json", "lesson.json"]
        assert t.extractfile("archive.tar.gz").read() == b"verified"
        assert t.extractfile("lesson.json").read() == handover.read_bytes()
    logged = capsys.readouterr().out.splitlines()
    assert logged == ['[report] source ' + proof + ' {"source":true}',
                      '[recovery] reserve ' + ledger["report_sha256"] + ' {"reserve":true}']
    (generation / "reserve.json").write_bytes(b"modified\n")
    with pytest.raises(AssertionError):
        local["send"]()


def tools(tmp_path):
    local = dict(Path=Path, HOME=tmp_path, SCRIPT=tmp_path / "portal_boot.py", PUBLIC_ERRORS=frozenset(),
                 USER=(), PY="python", json=json)
    exec(guest._TOOLS, local)
    return local


@pytest.mark.parametrize(("raw", "reason"), [
    (b"bad private response", "unexpected"),
    (b'{"ok":false,"error":"storage","message":"private"}', "storage"),
    (b'{"ok":false,"error":["private"]}', "unexpected"),
    (b'{"ok":false,"error":"private"}', "unexpected"),
    (b"private"*10000, "unexpected"),
])
def test_untrusted_diagnostics_are_not_retained(tmp_path, raw, reason, capsys):
    local = tools(tmp_path)
    error = SimpleNamespace(returncode=1, stdout=raw, stderr=b"private stderr")
    local["subprocess"] = SimpleNamespace(run=lambda *args, **kwargs: error, DEVNULL=None)
    with pytest.raises(ValueError):
        local["vault_cli"]("status", "private")
    captured = capsys.readouterr()
    assert captured.out == "Vault trial status " + reason + "\n" and not captured.err


def test_enrollment_probe_uses_synthetic_read_only_course(tmp_path):
    import sqlite3
    local = tools(tmp_path)
    local["PY"] = sys.executable
    local["DATA"] = tmp_path

    def run(python, flags, opt, snippet, database):
        assert (python, flags, opt) == (sys.executable, "-ISB", "-c")
        assert "?mode=ro" in snippet
        return subprocess.run([python, flags, opt, snippet, database], cwd=tmp_path, timeout=10,
                              stdin=subprocess.DEVNULL, capture_output=True, check=True).stdout.decode().strip()

    local["run"] = run
    (tmp_path / ".boot-lesson.json").write_text('{"course":"trial"}')
    db = sqlite3.connect(tmp_path / "state.sqlite3")
    try:
        db.execute("CREATE TABLE platform_enrollments(student_id INT, course_key TEXT, active INT)")
        db.executemany("INSERT INTO platform_enrollments VALUES (?,?,?)",
                       [(2, "trial", 1), (1, "trial", 1), (3, "trial", 0), (4, "other", 1)])
        db.commit()
        assert local["enrollments"]() == sha256(b"[(1,), (2,)]").hexdigest()
        db.execute("UPDATE platform_enrollments SET active=0 WHERE student_id=2")
        db.commit()
        with pytest.raises(subprocess.CalledProcessError):
            local["enrollments"]()
    finally:
        db.close()
