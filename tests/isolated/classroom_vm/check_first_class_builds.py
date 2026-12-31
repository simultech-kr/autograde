"""Offline Ubuntu amd64 first-class delivery QA. Replay --verify with no Docker or Node."""
from argparse import ArgumentParser
from hashlib import file_digest, sha256
from importlib.util import module_from_spec, spec_from_file_location
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryFile

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent), str(HERE.parents[2])]
import fresh_node24 as runner
import check_publication_amd64 as pub
from scripts.institution_receiving.receive import _write
from scripts.qa_files import _cli_path, _read, _require
from scripts.ubuntu_release import FIRST_CLASS

ERROR = "설치판, Ubuntu 시험 환경과 점검 결과를 확인하세요."
IMAGE = "sha256:9116b511fe5eb74b0ac2a06c8c7086a48dc4833218a013345e3b0a2557e761b0"
VERSIONS = {"24": ("v24.18.0", "11.16.0", runner.NODE_PIN), "26": ("v26.15.1", "11.21.3", pub.NODE)}


def http_inputs(media, edition):
    # The fixed offline builder ships the Docker CLI but has no daemon or socket.
    # Keep the production binary and legacy fixture intact. Check the specific
    # denied-startup result for a CLI which exists and exits with status 1.
    spec = spec_from_file_location("_offline_cli", pub.__file__)
    local = module_from_spec(spec)
    spec.loader.exec_module(local)
    old, new = "runner_image_runtime_unavailable", "runner_image_missing"
    original = pub.driver(FIRST_CLASS)
    _require(original.count(old.encode()) == 2, ERROR)
    local.driver = lambda release: original.replace(old.encode(), new.encode())
    receipt = local.receipt(media, FIRST_CLASS)
    names = ("installer_sha256", "runtime_sha256", "driver_sha256")
    pins = {key: receipt[key] for key in names}
    for name in ("archive_sha256", "handoff_sha256"):
        pins[name] = receipt[name][edition]
    _, npm, _ = VERSIONS["26"]
    setup = pub.x86.SETUP.replace("python3.12 -ISB", 'test "$(npm --version)" = ' + npm + '\npython3.12 -ISB')
    _require(setup != pub.x86.SETUP, ERROR)
    setup = 'test "$(command -v docker)" = /usr/bin/docker\n' + setup

    def stage(stream, path, directory):
        local.stage(directory, stream, media, path, edition, receipt, FIRST_CLASS)

    return setup, stage, pins, dict(pub.expected(edition, FIRST_CLASS), startup_denied=new)


def doctor_inputs(media, edition, kind, doctor):
    from io import BytesIO
    import tarfile
    from install_assist_guest import NPM
    from scripts import build_first_class_doctor as tool

    _require(doctor and doctor.name == tool.NAME and kind in VERSIONS, ERROR)
    program = _read(doctor, 1 << 20)
    _require(program == tool.build(media), ERROR)
    version, npm, pin = VERSIONS[kind]
    inject = edition == "standard" and kind == "24"
    files = {tool.NAME: program, "check.py": _read(HERE / "first_class_doctor_guest.py", 16384)}
    if inject:
        files["wrapper"] = NPM.encode()
    pins = {name: sha256(body).hexdigest() for name, body in files.items()}
    pins["classroom.zip"] = pub.kit.assemble(media, edition, "amd64", release=FIRST_CLASS)["sha256"]
    pins["node.tgz"] = pin
    setup = r"""set -euo pipefail
umask 077
tar --no-same-owner --no-same-permissions -xf -
sha256sum --strict --status -c SHA256SUMS
mkdir tools
tar --no-same-owner -xzf node.tgz -C tools --strip-components=1
export PATH="$PWD/tools/bin:$PATH"
python3.12 -ISB check.py "$1" """ + ("yes" if inject else "no")

    def stage(stream, path, directory):
        with tarfile.open(fileobj=stream, mode="w", format=tarfile.USTAR_FORMAT) as tar:
            def add(name, part, size, digest):
                _require(digest == pins[name], ERROR)
                row = tarfile.TarInfo(name)
                row.mode, row.size = 0o600, size
                part.seek(0)
                tar.addfile(row, part)

            with TemporaryFile(dir=directory) as data:
                item = pub.kit.assemble(media, edition, "amd64", data, release=FIRST_CLASS)
                size = data.tell()
                data.seek(0)
                _require(item["sha256"] == pins["classroom.zip"], ERROR)
                add("classroom.zip", data, size, file_digest(data, "sha256").hexdigest())
            payload = dict(files, **{"node.tgz": _read(path, 64 << 20)})
            sums = "".join(f"{digest}  {name}\n" for name, digest in sorted(pins.items())).encode()
            for name, body in payload.items():
                add(name, BytesIO(body), len(body), sha256(body).hexdigest())
            row = tarfile.TarInfo("SHA256SUMS")
            row.mode, row.size = 0o600, len(sums)
            tar.addfile(row, BytesIO(sums))
        stream.seek(0)

    success = dict(schema="autograde.first-class-build-check.v1", release=FIRST_CLASS, action="build-check",
                   edition=edition, arch="amd64", cpu="amd64", ubuntu="24.04", node=version, npm=npm,
                   ok=True, stage="build-check", code="built", signal=None, temporary_removed=True,
                   installed=False, grading_verified=False, production_approved=False,
                   message="임시 빌드가 완료됐습니다. 설치·채점·운영 승인은 별도로 확인하세요.")
    events = [success]
    if inject:
        events.insert(0, dict(success, ok=False, stage="web_build", code="web_signal", signal="SIGSEGV",
                             message="Next.js 빌드 작업자가 SIGSEGV 신호로 종료됐습니다. 원인은 확인되지 않았습니다. "
                                     "설치를 중단하고 이 점검 결과만 공급사에 전달하세요."))
    return setup, stage, pins, events


