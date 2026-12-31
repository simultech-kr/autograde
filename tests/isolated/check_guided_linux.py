"""Verify an issued pair on networkless Ubuntu amd64. Online preparation installs only OpenSSH.

Use python3.12 -ISB with --media, --catalog, --work (verified builder3) and --output NEW.
No host mounts, real customer keys, service startup or grading.
"""
from argparse import ArgumentParser
from contextlib import contextmanager
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import subprocess
import sys
import tarfile

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE / "classroom_vm")]
import check_course_x86 as trial
import check_guided_delivery as signed
from scripts.maintenance import stable_run
from scripts.qa_files import _cli_path, _read, _require

ERROR = "Ubuntu 24.04 AMD64 수령·합성 설치 대조 시험 결과를 확인하세요."
PREPARE = """set -euo pipefail
test "$(id -u)" = 0
test ! -e /var/run/docker.sock
grep -qx 'VERSION_ID="24.04"' /etc/os-release
test "$(dpkg --print-architecture)" = amd64
test -r /usr/share/keyrings/ubuntu-archive-keyring.gpg
cat >/tmp/verified.list <<'END'
deb [signed-by=/usr/share/keyrings/ubuntu-archive-keyring.gpg] https://archive.ubuntu.com/ubuntu noble main
deb [signed-by=/usr/share/keyrings/ubuntu-archive-keyring.gpg] https://archive.ubuntu.com/ubuntu noble-updates main
deb [signed-by=/usr/share/keyrings/ubuntu-archive-keyring.gpg] https://security.ubuntu.com/ubuntu noble-security main
END
options=(-o Dir::Etc::sourcelist=/tmp/verified.list -o Dir::Etc::sourceparts=- -o Acquire::Languages=none
         -o Acquire::Retries=1 -o Acquire::https::Timeout=25 -o APT::Update::Error-Mode=any)
export DEBIAN_FRONTEND=noninteractive
apt-get "${options[@]}" update
apt-get "${options[@]}" install -y --no-install-recommends openssh-client
test -x /usr/bin/ssh-keygen
apt-get clean
rm /tmp/verified.list
"""
START = """set -euo pipefail
umask 077
tar -xf - --no-same-owner
sha256sum --strict --status -c SHA256SUMS
python3.12 -ISB run.py"""

