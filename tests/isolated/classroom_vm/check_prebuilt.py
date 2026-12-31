"""Compile once on an isolated amd64 supplier, verify in a second offline environment."""
from argparse import ArgumentParser
from hashlib import file_digest, sha256
from io import BytesIO
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tarfile
from tempfile import TemporaryFile
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent), str(HERE.parents[2])]
import check_first_class_builds as qa
from scripts import build_prebuilt_portal as builder
from scripts.institution_receiving.receive import _directory, _write, destination
from scripts.portal_installer import prebuilt_guide
from scripts.qa_files import _cli_path, _read, _require

ERROR = "사전 빌드 검증 도구와 설치판, 실행 결과를 확인하세요."
SHELL = r"""set -euo pipefail
umask 077
tar --no-same-owner --no-same-permissions -xf -
sha256sum --strict --status -c SHA256SUMS
mkdir tools
tar --no-same-owner -xzf node.tgz -C tools --strip-components=1
export PATH="$PWD/tools/bin:$PATH"
python3.12 -ISB trial.py "$1" "$2"
"""


def digest(data):
    return sha256(data).hexdigest()


def trial(work, node, media, tool, driver, edition, action):
    original = qa.runner.profile.trusted(work)
    engine = qa.runner.profile.engine
    host = engine.Engine(engine.stamp(work), "amd64")
    _require(engine.image(work, host) == qa.IMAGE, ERROR)
    runtime = _read(node, 64 << 20)
    _require(digest(runtime) == qa.VERSIONS["26"][2], ERROR)
    with TemporaryFile() as stream:
        with tarfile.open(fileobj=stream, mode="w", format=tarfile.USTAR_FORMAT) as tar:
            def add(name, data, size):
                row = tarfile.TarInfo(name)
                row.size, row.mode = size, 0o600
                tar.addfile(row, data)
            with TemporaryFile() as source:
                record = qa.pub.kit.assemble(media, edition, "amd64", source, release=qa.FIRST_CLASS)
                size = source.tell()
                source.seek(0)
                _require(file_digest(source, "sha256").hexdigest() == record["sha256"], ERROR)
                source.seek(0)
                add("classroom.zip", source, size)
            contents = {"node.tgz": runtime, "trial.py": driver, "tool.pyz": tool}
            pins = {key: digest(body) for key, body in contents.items()}
            pins["classroom.zip"] = record["sha256"]
            contents["SHA256SUMS"] = "".join(f"{pin}  {name}\n" for name, pin in sorted(pins.items())).encode()
            for name, data in contents.items():
                add(name, BytesIO(data), len(data))
        stream.seek(0)
        print(edition, action, "Ubuntu 24.04 amd64 offline", flush=True)
        with host.container(qa.IMAGE, "bash", "-ec", SHELL, "qa", edition, action) as job:
            proc = subprocess.run([*host.command, "start", "-ai", job], cwd="/", env=host.env,
                                  stdin=stream, capture_output=True, timeout=1400)
            if proc.returncode != 0:
                print("failed:", proc.returncode, re.findall(
                    rb'\b(?:[a-zA-Z]+Error|line \d+|compile|input|target|restore|http|node|package|output|check|stage|denied|signal)\b',
                    proc.stderr[-1800:])[-20:], flush=True)
            _require(proc.returncode == 0 and len(proc.stdout) <= (65 << 20), ERROR)
    _require(original == qa.runner.profile.trusted(work), ERROR)
    raw, _, payload = proc.stdout.partition(b"\n")
    _require(len(raw) < 4096 and bool(payload) == (action == "compile"), ERROR)
    return json.loads(raw), payload


def expected(edition, action, payload):
    return dict(ok=True, release=qa.FIRST_CLASS, edition=edition, arch="amd64", node=builder.NODE,
                npm=builder.NPM, action=action, status="compiled" if action == "compile" else "verified",
                payload_sha256=digest(payload), temporary_removed=True, compiled_here=action == "compile",
                production_approved=False, service_started=False, grading_verified=False,
                http=dict(health=True, instructor=True, student=True, classroom=True, assets=True, headers=True))