def trial(media, edition, kind, work=None, node=None, output=None, verify=None, doctor=None):
    runner.check_profile()
    _require(edition in pub.kit.EDITIONS, ERROR)
    branch = "26" if kind == "http" else kind
    version, npm, pin = VERSIONS[branch]
    if kind == "http":
        _require(doctor is None, ERROR)
        inputs = lambda: http_inputs(media, edition)
    else:
        inputs = lambda: doctor_inputs(media, edition, kind, doctor)
    setup, stage, pins, expected = inputs()
    record = dict(release=FIRST_CLASS, edition=edition, kind=kind, ubuntu="24.04", arch="amd64",
                  node=version, npm=npm, node_sha256=pin, inputs=pins, setup_sha256=sha256(setup.encode()).hexdigest(),
                  image=IMAGE, network="none", host_mounts=False, host_docker_socket=False, emulated=True,
                  installed=False, grading_verified=False, production_approved=False, passed=True,
                  temporary_container_removed=True, result=expected)
    if kind != "http":
        record["synthetic_signal"] = "SIGSEGV" if "wrapper" in pins else None
    data = (json.dumps(record, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode()
    if verify:
        _require(not any((node, output, work)) and _read(verify, 16384) == data, ERROR)
        return
    _require(node and work and output and not os.path.lexists(output)
             and output.parent.resolve(strict=True) == output.parent and not output.is_relative_to(media)
             and not output.is_relative_to(work), ERROR)
    _require(sha256(_read(node, 64 << 20)).hexdigest() == pin, ERROR)
    original = runner.profile.trusted(work)
    engine = runner.profile.engine
    host = engine.Engine(engine.stamp(work), "amd64")
    _require(engine.image(work, host) == IMAGE, ERROR)
    with TemporaryFile(dir=output.parent) as stream:
        stage(stream, node, output.parent)
        print(edition, version, kind, "offline", flush=True)
        with host.container(IMAGE, "bash", "-ec", setup, "offline", edition) as job:
            proc = subprocess.run([*host.command, "start", "-ai", job], env=host.env, cwd="/",
                                  stdin=stream, capture_output=True, timeout=2100)
            if proc.returncode:
                import re
                print("exit", proc.returncode, re.findall(
                    rb'\b(?:SIG[A-Z]{3,7}|[A-Za-z]+Error|line \d+|build-check failed|Checking ASGI|input|receipt|timeout|node_runtime|path|cleanup|web_signal|web_build_failed)\b',
                    proc.stderr[-4096:])[-14:], flush=True)
            _require(proc.returncode == 0 and len(proc.stdout) < 16384
                     and pub.x86.encode(json.loads(proc.stdout)) == pub.x86.encode(expected), ERROR)
    _require(runner.profile.trusted(work) == original and sha256(_read(node, 64 << 20)).hexdigest() == pin, ERROR)
    setup2, _, pins2, expected2 = inputs()
    _require((setup, pins, expected) == (setup2, pins2, expected2), ERROR)
    _write(output, data)


if __name__ == "__main__":
    cli = ArgumentParser(allow_abbrev=False)
    cli.add_argument("--edition", choices=pub.kit.EDITIONS, required=True)
    cli.add_argument("--kind", choices=(*VERSIONS, "http"), required=True)
    for arg in ("media", "doctor", "work", "node", "output", "verify"):
        cli.add_argument("--"+arg, type=_cli_path, required=arg == "media")
    args = cli.parse_args()
    if not (__debug__ and sys.flags.isolated and sys.flags.no_site and sys.flags.dont_write_bytecode
            and sys.version_info[:2] == (3, 12) and os.getuid() == os.geteuid() != 0
            and ((args.verify and not (args.node or args.work or args.output))
                 or (not args.verify and args.node and args.work and args.output))):
        cli.error("Use python3.12 -ISB with --verify PATH or --node FILE --work BUILDER --output NEW.")
    os.umask(0o077)
    trial(**vars(args))
    print(args.edition, args.kind, "verified" if args.verify else "passed")