GUEST = r'''
from hashlib import sha256
import json, os, platform, shutil, subprocess, sys
from pathlib import Path

assert os.getuid() == os.geteuid() == 1000 and Path.cwd() == Path.home()
assert platform.machine() == "x86_64" and platform.freedesktop_os_release()["VERSION_ID"] == "24.04"
assert sys.version_info[:2] == (3, 12) and os.access("/usr/bin/ssh-keygen", os.X_OK)
assert {p.name for p in Path("/sys/class/net").iterdir() if p.is_dir() and int((p/"flags").read_text(),16)&1} == {"lo"}
assert len(Path("/proc/net/route").read_text().splitlines()) == 1
assert all(row.split()[-1] == "lo" for row in Path("/proc/net/ipv6_route").read_text().splitlines())
assert not os.path.lexists("/var/run/docker.sock")

def run(*cmd, cwd=None, status=0):
    result = subprocess.run(cmd, cwd=cwd, capture_output=True, timeout=180, stdin=subprocess.DEVNULL)
    assert result.returncode == status and b"Traceback" not in result.stderr, (cmd[1:3], result.returncode)
    return result.stdout

def digest(path):
    return sha256(path.read_bytes()).hexdigest()

cfg = json.loads(Path("expected.json").read_bytes())
edition = cfg["edition"]
target = Path("synthetic-server").absolute()
ready = Path("prepared")

def receive(mode, *args, denied=False):
    raw = run(sys.executable, "-ISB", "Receive.pyz", mode, "--json", "--delivery", "delivery",
              "--expect", edition+"-amd64", "--fingerprint", cfg["fingerprint"], *args, status=int(denied))
    item = json.loads(raw)
    assert item["production_approved"] is False and b"synthetic-server" not in raw
    if denied:
        assert item["ok"] is False and item["message"] and not item.get("signature_verified")
        return
    assert item["ok"] is True and item["signature_verified"] is True and item["receipt_signed"] is False
    assert item["action"] == mode and item["edition"] == edition and item["arch"] == "amd64"
    assert item["release"] == cfg["release"] and item["publisher_fingerprint"] == cfg["fingerprint"]
    assert item["manifest_sha256"] == cfg["catalog"] and item["artifacts"] == cfg["artifacts"]
    return item["installed"]

assert receive("prepare", "--output", ready) is None
assert digest(ready/"Autograde-Install.pyz") == cfg["installer"]
status = json.loads(run(sys.executable, "-ISB", "Autograde-Install.pyz", "prepare", "--archive",
                        "Autograde-Portal-"+edition+".zip", "--runtime", "Autograde-Runtime-amd64.zip",
                        "--directory", "classroom-setup", cwd=ready))
assert status["ok"] is True and status["status"] == "prepared" and status["offline"] is True
assert status["edition"] == edition and status["arch"] == "amd64" and status["release"] == cfg["release"]
assert status["installed"] is False and status["service_started"] is False
src = ready/"classroom-setup/Autograde-Institution-Python/source"
index = ".autograde-source-manifest.json"
manifest = json.loads((src/index).read_bytes())
pin = sha256(json.dumps(manifest,sort_keys=True).encode()).hexdigest()
assert pin == cfg["source"]
(target/"run").mkdir(parents=True)
for key, expected in manifest.items():
    assert not Path(key).is_absolute() and ".." not in Path(key).parts
    dest = target/"source"/key
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(src/key,dest)
    assert digest(dest) == expected
(target/"source"/index).write_text(json.dumps(manifest))
wheel, = [key for key in manifest if key.endswith(".whl")]
run(sys.executable, "-ISB", "-m", "venv", target/".venv")
run(target/".venv/bin/python", "-IB", "-m", "pip", "--isolated", "--disable-pip-version-check",
    "install", "--no-cache-dir", "--no-index", "--no-deps", target/"source"/wheel)
record = dict(status="installed", release_id="synthetic-server-"+pin[:16], source_manifest=manifest)
(target/"installation.json").write_text(json.dumps(record))
expected = dict(manifest_sha256=pin, wheel_sha256=manifest[wheel], source_files=len(manifest),
                python_files=sum(name.startswith("src/autograde/") for name in manifest))
assert receive("installed", "--directory", target) == expected
for base in ("source/src", ".venv/lib/python3.12/site-packages"):
    path = target/base/"autograde/operations.py"
    original = path.read_bytes()
    path.write_bytes(original+b"\n")
    receive("installed", "--directory", target, denied=True)
    path.write_bytes(original)
assert receive("installed", "--directory", target) == expected
print(json.dumps(dict(edition=edition, installed=expected, python=platform.python_version(),
    openssh=run("dpkg-query","-W","-f=${Version}","openssh-client").decode(),
    rejected=["source","installed_package"], restored=True)))
'''


@contextmanager
def isolated_image(host, base):
    # No publisher keys, delivery files or mounts in this preparation step.
    made = []
    try:
        with host.container(base, "bash", "-ec", PREPARE, online=True) as item:
            host.docker("start", "-a", item)
            made.append(host.commit(item))
        yield made[0]
    finally:
        if made:
            host.clean(made)


def send(stream, files):
    sums = "".join(sha256(body).hexdigest() + "  " + name + "\n" for name, body in files.items())
    with tarfile.open(fileobj=stream, mode="w|") as tar:
        for name, body in {**files, "SHA256SUMS": sums.encode()}.items():
            entry = tarfile.TarInfo(name)
            entry.size, entry.mode = len(body), 0o600
            tar.addfile(entry, BytesIO(body))


