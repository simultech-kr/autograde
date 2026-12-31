"""Test the released seat binary with disposable HTTPS listeners on the host or in a local Linux container."""
from argparse import ArgumentParser
from base64 import b64encode
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[2]
UNIT = ROOT / "tests/unit"
sys.path[:0] = [str(ROOT), str(UNIT), str(ROOT / "src")]
from pytest import MonkeyPatch
from test_public_tls_probe import _tls_server
from scripts.build_site55 import program
from scripts.qa_files import _read
from scripts.site55.versions import SEAT_RELEASES as RELEASES, identify

GUEST = """from base64 import b64decode
import json,os,sys,runpy
from pathlib import Path
assert os.geteuid() != 0 and sys.flags.isolated and sys.flags.no_site
os.umask(0o077)
os.chdir('/tmp')
for name,data in json.loads(sys.stdin.buffer.read(512 << 10)).items():
    assert Path(name).name == name
    with open(name,'xb') as f:
        f.write(b64decode(data,validate=True))
# Docker Desktop can also expose inactive tunnel devices. Only lo may be up.
assert {p.parent.name for p in Path('/sys/class/net').glob('*/flags') if int(p.read_text(), 0) & 1} == {'lo'}
exercise = runpy.run_path('site55_loopback.py')['exercise']
print(json.dumps(exercise(Path.cwd(), installed_ports=True)))
"""


def check(tool, pin, image=None, *, release=55):
    version, application = identify(release)
    raw = _read(tool, 256 << 10)
    assert tool.name == application and raw == program(release=release) and sha256(raw).hexdigest() == pin
    with TemporaryDirectory(prefix="ag-seat-fixture-") as temp:
        folder = Path(temp).resolve()
        with MonkeyPatch.context() as mp:
            _tls_server(folder, mp, ends=25, include_localhost=True)
        (folder / application).write_bytes(raw)
        name = "site55_loopback.py"
        (folder / name).write_bytes(_read(UNIT / name, 32 << 10))
        data = b""
        if not image:
            cmd = [sys.executable, "-ISB", name]
        else:
            assert re.fullmatch(r"sha256:[0-9a-f]{64}", image)
            url = os.environ.get("DOCKER_HOST") or subprocess.check_output(
                ["docker", "context", "inspect", "--format", "{{.Endpoints.docker.Host}}"],
                text=True, timeout=10).strip()
            assert url.startswith("unix:///") and not os.environ.get("DOCKER_TLS_VERIFY")
            cmd = ["docker", "--host", url, "run", "-i", "--rm", "--pull=never", "--network=none",
                   "--read-only", "--tmpfs", "/tmp:rw,noexec,nosuid,nodev,size=12m", "--user", "10001:10001",
                   "--cap-drop=ALL", "--security-opt=no-new-privileges", "--memory=128m", "--pids-limit=64",
                   "--entrypoint", "python3.12", image, "-ISB", "-c", GUEST]
            data = json.dumps({item:b64encode((folder / item).read_bytes()).decode() for item in
                              (name, application, "ca.pem", "leaf.key", "leaf.pem")}).encode("ascii")
        response = subprocess.run(cmd, input=data, cwd=folder, stdout=subprocess.PIPE, timeout=180, check=True)
        record = json.loads(response.stdout)
        assert [x["topology"] for x in record["exercises"]] == ["two-hosts", "two-ports"]
        assert all(x["exercise_passed"] for x in record["exercises"]) and record["production_approved"] is False
        if image:
            assert record["platform"] == "linux"
            assert [x["ports"] for x in record["exercises"]] == [[443,443], [20010,20000]]
        else:
            assert all(x["ports"] == "ephemeral" for x in record["exercises"])
        return dict(record, release=version, sha256=pin, local_container=image is not None)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__,allow_abbrev=False)
    parser.add_argument("--release", type=int, choices=RELEASES, default=55)
    parser.add_argument("--tool", type=Path, required=True)
    parser.add_argument("--sha256", required=True)
    parser.add_argument("--image", help="Local python:3.12-slim image ID sha256:... (no pull)")
    flags = parser.parse_args()
    if not (__debug__ and sys.version_info[:2] == (3,12) and sys.flags.isolated and sys.dont_write_bytecode):
        parser.error("Use an isolated Python 3.12 QA environment with -IB")
    os.umask(0o077)
    print(json.dumps(check(flags.tool.absolute(), flags.sha256, flags.image, release=flags.release), indent=2, sort_keys=True))
