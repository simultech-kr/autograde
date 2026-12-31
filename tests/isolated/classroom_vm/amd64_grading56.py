"""Cross-architecture rehearsal. Mac Python from a .56–.59 wheel + emulated amd64 OCI.

The normal image installer correctly refuses mismatched hosts. This QA-only
runner checks the actual layer/config/manifest digests and assigns a temporary
local name to the same OCI blobs. Never run with production data or a remote engine.
"""
from argparse import ArgumentParser
from contextlib import contextmanager
from hashlib import sha256
from importlib.resources import files
from io import BytesIO
import json
import os
from pathlib import Path
import platform
import secrets
import subprocess
import sys
import tarfile
import tempfile
from tempfile import TemporaryDirectory
from types import ModuleType
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
try:
    from scripts.portal_update import board_release, refresh_release, session_release, start_release
    from scripts.qa_files import _cli_path, _read, _require
finally:
    sys.path.pop(0)

CLASS = {
    "standard": "be06af744bfc4541e830c3e8845278c43a8ae3371411c543d78a5d0fb8f79252",
    "google": "d1dce6e8ba760660701fa13b0cd9256ac122c1a388fc145b17096adb176b670b",
}
SEAT_CLASS = {
    "standard": "20d7028fd2f9cd0dadfc27f69e608cb0bc30f527ffbc6ca9ed07ad1df993a684",
    "google": "3316fc4455c8e69024f228a717add2d8b39bcd043fbb37d8427c2e744e83e071",
}
BOARD_CLASS = {
    "standard": "ebb34bb9472025a188e75efe10d62dbb984d3fed306e6a23c75b79870e52f1d8",
    "google": "0d7ca56233dbbdded34584e8669ffdf7d623093b5a5270f2caa0746bad5013ab",
}
REFRESH_CLASS = {
    "standard": "5450ffd8335eeca9060edeea6082927cac7aeeb2472c21b4fc6bda7dd94e2658",
    "google": "fc023de9b2c653881a33d1173d77871b31194472db726af0f0bafaf3de07e287",
}
RELEASES = {
    56: (start_release, CLASS),
    57: (session_release, SEAT_CLASS),
    58: (board_release, BOARD_CLASS),
    59: (refresh_release, REFRESH_CLASS),
}
GRADER = "f0ff008088daa3d853843b00949f448d7bab78904a957aa0c3603d344d9bef60"
ARCHIVE = "b66ec3bbadb76b01979091e70db5c977abd24616f6d6733512af3396a44e8567"
MANIFEST = "4427763a1ba36f5aa8f656a03e5d00f3b8d61f5dd950c73df6c14f8c7640f8ab"
FIXTURE = "f585ba44a053d19ca21987cdde8619b681ad38a741569b54e9d1eeadd044aaf3"
SAMPLE = ROOT / "scripts/demo_python_class.py"


def check(blob, pin):
    _require(sha256(blob).hexdigest() == pin, "Unexpected rehearsal artifact")
    return blob


def components(media, edition, release=56):
    _require(type(release) is int and release in RELEASES, "Unknown rehearsal release")
    spec, pins = RELEASES[release]
    _require(edition in pins and spec.VERSION == f"R10.49.{release}", "Unknown rehearsal edition")
    name = f"Autograde-Classroom-{spec.VERSION}"
    source = media / name / f"{name}-{edition}-ubuntu-amd64.zip"
    data = check(_read(source, 180 << 20), pins[edition])
    with ZipFile(BytesIO(data)) as bundle:
        grader = check(bundle.read("grader/Autograde-Python-Grader-linux-amd64.pyz"), GRADER)
        kit = bundle.read(f"server/Autograde-Compact-{edition}-ubuntu-amd64.zip")
    with ZipFile(BytesIO(kit)) as inner:
        archive = check(inner.read("server.tar.gz"), spec.ARCHIVES[edition])
    with tarfile.open(fileobj=BytesIO(archive)) as server:
        (member,) = [p for p in server if p.name.startswith("Autograde-Institution-Python/source/release/")
                     and p.name.endswith(".whl") and p.isfile()]
        wheel = check(server.extractfile(member).read(), spec.WHEEL)
    with ZipFile(BytesIO(grader)) as pyz:
        return wheel, check(pyz.read("python.tar"), ARCHIVE)