def exercise(host, image, receiver, directory, cfg):
    names = {*cfg["artifacts"], signed.SIGNATURE, signed.KEY}
    _require({p.name for p in directory.iterdir()} == names, ERROR)
    files = {"delivery/" + name: _read(directory / name, 256 << 20) for name in names}
    _require(all(sha256(files["delivery/" + k]).hexdigest() == v for k, v in cfg["artifacts"].items()), ERROR)
    files.update({"run.py": GUEST.encode(), "Receive.pyz": receiver, "expected.json": json.dumps(cfg).encode()})
    with host.container(image, "bash", "-ec", START) as item:
        with subprocess.Popen([*host.command, "start", "-ai", item], env=host.env,
                              stdin=subprocess.PIPE, stdout=subprocess.PIPE) as child:
            try:
                send(child.stdin, files)
                raw, _ = child.communicate(timeout=900)
            except BaseException:
                child.kill()
                child.wait()
                raise
        _require(child.returncode == 0 and 0 < len(raw) < 4096, ERROR)
        result = json.loads(raw)
        _require(result["edition"] == cfg["edition"] and result["restored"] is True
                 and result["rejected"] == ["source", "installed_package"]
                 and result["installed"]["manifest_sha256"] == cfg["source"]
                 and (result["installed"]["source_files"], result["installed"]["python_files"])
                 == {signed.guided.BOARD: (469, 302), signed.guided.SEAT: (477, 306),
                     signed.guided.COURSE: (464, 297)}[cfg["release"]],
                 ERROR)
    return result


def main(media, catalog, work, output, *, release=signed.RELEASE):
    profile = signed.original.resolve(release)
    os.umask(0o077)
    _require(sys.version_info[:2] == (3, 12) and output.resolve() == output and
             not any(output.is_relative_to(base.resolve()) for base in (media, catalog, work)), ERROR)
    raw = _read(catalog / "delivery.json", 65536)
    manifest = sha256(raw).hexdigest()
    receiver = _read(catalog / "Receive.pyz", 4 << 20)
    _require(signed.guided.catalog(media, catalog, check=True, release=release) == manifest and
             receiver == _read(catalog / "Receive.pyz", 4 << 20), ERROR)
    runner = trial.runner
    runner.check_profile()
    before = runner.profile.trusted(work)
    engine = runner.profile.engine
    host = engine.Engine(engine.stamp(work), "amd64")
    base = engine.image(work, host)
    output.mkdir(mode=0o700)
    with isolated_image(host, base) as image, signed.test_signer(raw, release=release) as (credentials, _):
        for edition in ("standard", "google"):
            proof = output / (edition + "-amd64")
            with stable_run.attempt(proof, media) as (folder, report):
                directory = folder / "delivery"
                row = signed.guided.issue(media, catalog, directory, edition, "amd64", release=release, **credentials)
                try:
                    names = (signed.original.filename(edition, "amd64", release=release), signed.guided._tool_name(release))
                    _require(row == signed.verify._select(raw, names[0], "institution"), ERROR)
                    inputs = {n: signed.verify._select(raw, n, "institution")["sha256"] for n in names}
                    cfg = dict(edition=edition, fingerprint=credentials["fingerprint"], release=release,
                               installer=profile.installer, catalog=manifest, artifacts=inputs,
                               source=profile.manifests[edition])
                    details = exercise(host, image, receiver, directory, cfg)
                finally:
                    for name in (signed.KEY, signed.SIGNATURE):
                        (directory / name).unlink(missing_ok=True)
                _require(before == runner.profile.trusted(work), ERROR)
                report.update(**details, passed=True, production_approved=False, release=release,
                              synthetic=True, signed_by_test_key=True, arch="amd64", ubuntu="24.04",
                              host_mounts=False, network="none", host_docker_socket=False,
                              isolated_container_removed=True, wheel_installed_offline=True,
                              receiver_sha256=sha256(receiver).hexdigest(), catalog_sha256=manifest,
                              artifacts=inputs, guest_sha256=sha256(GUEST.encode()).hexdigest(),
                              service_started=False, production_installation=False)
            _require(json.loads(_read(proof / "summary.json", 8192)) == dict(report, scratch_removed=True), ERROR)
            print(edition, "amd64 installed package and source verified, temporary copies removed", flush=True)
    _require(before == runner.profile.trusted(work), ERROR)
    print("Temporary OpenSSH preparation image removed. Original builder preserved.")


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    for arg in ("media", "catalog", "work", "output"):
        parser.add_argument("--" + arg, required=True, type=_cli_path)
    parser.add_argument("--release", choices=signed.guided.assistant.RELEASES, default=signed.RELEASE)
    main(**vars(parser.parse_args()))
