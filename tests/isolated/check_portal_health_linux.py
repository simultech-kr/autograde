"""Smoke-test the actual PYZ on two retained Ubuntu userlands without mounting the host."""
from hashlib import sha256
import json
import os
from pathlib import Path
import platform
import subprocess
import sys
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scripts.build_portal_health import application

IMAGES = {
    "arm64": "sha256:23c7c2497bb24960154a7009f22d28253250bde90c8d54f31e1b7eb79b88ca41",
    "amd64": "sha256:9116b511fe5eb74b0ac2a06c8c7086a48dc4833218a013345e3b0a2557e761b0",
}
PROBE = r"""
import hashlib, os, pathlib, subprocess, sys
assert sys.version_info[:2] == (3, 12) and os.getuid() == os.geteuid() == 10001
assert not pathlib.Path('/proc/net/route').read_text().splitlines()[1:]
release = pathlib.Path('/etc/os-release').read_text().splitlines()
assert 'ID=ubuntu' in release and 'VERSION_ID="24.04"' in release
cpu = os.uname().machine
assert cpu == {'amd64':'x86_64', 'arm64':'aarch64'}[sys.argv[1]]
os.umask(0o077)
root = pathlib.Path('/tmp/private-server')
(root / 'run').mkdir(parents=True)
(root / 'source').mkdir()
(root / 'source/deploy.py').write_text("open('/tmp/unexpected','w').close()")
manifest = root / 'source/.autograde-source-manifest.json'
for path in (root / 'installation.json', root / 'deployment.json', manifest):
    path.write_bytes(b'{}')
alias = root.with_name('alias')
alias.symlink_to(root, target_is_directory=True)
app = root.with_name('Portal-Check.pyz')
app.write_bytes(sys.stdin.buffer.read())
def run(*args):
    return subprocess.run([sys.executable, '-ISB', app, *args], stdin=subprocess.DEVNULL, capture_output=True, timeout=10)
# Test the interpreter independently. One retained image ships only python3-minimal.
missing = []
for module in ("json", "zipfile", "tarfile", "html.parser", "http.client"):
    proc = subprocess.run([sys.executable, '-ISB', '-c', 'import ' + module],
                          stdin=subprocess.DEVNULL, capture_output=True, timeout=10)
    if proc.returncode:
        assert proc.returncode == 1 and b'ModuleNotFoundError' in proc.stderr
        missing.append(module)
print(cpu, '.'.join(map(str, sys.version_info[:3])), hashlib.sha256(app.read_bytes()).hexdigest())
help_text = run('--help')
if missing:
    assert missing == ['json', 'zipfile', 'tarfile', 'html.parser', 'http.client']
    message = "Python 3.12 표준 라이브러리를 불러오지 못했습니다. Ubuntu에서는 python3.12 전체 패키지 설치 상태를 확인하세요.\n"
    for result in (help_text, run('--root', root, '--json')):
        assert result.returncode == 2 and result.stderr.decode() == message and not result.stdout
    print("minimal", *missing)
    sys.exit(0)
import json
assert help_text.returncode == 0 and all(flag in help_text.stdout for flag in (b'--json', b'--root'))
def expect(path, code):
    child = run('--json', '--root', path)
    assert child.returncode == 1 and not child.stderr and b'/tmp' not in child.stdout
    doc = json.loads(child.stdout)
    assert doc['schema'] == 'autograde.portal-health.v1' and not doc['rounds'] and doc['code'] == code
    assert doc['ok'] is doc['production_approved'] is False and doc['release'] is doc['edition'] is None
expect('/tmp/absent', 'installation')
expect(alias, 'installation')
expect(root, 'unsupported')
manifest.unlink()
manifest.symlink_to(root / 'installation.json')
expect(root, 'installation')
assert not pathlib.Path('/tmp/unexpected').exists() and manifest.is_symlink()
print("full")
"""


def docker(*args, data=b""):
    return subprocess.run(["docker", *args], input=data, capture_output=True, check=True, timeout=75).stdout


def check():
    raw = application()
    pin = sha256(raw).hexdigest()
    evidence = {}
    for arch, image in IMAGES.items():
        meta, = json.loads(docker("image", "inspect", image))
        assert (meta["Id"], meta["Os"], meta["Architecture"]) == (image, "linux", arch)
        assert meta["Config"]["Labels"]["org.opencontainers.image.version"] == "24.04"
        assert not meta["Config"].get("Volumes")
        name = "ag-portal-health-" + uuid4().hex
        output = docker("run", "--name", name, "--rm", "--pull=never", "--platform=linux/" + arch,
                        "--network=none", "--user=10001:10001", "--cap-drop=ALL", "--security-opt=no-new-privileges",
                        "--read-only", "--tmpfs=/tmp:rw,noexec,nosuid,nodev,size=4m,mode=1777", "--workdir=/tmp",
                        "--pids-limit=32", "--memory=256m", "--entrypoint=/usr/bin/python3.12", "-i", image,
                        "-ISB", "-c", PROBE, arch, data=raw)
        assert not docker("ps", "-aq", "--filter", "name=^/" + name + "$").strip()
        header, status = output.decode("ascii").splitlines()
        cpu, python, observed = header.split()
        assert observed == pin
        result, *missing = status.split()
        assert (arch, result) in (("amd64", "full"), ("arm64", "minimal"))
        full = result == "full"
        evidence[arch] = dict(image=image, removed=True, os="24.04", cpu=cpu, python=python, nonroot=True,
                              cli_help=full, missing_stdlib=missing, prerequisite_warning=not full,
                              refused=["missing_root", "linked_root", "unsupported_manifest", "linked_manifest"]
                              if full else [])
    assert raw == application()
    return dict(expectations_met=True, full_cli_both_architectures=False, cli_sha256=pin, targets=evidence,
                host_cpu=platform.machine(), network=False,
                host_mounts=False, live_installation=False, physical_server=False, production_approved=False)


if __name__ == "__main__":
    if not (__debug__ and sys.flags.isolated and sys.flags.no_site and sys.flags.dont_write_bytecode
            and sys.version_info[:2] == (3, 12) and os.getuid() == os.geteuid() != 0):
        raise SystemExit("Use python3.12 -ISB as a regular user.")
    print(json.dumps(check(), sort_keys=True, indent=2))
