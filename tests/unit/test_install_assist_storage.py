"""Check the QA setup without starting Docker, building a server or creating VM disks."""
import os
from pathlib import Path
import subprocess
import sys

import pytest

if os.name != "posix":
    pytest.skip("POSIX QA builder", allow_module_level=True)

HERE = Path(__file__).resolve().parents[1] / "isolated/classroom_vm"
sys.path.insert(0, str(HERE))
try:
    import unmounted_prepare as sources
finally:
    sys.path.pop(0)


def test_unmounted_builder_no_shared_directories_or_socket():
    original = (HERE / "prepare.sh").read_bytes()
    code = sources.builder(original)
    subprocess.run(["bash", "-n"], input=code, check=True)
    assert b'--network none' in code and b'--rm --pull=never' in code
    assert b'-v "$' not in code and b'--mount' not in code and b'docker.sock' not in code
    assert b'engine export "$builder"' in code and b'--strict --status' in code
    assert b'engine image rm --no-prune' in code
    with pytest.raises(ValueError):
        sources.builder(original + b"\n")


def test_builder_stdin_boundaries_and_input_change(tmp_path):
    shell = sources.STREAM.split('"$image" /bin/bash -ec \'')[1].split("' pack")[0]
    staging = tmp_path.resolve()
    shell = shell.replace('/helpers', './helpers').replace('/inputs', './inputs')
    shell = shell.replace("exec /bin/bash ./helpers/assemble", "cat")
    files = {"helpers/assemble": b"abc", "helpers/ag-init": b"a"*8189, "helpers/ag-trial": b"b"*65537,
             "inputs/node.tgz": bytes(range(256))*200}
    args = [value for data in files.values() for value in (str(len(data)), sources.sha256(data).hexdigest())]
    data = b"".join(files.values()) + b"ubuntu-bytes"
    cmd = ["bash", "-ec", shell, "pack", *args]
    if sys.platform == "darwin":
        # macOS has shasum, while the actual Ubuntu container uses sha256sum.
        cmd[2] = shell.replace("sha256sum -c --strict --status -", "shasum -a 256 -c --strict --status -")
    result = subprocess.run(cmd, input=data, cwd=staging, check=True, capture_output=True)
    assert result.stdout == b"ubuntu-bytes"
    for name, content in files.items():
        assert (staging / name).read_bytes() == content
    failed = staging / "wrong"
    failed.mkdir()
    result = subprocess.run(cmd, input=b"X" + data[1:], cwd=failed, capture_output=True)
    assert result.returncode != 0 and not result.stdout and not (failed / "inputs/node.tgz").exists()
