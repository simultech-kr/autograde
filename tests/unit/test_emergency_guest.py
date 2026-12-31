"""Exercise the replacement guest's input policy without booting or running an installer."""
import ast
from hashlib import sha256
from io import BytesIO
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
    import emergency_guest as guest
finally:
    sys.path[:] = previous


PRIOR = dict(transfer="1"*64, archive="2"*64, proof="3"*64)
FILES = {guest.TOOL: b"test-only"}


@pytest.mark.parametrize("edition", ["standard", "google"])
@pytest.mark.parametrize("prior", [None, PRIOR])
def test_only_the_transfer_channel_changes(edition, prior):
    original = board.controller(FILES, prior, edition)["controller.py"]
    result = guest.adapt(original, edition)
    assert result == guest.adapt(original, edition)
    assert len(result) <= 65536 and b"reference" not in result
    assert result.count(b'"configure-google"') == int(edition == "google")
    assert result.split(b"VAULT =", 1)[0] == original.split(b"VAULT =", 1)[0]
    assert result.split(b"def move():", 1)[1] == original.split(b"def move():", 1)[1]
    assert b'check("source", archive, pin, expect="materials")' in result
    assert b'assert sha256(body).hexdigest() == PINS[item.name]' in result
    assert b'distribution("after")' in result and b'lesson("after")' in result
    assert b'verify["result"]["checks"]["submission_receipts"] == 2' in result
    assert guest.EVENTS[0] == board.move.EVENTS[0]


@pytest.mark.parametrize("change", ["source", "target", "edition", "pin", "extra", "repeat"])
def test_drift_is_rejected(change):
    original = board.controller(FILES, PRIOR, "standard")["controller.py"]
    if change == "repeat":
        original = guest.adapt(original, "standard")
    else:
        original = original.replace({
            "source": b't.add(obj, arcname=name)',
            "target": b'check("target", archive, pin, previous)',
            "edition": b'server-standard',
            "pin": guest.TOOL.encode(),
            "extra": b'REF = VAULT / "reference"',
        }[change], b"drift")
    with pytest.raises(ValueError):
        guest.adapt(original, "standard")


@pytest.mark.parametrize("change", ["none", "duplicate", "unexpected", "folder", "reference", "empty", "link"])
def test_replacement_extracts_only_five_named_regular_files(tmp_path, change):
    # Execute only the standalone unpacking snippet against a synthetic archive.
    # The real VM has already compared the archive to the original host's hash.
    target = ast.parse("def test_guest():\n" + guest._TARGET)
    snippet, = [n.value.value for n in ast.walk(target) if isinstance(n, ast.Assign)
                and any(isinstance(k, ast.Name) and k.id == "script" for k in n.targets)]
    names = ["archive.tar.gz", "source.json", "closure.json", "reserve.json", "lesson.json"]
    if change == "duplicate":
        names[-1] = names[0]
    elif change == "unexpected":
        names.append("extra")
    elif change == "reference":
        names[-1] = "reference/data"
    with tarfile.open(tmp_path / "transfer.tar.gz", "w:gz") as output:
        for name in names:
            item = tarfile.TarInfo(name)
            item.mode = 0o600
            if name == names[-1] and change in ("link", "folder"):
                item.type = tarfile.SYMTYPE if change == "link" else tarfile.DIRTYPE
                item.linkname = "source.json"
            else:
                item.size = 0 if change == "empty" else 1
            output.addfile(item, BytesIO(b"x"))
    vault = tmp_path / "transfer"
    vault.mkdir(mode=0o700)
    result = subprocess.run([sys.executable, "-ISB", "-c", snippet], cwd=tmp_path, timeout=10,
                            stdin=subprocess.DEVNULL, capture_output=True)
    if change == "none":
        assert result.returncode == 0
        assert {p.name for p in vault.iterdir()} == set(names[:-1])
        assert (tmp_path / ".boot-lesson.json").read_bytes() == b"x"
    else:
        assert result.returncode != 0 and not list(vault.iterdir())
        assert not (tmp_path / ".boot-lesson.json").exists()


@pytest.mark.parametrize(("raw", "code"), [
    (b'{"ok":false,"error":"closure","message":"private"}', "closure"),
    (b'{"ok":false,"error":"private"}', "unexpected"),
    (b'{"ok":false,"error":["private"]}', "unexpected"),
    (b"private", "unexpected"),
    (b"private"*4096, "unexpected"),
])
def test_only_allowlisted_error_codes_can_reach_the_console(tmp_path, capsys, raw, code):
    # Replace both the filesystem probe and subprocess invocation with test doubles.
    proc = SimpleNamespace(returncode=1, stdout=raw, stderr=b"private")
    api = SimpleNamespace(run=lambda *a, **kw: proc, DEVNULL=None)
    local = dict(HOME=tmp_path, ROOT=tmp_path, VAULT=tmp_path, USER=(), PY="python", os=os,
                 subprocess=api, json=__import__("json"), sha256=sha256)
    exec(guest._TOOLS, local)
    local["fingerprint"] = lambda name: "0"*64
    with pytest.raises(ValueError, match="Unexpected recovery result"):
        local["recover"]("rehearse", tmp_path, "2"*64, "0"*64)
    captured = capsys.readouterr()
    assert captured.out == "Recovery trial " + code + "\n" and not captured.err
