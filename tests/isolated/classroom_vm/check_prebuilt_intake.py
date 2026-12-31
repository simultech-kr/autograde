"""Rehearse a signed pair, offline Ubuntu receipt, local HTTP and fixture audit. No production keys."""
from argparse import ArgumentParser
from contextlib import contextmanager
from io import BytesIO
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tarfile
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent), str(HERE.parents[2])]
import check_first_class_builds as qa
import prebuilt_audit_trial as samples
import prebuilt_intake_trial as client
from scripts import build_prebuilt_intake as publisher
from scripts.institution_receiving.receive import _write
from scripts.qa_files import _cli_path, _read, _require

ERROR = "통합 수령 시험의 판, 원본 매체, 장비 및 결과를 확인하세요."
SSH = "1:9.6p1-3ubuntu13.20"
DRIVER = "prebuilt_intake_trial.py"
TOOLS = "prebuilt_trial.py"
APT = r"""set -euo pipefail
export DEBIAN_FRONTEND=noninteractive
test "$(dpkg --print-architecture)" = amd64
apt-get -o Acquire::Retries=2 -o Acquire::http::Timeout=30 -o APT::Update::Error-Mode=any update -qq
apt-get install -qq --no-install-recommends -y "openssh-client=$1"
apt-get clean
rm -rf /var/lib/apt/lists/*
test "$(dpkg-query -W -f='${Version}' openssh-client)" = "$1"
test -x /usr/bin/ssh-keygen
"""
SHELL = r"""set -euo pipefail
umask 077
test "$(dpkg-query -W -f='${Version}' openssh-client)" = "$2"
tar --no-same-owner --no-same-permissions -xf -
sha256sum --strict --status -c SHA256SUMS
(cd desk && sha256sum --strict --status -c SHA256SUMS)
mkdir tools
tar --no-same-owner -xzf node.tgz -C tools --strip-components=1
export PATH="$PWD/tools/bin:$PATH"
python3.12 -ISB prebuilt_intake_trial.py "$1"
"""


@contextmanager
def ubuntu(work):
    engine = qa.runner.profile.engine
    original = qa.runner.profile.trusted(work)
    host = engine.Engine(engine.stamp(work), "amd64")
    _require(engine.image(work, host) == qa.IMAGE, ERROR)
    images = []
    try:
        print("Preparing OpenSSH only. No delivery mounted.", flush=True)
        with host.container(qa.IMAGE, "bash", "-ec", APT, "apt", SSH, online=True) as stage:
            proc = subprocess.run([*host.command, "start", "-a", stage], cwd="/", env=host.env,
                                  capture_output=True, timeout=600)
            _require(proc.returncode == 0, ERROR)
            images.append(host.commit(stage))
        yield host, images[0]
    finally:
        host.clean(images)
        _require(original == qa.runner.profile.trusted(work), ERROR)


def signed(path, raw):
    """Fresh disposable QA key. Never read the operator's SSH directory or send the private key."""
    def ssh(*args, data=b""):
        return subprocess.run(["/usr/bin/ssh-keygen", *args], cwd=path, input=data, capture_output=True,
                              env={"HOME": str(path), "LC_ALL": "C"}, check=True, timeout=20).stdout

    ssh("-q", "-t", "ed25519", "-N", "", "-C", "synthetic", "-f", "publisher")
    try:
        proof = ssh("-Y", "sign", "-f", "publisher", "-n", "autograde-evaluation-v1@simultech-kr", data=raw)
    finally:
        (path / "publisher").unlink()
    _write(path / "delivery.json.sig", proof)
    return ssh("-l", "-f", "publisher.pub").decode().split()[1]


def stage(media, files, delivery, fingerprint, node, edition):
    # Only known public inputs enter the tar stream. Do not leave another ZIP or input tar on disk.
    stream = BytesIO()
    pins = {}
    with tarfile.open(fileobj=stream, mode="w", format=tarfile.GNU_FORMAT) as archive:
        def add(key, body):
            _require(key not in pins and not key.startswith("/") and ".." not in Path(key).parts, ERROR)
            row = tarfile.TarInfo(key)
            row.size, row.mode = len(body), 0o600
            archive.addfile(row, BytesIO(body))
            pins[key] = publisher.digest(body)

        add(DRIVER, _read(HERE / DRIVER, 32768))
        add(TOOLS, _read(HERE / TOOLS, 32768))
        add("test-fingerprint", fingerprint.encode("ascii"))
        add("node.tgz", _read(node, 64 << 20))
        _require(pins["node.tgz"] == qa.VERSIONS["26"][2]
                 and pins[TOOLS] == "7ec3de0ba00689922fa5d18075dd6754ada32a003781531c4b38819b0d1b59dc", ERROR)
        for key, body in files.items():
            add("desk/" + key, body)
        for name in (*publisher.intake.names(edition + "-amd64"), "publisher.pub", "delivery.json.sig"):
            add("delivery/" + name, _read(delivery / name, 192 << 20))
        with samples.fixture(media, edition) as root:
            for path in sorted(root.rglob("*")):
                if path.is_file():
                    add("fixture/" + path.relative_to(root).as_posix(), _read(path, 32 << 20))
            add("fixture/run/.fixture", b"not running")
        _require(not os.path.lexists(root), ERROR)
        add("SHA256SUMS", publisher.classroom.shared._sums(pins))
    _require(stream.tell() < 300 << 20, ERROR)
    return stream.getvalue()


