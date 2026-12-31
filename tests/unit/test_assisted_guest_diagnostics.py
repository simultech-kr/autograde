"""Failure diagnostics may identify a failed check but may not print its payload."""
from hashlib import sha256
import json
import os
from pathlib import Path
import sys
from types import SimpleNamespace

import pytest

if os.name != "posix":
    pytest.skip("POSIX guest diagnostics", allow_module_level=True)

ROOT = Path(__file__).resolve().parents[2]
saved = sys.path[:]
try:
    sys.path.insert(0, str(ROOT / "tests/isolated/classroom_vm"))
    import check_assisted_ubuntu as host
finally:
    sys.path[:] = saved


@pytest.mark.parametrize("verb,code,out,err,labels", [
    ("check", 2, b'{"result":{"internal":{"next":false,"name":"test"},"https":{"api":true,"student_portal":false}}}',
     b"", ["[deploy] check exit 2", "[deploy] internal next failed", "[deploy] https student_portal failed"]),
    ("install", 1, b"private", b"SIGSEGV private", ["[deploy] install exit 1", "[deploy] category SIGSEGV"]),
    ("check", 2, b"private", b"private", ["[deploy] check exit 2"]),
    ("check", 2, b'{"result":{"https":{"private":false,"web":0}}}', b"", ["[deploy] check exit 2"]),
    ("private", 2, b"", b"", []),
    ("check", 0, b"", b"", []),
])
def test_only_fixed_labels(verb, code, out, err, labels, capsys):
    proc = SimpleNamespace(stdout=out, stderr=err, returncode=code)
    driver = {"tests/isolated/check_rubric_installation.py":
              b"def deploy():\n        if proc.returncode and not denied:\n            raise RuntimeError('stop')\n"}
    program = host.inputs.diagnostic_guest(host.inputs.guest("amd64"))
    patch = program.decode().split("    client = ", 1)[1].split('    python, *_ = tools["trial"]._driver', 1)[0]
    exec("if True:\n    client = " + patch, dict(driver=driver))
    env = dict(verb=verb, proc=proc, denied=False, json=json)
    exec(next(iter(driver.values())), env)
    if code:
        with pytest.raises(RuntimeError, match="stop"):
            env["deploy"]()
    else:
        env["deploy"]()
    assert capsys.readouterr().out.splitlines() == labels


def test_exact_patch_only_is_compatible_for_google_retry():
    vm = host.amd64()
    before = host.inputs.guest("amd64")
    after = host.inputs.diagnostic_guest(before)
    with pytest.raises(ValueError):
        host.inputs.diagnostic_guest(before + b" ")
    def key(edition, guest, extra="x"):
        return vm.retry_key(edition, "work", {"seat_update_guest.py": sha256(guest).hexdigest(), "app": extra}, {})
    assert key("google", before) == key("google", after)
    assert key("standard", before) != key("standard", after)
    assert key("google", before) != key("google", after + b" ")
    assert key("google", before) != key("google", after, "y")