def review_files(edition, app, receipt):
    files = {"Autograde-Web.pyz": app, "result.json": receipt,
             "START.html": prebuilt_guide.render(edition, digest(app))}
    files["SHA256SUMS"] = "".join(f"{digest(files[key])}  {key}\n" for key in sorted(files)).encode()
    return files


def compare(folder, files):
    before = _directory(folder, files.keys())
    for name, data in files.items():
        _require(_read(folder / name, len(data)) == data, ERROR)
    _require(_directory(folder, files.keys()) == before, ERROR)


def publish(media, directory, files):
    with destination(directory, media) as staging:
        for name, data in files.items():
            _write(staging / name, data)
        compare(staging, files)
    compare(directory, files)


def run(media, edition, directory, work=None, node=None):
    verify = work is None
    review = media / ("Autograde-Ubuntu-Web-Review-" + qa.FIRST_CLASS) / edition
    _require(verify == (node is None) and directory.resolve() == directory
             and media.resolve(strict=True) == media and not media.is_relative_to(directory)
             and (not directory.is_relative_to(media) or (verify and directory == review)), ERROR)
    driver = _read(HERE / "prebuilt_trial.py", 16384)
    supplier = builder.assemble(media, edition)
    if verify:
        _directory(directory, {"result.json", "Autograde-Web.pyz", "START.html", "SHA256SUMS"})
        program = _read(directory / "Autograde-Web.pyz", 65 << 20)
        with ZipFile(BytesIO(program)) as z:
            _require(z.getinfo("portal.bin").file_size < 64 << 20, ERROR)
            payload = z.read("portal.bin")
    else:
        _require(not os.path.lexists(directory) and directory.parent.is_dir(), ERROR)
        result, payload = trial(work, node, media, supplier, driver, edition, "compile")
        _require(result == expected(edition, "compile", payload), ERROR)
    app = builder.assemble(media, edition, payload=payload, approved=digest(payload))
    if verify:
        _require(program == app, ERROR)
    else:
        result, _ = trial(work, node, media, app, driver, edition, "check")
        _require(result == expected(edition, "check", payload), ERROR)
    _require(builder.assemble(media, edition) == supplier and
             builder.assemble(media, edition, payload=payload, approved=digest(payload)) == app
             and _read(HERE / "prebuilt_trial.py", 16384) == driver, ERROR)
    info = dict(edition=edition, release=qa.FIRST_CLASS, platform="ubuntu-24.04-amd64", image=qa.IMAGE,
                source_archive=builder.inputs(media, edition)[0]["archive"],
                supplier_sha256=digest(supplier), guest_sha256=digest(driver), payload_bytes=len(payload),
                check_shell_sha256=digest(SHELL.encode()), node_archive_sha256=qa.VERSIONS["26"][2],
                target_sha256=digest(app), emulated=True, passed=True, production_approved=False,
                installed=False, restored=False, grading_verified=False, external_network=False,
                host_mounts=False, docker_socket=False, temporary_containers_removed=True,
                supplier=expected(edition, "compile", payload), target=expected(edition, "check", payload))
    raw = (json.dumps(info, sort_keys=True, indent=2) + "\n").encode()
    files = review_files(edition, app, raw)
    if verify:
        compare(directory, files)
    else:
        publish(media, directory, files)
    print(edition, "verified", digest(app))


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--edition", required=True, choices=("standard", "google"))
    for name in ("media", "directory", "work", "node"):
        cli.add_argument("--" + name, required=name in ("media", "directory"), type=_cli_path)
    args = cli.parse_args()
    if not (__debug__ and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
            and sys.version_info[:2] == (3, 12) and os.getuid() == os.geteuid() != 0):
        cli.error("Use python3.12 -ISB as an ordinary user.")
    os.umask(0o077)
    run(**vars(args))