def send(host, image, request, edition):
    with host.container(image, "bash", "-ec", SHELL, "offline", edition, SSH) as job:
        proc = subprocess.run([*host.command, "start", "-ai", job], cwd="/", env=host.env, input=request,
                              capture_output=True, timeout=1450)
        if proc.returncode or proc.stderr or not 0 < len(proc.stdout) < 8192:
            print("Ubuntu failed", proc.returncode, re.findall(rb"(?:line [0-9]+|[a-zA-Z]+Error)",
                                                              proc.stderr[-1800:])[-8:], flush=True)
            raise ValueError(ERROR)
    return proc.stdout


def expected(files, choice):
    entries = publisher.intake.rows(files["delivery.json"], choice)
    basic = dict(check=True, prepare=True, rejected=["signature", "server", "web", "overwrite"], prepared_files=13,
                 artifacts={r["name"]: r["sha256"] for r in entries})
    return dict(portable=basic, ubuntu=dict(basic, web=samples.guest.PAYLOADS[choice.split("-")[0]], npm_ci=1,
                http=dict(health=True, instructor=True, student=True, classroom=True, headers=True, assets=True),
                compiled_here=False, preflight_blocked=["docker", "system_bus"], separate_fixture=True,
                audit_match=True, changed_asset_refused=True))


def exercise(media, desk, files, choice, node, host, image, result):
    edition = choice.split("-")[0]
    print(edition, "disposable signer · publisher and recipient", flush=True)
    with TemporaryDirectory(prefix="ag-issue-", dir="/private/tmp" if sys.platform == "darwin" else "/tmp") as t:
        folder = Path(t).resolve()
        pin = signed(folder, files["delivery.json"])
        delivery = folder / "delivery"
        args = [sys.executable, "-ISB", str(publisher.ROOT / "scripts/build_prebuilt_intake.py"), "issue",
                "--media", str(media), "--desk", str(desk), "--expect", choice, "--signature", "delivery.json.sig",
                "--public-key", "publisher.pub", "--fingerprint", pin, "--output", str(delivery)]
        proc = subprocess.run(args, cwd=folder, capture_output=True, timeout=240)
        _require(not proc.stderr and proc.returncode == 0 and len(proc.stdout) < 8192, ERROR)
        reply = json.loads(proc.stdout)
        _require(reply["ok"] and reply["action"] == "issue" and reply["signature_verified"] is True
                 and reply["production_approved"] is False and reply["artifacts"] == result["portable"]["artifacts"]
                 and reply["publisher_fingerprint"] == pin and reply["orders_created"] == 1, ERROR)
        # Release the host preparation before starting the isolated recipient.
        with TemporaryDirectory(dir=folder) as parent:
            _require(client.exercise(desk, delivery, pin, edition, Path(parent) / "준비 폴더") == result["portable"], ERROR)
        _require(not os.path.lexists(parent), ERROR)
        body = stage(media, files, delivery, pin, node, edition)
    _require(not os.path.lexists(t), ERROR)
    print(edition, "host copies removed · Ubuntu offline intake, HTTP and fixture audit", flush=True)
    reply = send(host, image, body, edition)
    _require(reply == (json.dumps(result["ubuntu"], sort_keys=True) + "\n").encode(), ERROR)
    publisher.compare(desk, files)
    print(edition, "passed", flush=True)


def run(media, desk, output, work=None, node=None):
    _require(bool(work) == bool(node) and media.resolve(strict=True) == media and desk.resolve(strict=True) == desk
             and not output.is_relative_to(media) and not output.is_relative_to(desk) and output.resolve() == output,
             ERROR)
    files, _ = publisher.handout(media)
    publisher.compare(desk, files)
    results = {choice: expected(files, choice) for choice in publisher.intake.CHOICES}
    if work:
        _require(not os.path.lexists(output) and output.parent.resolve(strict=True) == output.parent
                 and not output.is_relative_to(work), ERROR)
        with ubuntu(work) as (host, image):
            for choice, result in results.items():
                exercise(media, desk, files, choice, node, host, image, result)
    record = dict(passed=True, release=publisher.RELEASE, synthetic_signer=True, publisher_verified=False,
                  production_approved=False, physical_server_verified=False, actual_google_signin=False,
                  host=sys.platform if work else json.loads(_read(output, 16384))["host"], emulated=True,
                  ubuntu="24.04", arch="amd64", apt_network=True, ssh=SSH, intake_network=False,
                  image=qa.IMAGE, temporary_removed=True, service_installed=False, grading_verified=False,
                  node_sha256=qa.VERSIONS["26"][2], desk_sha256=publisher.digest(files["SHA256SUMS"]),
                  commands_sha256=publisher.digest((SHELL + APT).encode()), results=results,
                  trial_sha256=publisher.digest(_read(HERE / DRIVER, 32768)))
    _require(record["host"] in ("darwin", "linux"), ERROR)
    encoded = (json.dumps(record, sort_keys=True, indent=2) + "\n").encode()
    if work:
        _write(output, encoded)
    _require(_read(output, 16384) == encoded, ERROR)
    print("validated", publisher.digest(encoded))


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ("media", "desk", "output", "work", "node"):
        parser.add_argument("--" + name, type=_cli_path, required=name not in ("work", "node"))
    _require(__debug__ and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
             and sys.version_info[:2] == (3, 12) and os.getuid() == os.geteuid() != 0, ERROR)
    os.umask(0o077)
    run(**vars(parser.parse_args()))
