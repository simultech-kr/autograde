"""The AMD64 trial's failure diagnostics cannot change a successful lesson or disclose raw messages."""
import contextlib
from hashlib import sha256
from io import StringIO
import os
from pathlib import Path
import sys
from types import SimpleNamespace

import pytest

if os.name != "posix":
    pytest.skip("Ubuntu trials need private POSIX storage", allow_module_level=True)

saved = sys.path[:]
try:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "isolated/classroom_vm"))
    import check_connection_x86 as run
    import connection_x86_inputs as stage
finally:
    sys.path[:] = saved

PRIOR = "a5655d690a3aab49778f49d5c0be5d62fda45ac3efc34be0cdd71a383e98bbcb"
NEW = "608bd2f53f32a5d0e3e24e9139bab4b4b833e275bf1039fb6c4d2d09d039818a"
LABEL = b'        print("AG-ERROR", type(exc).__name__)'


def test_only_the_failure_handler_differs():
    program = stage.guest()
    at = program.index(b"        if isinstance(exc, RuntimeError):")
    old = program[:at] + program[program.index(LABEL):]
    assert sha256(old).hexdigest() == PRIOR
    assert sha256(program).hexdigest() == NEW
    assert stage._failure_only(old) == program
    for wrong in (b"hello", old + LABEL):
        with pytest.raises(ValueError):
            stage._failure_only(wrong)


@pytest.mark.parametrize("kernel", [None, b"oom-kill: private-path segfault at 666"])
@pytest.mark.parametrize("err,tag", [
    ("\nSIGSEGV", "segfault"), ("npm failed (exit 1)", "npm"),
    ("설치된 Next.js 포털을 시험용 로컬 포트에서 열지 못했습니다.", "next_start"),
    ("Command timed out", "timeout"), ("Next.js 시험 실패", "next_http"),
])
def test_failure_labels_do_not_expose_messages_or_kernel_data(kernel, err, tag):
    def probe(args, **kw):
        assert args == ["dmesg"] and kw == {"capture_output": True, "timeout": 5}
        if not kernel:
            raise OSError("private-path")
        return SimpleNamespace(returncode=0, stdout=kernel)

    original = b"def try_it(exc):\n    try:\n        raise exc\n    except RuntimeError as exc:\n" + LABEL
    env = dict(HOME="mock", os=SimpleNamespace(statvfs=lambda p: SimpleNamespace(f_bavail=57, f_frsize=1 << 20)),
               subprocess=SimpleNamespace(run=probe, SubprocessError=Exception))
    exec(compile(stage._failure_only(original), "fixture", "exec"), env)
    output = StringIO()
    with contextlib.redirect_stdout(output):
        env["try_it"](RuntimeError("private-path opaque-credential" + err))
    text = output.getvalue()
    assert "private-path" not in text and "opaque-credential" not in text and "666" not in text
    assert tag in text and "[trial] free MiB 57" in text and "AG-ERROR RuntimeError" in text
    assert ("[trial] oom 1 segfault 1" in text) is bool(kernel)


def test_only_pinned_diagnostic_diff_is_compatible_for_cleanup():
    inputs = {"other": "b" * 64, "seat_update_guest.py": NEW}
    args = ("standard", Path("/test"))
    files = {"driver": b"same"}
    key = run.retry_key(*args, inputs, files)
    old = dict(inputs, **{"seat_update_guest.py": PRIOR})
    assert run.retry_key(*args, old, files) == key
    assert inputs["seat_update_guest.py"] == NEW
    assert run.retry_key(*args, {**old, "seat_update_guest.py": "0" * 64}, files) != key
    assert run.retry_key(*args, dict(old, other="c" * 64), files) != key
    assert run.retry_key(*args, old, {"driver": b"changed"}) != key
    assert run.retry_key("google", args[1], old, files) != key
    assert run.retry_key(args[0], Path("/other"), old, files) != key