def disposable_archive(archive, tag):
    # Only the two import indexes have a temporary tag. All OCI content digests remain unchanged.
    check(archive, ARCHIVE)
    buf = BytesIO()
    with tarfile.open(fileobj=BytesIO(archive)) as src, tarfile.open(fileobj=buf, mode="w") as out:
        for member in src:
            payload = src.extractfile(member).read()
            if member.name == "index.json":
                item = json.loads(payload)
                (desc,) = item["manifests"]
                _require(desc["digest"] == "sha256:" + MANIFEST and desc["platform"] ==
                         {"os": "linux", "architecture": "amd64"}, "OCI target")
                desc["annotations"] = {"io.containerd.image.name": "docker.io/library/" + tag,
                                       "org.opencontainers.image.ref.name": tag.split(":")[1]}
                payload = json.dumps(item).encode()
            elif member.name == "manifest.json":
                (item,) = json.loads(payload)
                item["RepoTags"] = ["docker.io/library/" + tag]
                payload = json.dumps([item]).encode()
            elif member.name.startswith("blobs/sha256/"):
                check(payload, member.name.split("/")[-1])
            else:
                _require(member.name == "oci-layout", "OCI contents")
            member.size = len(payload)
            out.addfile(member, BytesIO(payload))
    return buf.getvalue()


def docker(*args, data=None):
    return subprocess.check_output(["docker", *args], input=data, timeout=120).decode().strip()


@contextmanager
def temporary_grader(archive):
    _require(not any(os.environ.get(k) for k in ("DOCKER_CONTEXT", "DOCKER_HOST", "DOCKER_TLS_VERIFY",
                                                 "DOCKER_CERT_PATH", "DOCKER_DEFAULT_PLATFORM")), "Use local Docker")
    endpoint = docker("context", "inspect", "--format", "{{.Endpoints.docker.Host}}")
    _require(endpoint.startswith("unix:///") and Path(endpoint[7:]).is_socket(), "Local Docker socket required")
    os.environ["DOCKER_HOST"] = endpoint
    try:
        with local_image(archive) as ref:
            yield ref
    finally:
        del os.environ["DOCKER_HOST"]


@contextmanager
def local_image(archive):
    _require(docker("info", "--format", "{{.OSType}}/{{.Architecture}}") in ("linux/aarch64", "linux/arm64")
             and "io.containerd.snapshotter.v1" in docker("info", "--format", "{{json .DriverStatus}}"),
             "Use the local ARM Linux engine with containerd")
    repo = "ag-amd64-rehearsal-" + secrets.token_hex(16)
    tag, ref = repo + ":trial", repo + "@sha256:" + MANIFEST

    def exists():
        return docker("image", "ls", "-aq", "--filter", "reference=" + tag)

    def confirmed():
        target = docker("image", "inspect", tag, "--format",
                        "[{{json .Os}},{{json .Architecture}},{{json .RepoDigests}}]")
        system, arch, names = json.loads(target)
        _require(system == "linux" and arch == "amd64" and
                 (ref in names or "docker.io/library/" + ref in names), "Unexpected image")

    _require(not exists(), "Name already in use")
    try:
        docker("image", "load", "--quiet", data=disposable_archive(archive, tag))
        confirmed()
        yield "docker.io/library/" + ref
    finally:
        if exists():
            confirmed()
            docker("image", "rm", "--no-prune", tag)
            _require(not exists(), "Clean up the dedicated rehearsal tag")


def rehearse(fixture, image):
    # Run the reviewed QA module against the wheel with real HTTP and Docker.
    # Observe returned results and issue a real fifth submission before logout.
    demo = ModuleType("classroom_grade_qa")
    exec(compile(check(fixture, FIXTURE), str(SAMPLE), "exec"), demo.__dict__)
    send = demo.submit
    attempts, ids = [], []

    def record(response, expected, prior=None):
        sid, result = response
        previous = result["previous_best"]
        _require(sid not in ids and sid == result["submission_id"] and result["score"] == expected
                 and result["max_score"] == 100, "Unexpected receipt or score")
        if prior is None:
            _require(previous is None, "Another student's score appeared")
        else:
            _require(previous["submission_id"] == ids[prior] and previous["score"] == attempts[prior]["score"],
                     "Wrong previous submission or score")
        ids.append(sid)
        attempts.append(dict(score=result["score"], previous_best=previous and previous["score"]))

    def observe(client, assignment, bundles, source):
        response = send(client, assignment, bundles, source)
        expected, prior = ((60, None), (100, 0), (60, None), (100, 2))[len(ids)]
        record(response, expected, prior)
        if len(ids) == 4:
            partial = files("autograde").joinpath("workshops/python_bicycle/instructor/partial.py").read_bytes()
            repeat = send(client, assignment, bundles, partial)
            record(repeat, 60, 3)
        return response

    demo.submit = observe
    checks = demo.check_restore(image)
    _require(len(ids) == 5, "The resubmission was not graded")
    return checks, attempts


def trial(wheel, archive, fixture, tmp, *, release=56):
    _require(not any(name == "autograde" or name.startswith("autograde.") for name in sys.modules),
             "Use a fresh QA interpreter")
    with ZipFile(BytesIO(check(wheel, RELEASES[release][0].WHEEL))) as z:
        z.extractall(tmp)
    previous = tempfile.tempdir
    try:
        tempfile.tempdir = tmp
        sys.path.insert(0, tmp)
        with temporary_grader(archive) as ref:
            checks, attempts = rehearse(fixture, ref)
        _require(all(Path(m.__file__).resolve().is_relative_to(tmp) for name, m in sys.modules.items()
                     if name == "autograde" or name.startswith("autograde.")), "Unpackaged server imports")
        return checks, attempts
    finally:
        tempfile.tempdir = previous
        sys.path.remove(tmp)


def main():
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--media", type=_cli_path, required=True)
    parser.add_argument("--release", type=int, choices=tuple(RELEASES), default=56)
    parser.add_argument("--output", type=_cli_path, required=True)
    args = parser.parse_args()
    _require(sys.flags.isolated and sys.prefix != sys.base_prefix and sys.dont_write_bytecode and __debug__
             and sys.version_info[:2] == (3, 12) and sys.platform == "darwin" and platform.machine() == "arm64"
             and os.getuid() == os.geteuid() != 0, "Use venv Python 3.12 -IB as a regular Apple Silicon Mac user")
    _require(not os.path.lexists(args.output) and args.output.parent.resolve(strict=True) == args.output.parent
             and args.media.resolve(strict=True) == args.media and not args.output.is_relative_to(args.media),
             "Write to a fresh file outside the original media")
    fixture = check(_read(SAMPLE, 128 << 10), FIXTURE)
    spec, pins = RELEASES[args.release]
    wheel, archive = components(args.media, "standard", args.release)
    _require((wheel, archive) == components(args.media, "google", args.release), "Different wheel or OCI artifacts")
    with TemporaryDirectory(dir=args.output.parent) as tmp:
        checks, attempts = trial(wheel, archive, fixture, tmp, release=args.release)
    result = dict(release=spec.VERSION, archive_sha256=ARCHIVE, manifest_sha256=MANIFEST,
                  grader_sha256=GRADER, wheel_sha256=spec.WHEEL, fixture_sha256=FIXTURE,
                  classroom_files=pins, synthetic=True, host="darwin-arm64", grading="linux/amd64",
                  emulated=True, trial_count=1, temporary_tag_removed=True, production_approved=False,
                  installed_ubuntu_tested=False, google_identity_tested=False, native_x86_tested=False,
                  http_loopback=True, assignments=checks["assignments"], submissions_at_backup=checks["submission_receipts"],
                  materials=checks["material_objects"], restored_mfa=True, old_session_rejected=True,
                  before_restore=attempts[:3], after_restore=attempts[3:], archive_revival_refused=True)
    with args.output.open("x") as out:
        json.dump(result, out, indent=2, sort_keys=True)
        out.write("\n")


if __name__ == "__main__":
    os.umask(0o077)
    main()
