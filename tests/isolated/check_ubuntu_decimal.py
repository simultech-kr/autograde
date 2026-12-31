"""Run the pinned professor example with an installed Ubuntu x86-64 server and six real OCI runs.

Example from the repository root with CPython 3.12, Docker Desktop and local images::

  d=../output/Autograde-Python-R10.49.10
  archive="$d/operations/Autograde-Python-Institution-R10.49.10.zip"
  work=$(mktemp -d)
  unzip -q "$archive" standard/Autograde-Institution-Python.tar.gz -d "$work"
  python3.12 -ISB tests/isolated/check_ubuntu_decimal.py \
    --kit "$work/standard/Autograde-Institution-Python.tar.gz" \
    --sha256 3f32fb0f5fac1c6e0023773b0865591732403471be19d2d9735b464dbf4ee242 \
    --teacher "$d/Autograde-Python-Instructor-Only.zip" \
    --graders "$archive" \
    --wheels build/python-professor-check/ubuntu/wheels --output NEW.json

Use --google with its corresponding archive and reviewed SHA-256. Both editions use the
same amd64 grading image manifest shipped in R10.49.10 (also available locally as the
linux/amd64 child of the pinned Python index). Never passes through a Docker socket,
mounts, network or caller-supplied commands. The transport is test-only: in place of
the normal local Docker CLI, the server sends one request fingerprint per input. The
host permits only the exact fixed lesson, runs the wheel driver in a clean sibling
container and returns its ungraded evidence. Ubuntu does the actual scoring. This
tests neither orphan reconciliation nor native host, network or classroom readiness.
"""
import argparse
from hashlib import sha256
from importlib.util import find_spec
from io import BytesIO
import json
import os
from pathlib import Path
import platform
import re
import sqlite3
import subprocess
import sys
import tarfile
from tempfile import TemporaryDirectory
from threading import Timer
from zipfile import ZipFile


UBUNTU = "sha256:1e131a4aeec7cf326ef23cae17e3d2a8e05df6cd440e1bea807fca3c92a506b9"
GRADER = "f0ff008088daa3d853843b00949f448d7bab78904a957aa0c3603d344d9bef60"
MANIFEST = "4427763a1ba36f5aa8f656a03e5d00f3b8d61f5dd950c73df6c14f8c7640f8ab"
INDEX = "docker.io/library/python@sha256:0f5b26b9518d002b6173fd61daad821fa340635ebfec5bba471013f9ca114579"
DIRECT = f"docker.io/library/autograde-kit-python-312-{MANIFEST[:16]}@sha256:{MANIFEST}"
DRIVER = "a89e4f144ccd60c89ed257835a69501ae8d8d8431ff4159c801a56b57ef47fba"
TEACHER = "95b387c44a63c9ef004a8f06d095bd8225c007bec6446f173f5becfddff8b03c"
KIT = "Autograde-Institution-Python"
RUN = ("docker", "run", "--rm", "--pull=never", "--platform=linux/amd64",
       "--network=none", "--cap-drop=ALL", "--security-opt=no-new-privileges",
       "--read-only", "--user=1000:1000", "--pids-limit=128", "--cpus=2", "--entrypoint=/bin/bash")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def digest(data):
    return sha256(data).hexdigest()


def fingerprint(files):
    return digest(json.dumps({k: digest(v) for k, v in files.items()}, sort_keys=True).encode())


def packet(files):
    stream = BytesIO()
    with tarfile.open(fileobj=stream, mode="w") as archive:
        for name, data in files.items():
            item = tarfile.TarInfo(name)
            item.size, item.mode = len(data), 0o600
            archive.addfile(item, BytesIO(data))
    return stream.getvalue()


def checked_image(graders):
    with ZipFile(graders) as source:
        raw = source.read("amd64/Autograde-Python-Grader-linux-amd64.pyz")
    require(digest(raw) == GRADER, "Expected the reviewed amd64 grading package")
    with ZipFile(BytesIO(raw)) as distribution:
        record = json.loads(distribution.read("inventory.json"))
        require(record["arch"] == "amd64" and record["manifest_sha256"] == MANIFEST
                and digest(distribution.read("python.tar")) == record["archive_sha256"],
                "Grading archive and manifest do not match")
    for ref in (DIRECT, INDEX):
        inspect = subprocess.run(["docker", "image", "inspect", "--platform", "linux/amd64", ref],
                                 capture_output=True, timeout=20)
        if inspect.returncode:
            continue
        item, = json.loads(inspect.stdout)
        require((item["Os"], item["Architecture"], item["Id"]) == ("linux", "amd64", "sha256:" + MANIFEST),
                "Docker must resolve exactly the packaged linux/amd64 manifest")
        return ref, {k: item[k] for k in ("RepoDigests", "Os")}
    raise ValueError("No local immutable amd64 grading image available")


def prepare(args):
    data = args.kit.read_bytes()
    require(digest(data) == args.sha256, "Unexpected server archive")
    with tarfile.open(fileobj=BytesIO(data), mode="r:gz") as source:
        prefix = KIT + "/source/release/"
        requirements = source.extractfile(prefix + "server-requirements.txt").read()
        wheel, = [name for name in source.getnames() if name.startswith(prefix) and name.endswith(".whl")]
        wheel_data = source.extractfile(wheel).read()
    require((b"google-auth==" in requirements) == args.google, "Choose the matching edition")
    with ZipFile(BytesIO(wheel_data)) as dist:
        driver = dist.read("autograde/fixed_stdio_container_driver.py")
    require(digest(driver) == DRIVER, "Unreviewed OCI driver")
    with ZipFile(args.teacher) as teacher:
        lesson = teacher.read("Autograde-Instructor-Python.zip")
    require(digest(lesson) == TEACHER, "Expected the synthetic Decimal example")
    image, observation = checked_image(args.graders)
    runtime = subprocess.check_output([*RUN, "--memory=512m", image, "-ec", "cd /usr/local && tar cf - bin lib"],
                                      timeout=60)
    files = {"kit.tar.gz": data, "runtime.tar": runtime, "lesson.zip": lesson,
             "inspect.json": json.dumps(observation).encode(), "check.py": Path(__file__).read_bytes()}
    allowed = set(re.findall(rb"--hash=sha256:([a-f0-9]{64})", requirements))
    for path in args.wheels.glob("*.whl"):
        require(not path.is_symlink() and path.is_file(), "Expected regular wheels")
        raw = path.read_bytes()
        if digest(raw).encode() in allowed:
            files["wheels/" + path.name] = raw
    return image, packet(files), digest(wheel_data), lesson, driver


def cases(lesson, driver):
    with ZipFile(BytesIO(lesson)) as archive:
        with ZipFile(BytesIO(archive.read("grading.zip"))) as bundle:
            inputs = [test["input"].encode() for test in json.loads(bundle.read("tests.json"))["tests"]]
        require(len(inputs) == 3, "Unexpected example")
        for role in ("solution", "negative"):
            with ZipFile(BytesIO(archive.read(role + ".zip"))) as code:
                source = code.read("main.py")
            for index, stdin in enumerate(inputs):
                stage = "run" if index else "python_first"
                request = json.dumps(dict(language="python", stage=stage, seconds=2)).encode()
                yield {"request.json": request, "stdin.in": stdin, "empty.in": b"",
                       "main.py": source, "driver.py": driver}


def execute(image, files):
    # No dataset or expected outputs enter the grading process. The shim only
    # materializes the already-approved driver and input in disposable tmpfs.
    script = """
    test "$(uname -m)" = x86_64 && test "$(id -u)" = 1000 && test ! -e /var/run/docker.sock || exit 1
    cd /workspace/submission
    tar xf -
    chmod 400 *
    chmod 500 .
    exec /usr/local/bin/python3 -I -B driver.py
    """
    result = subprocess.check_output([*RUN, "--memory=256m", "--tmpfs=/tmp:rw,nosuid,nodev,size=64m",
                                      "--tmpfs=/workspace/submission:rw,nosuid,nodev,noexec,size=1m,uid=1000,gid=1000",
                                      "-i", image, "-ec", script], input=packet(files), timeout=25)
    require(len(result) <= 4096 and result.count(b"\n") == 1, "Invalid driver response")
    return result


BOOT = """
set -euo pipefail
cd /tmp
umask 077
head -c "$1" | tar xf -
tar xf runtime.tar
tar xzf kit.tar.gz
base=/tmp/Autograde-Institution-Python
(cd "$base"; sha256sum --check --quiet SHA256SUMS)
export LD_LIBRARY_PATH=/tmp/lib PATH="/tmp/bin:$PATH" HOME=/tmp/home
export PIP_NO_INDEX=1 PIP_DISABLE_PIP_VERSION_CHECK=1 PIP_FIND_LINKS=/tmp/wheels
mkdir "$HOME"
python3 -IB -m venv /tmp/venv
source /tmp/venv/bin/activate
python -IB -m pip install -q --require-hashes --only-binary=:all: -r "$base/source/release/server-requirements.txt" >&2
python -IB -m pip install -q --no-deps "$base"/source/release/*.whl >&2
python -IB -m pip check >&2
exec python -IB check.py guest "$2" "$3"
"""


def run(args):
    image, payload, wheel, lesson, driver = prepare(args)
    edition = "google" if args.google else "standard"
    cmd = [*RUN, "--memory=2g", "--tmpfs=/tmp:rw,nosuid,nodev,exec,size=900m", "-i",
           UBUNTU, "-c", BOOT, "_", str(len(payload)), edition, image]
    evidence = []
    with subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE) as child:
        timer = Timer(240, child.kill)
        timer.start()
        try:
            child.stdin.write(payload)
            child.stdin.flush()
            for files in cases(lesson, driver):
                marker = fingerprint(files)
                require(child.stdout.readline(100) == ("case " + marker + "\n").encode(),
                        "The installed server did not request the exact reviewed input")
                result = execute(image, files)
                child.stdin.write(result)
                child.stdin.flush()
                evidence.append(dict(request_sha256=marker, response_sha256=digest(result)))
            child.stdin.close()
            report = json.loads(child.stdout.readline(4096))
            require(child.wait(timeout=30) == 0 and not child.stdout.read(1), "Failed Ubuntu validation")
        finally:
            timer.cancel()
            if child.poll() is None:
                child.kill()
    require(report["scores"] == {"solution": 100, "negative": 30} and len(evidence) == 6,
            "Unexpected official validation scores")
    report.update(edition=edition, synthetic=True, production_approved=False, kit_sha256=args.sha256,
                  teacher_sha256=TEACHER, grader_package_sha256=GRADER, grader_manifest_sha256=MANIFEST,
                  runner_image=image, server_wheel_sha256=wheel, driver_sha256=DRIVER, ubuntu_image=UBUNTU,
                  transport="fingerprint-checked sibling OCI via stdio", cases=evidence)
    with args.output.open("x", encoding="utf8") as out:
        out.write(json.dumps(report, indent=2) + "\n")
    print(edition, report["os"], report["architecture"], report["scores"], len(evidence), "OCI runs")


def guest(edition, image):
    from unittest.mock import patch
    import autograde
    from autograde.assignment_admin import AssignmentAdminService
    from autograde.course_admin import CourseAdminService, initialize_course_admin
    from autograde.fixed_stdio_grader import FixedStdioContainerGrader
    from autograde.platform_grader import ProcessResult, SubprocessExecutor
    from autograde.platform_runner_image import _INSPECT_FORMAT
    from autograde.platform_state import PlatformStateStore
    from autograde.settings import AppPaths

    release = platform.freedesktop_os_release()
    active = {f.parent.name for f in Path("/sys/class/net").glob("*/flags") if int(f.read_text(), 16) & 1}
    status = dict(row.split(":", 1) for row in Path("/proc/self/status").read_text().splitlines() if ":" in row)
    require(release["ID"] == "ubuntu" and release["VERSION_ID"] == "24.04" and platform.machine() == "x86_64"
            and os.getuid() == 1000 and active == {"lo"} and not Path("/var/run/docker.sock").exists()
            and int(status["CapEff"], 16) == 0 and int(status["NoNewPrivs"]) == 1,
            "An unprivileged offline Ubuntu 24.04 x86-64 guest is required")
    require(Path(autograde.__file__).is_relative_to("/tmp/venv") and sys.version_info[:2] == (3, 12)
            and (find_spec("google") is not None) == (edition == "google"), "Incorrect installed edition")
    observation = Path("inspect.json").read_bytes()

    def inspect_only(_self, argv, **_kwargs):
        require(tuple(argv) == ("docker", "image", "inspect", "--format", _INSPECT_FORMAT, image),
                "Only local image inspection is permitted")
        return ProcessResult(0, stdout=observation)

    def send(_self, selected, request, _timeout):
        require(selected == image, "Wrong immutable OCI reference")
        marker = fingerprint({f.name: f.read_bytes() for f in request.iterdir()})
        print("case " + marker, flush=True)
        return sys.stdin.buffer.readline(4096)

    with (TemporaryDirectory() as folder, patch.object(SubprocessExecutor, "run", inspect_only),
          patch.object(FixedStdioContainerGrader, "_execute_case", send),
          patch.object(FixedStdioContainerGrader, "reconcile_orphans", return_value=0)):
        paths = AppPaths.from_value(Path(folder) / "data").ensure()
        state = PlatformStateStore(paths.database)
        initialize_course_admin(state)
        service = AssignmentAdminService(state, paths, course_status=CourseAdminService(state).get_course,
                                         grading_runtime="docker", runner_image=image, languages=("python",))
        raw = Path("lesson.zip").read_bytes()
        course = "come2201"
        preview = service.preview_assignment_archive(course, raw)
        require(preview["language"] == "python" and preview["practice_count"] == 2, "Wrong public preview")
        draft = service.import_assignment_archive(course, raw, creation_key="ubuntu-decimal-example",
                                                  review_sha256=preview["sha256"])
        job = service.queue_check(course, draft["draft_id"], draft["revision"], trusted_code_confirmed=True)
        require(service.run_one(), "The assignment job did not run")
        checked = service.get_check(course, job["job_id"])
        require(checked["status"] == "succeeded", "Instructor check failed")
        scores = {case["case"]: case["score"] for case in checked["details"]["cases"] if case["passed"]}
        require(not service.get_draft(course, draft["draft_id"])["published_assignment_id"], "Unexpected release")
    print(json.dumps(dict(scores=scores, os=release["PRETTY_NAME"], python=platform.python_version(),
                          sqlite=sqlite3.sqlite_version, architecture=platform.machine(), uid=os.getuid(),
                          public_examples=2, published=False)), flush=True)


if __name__ == "__main__":
    if sys.argv[1:2] == ["guest"]:
        guest(*sys.argv[2:])
    else:
        parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
        for key in ("kit", "wheels", "teacher", "graders", "output"):
            parser.add_argument("--" + key, type=Path, required=True)
        parser.add_argument("--sha256", required=True)
        parser.add_argument("--google", action="store_true")
        options = parser.parse_args()
        if os.path.lexists(options.output):
            parser.error("Choose a new output file")
        os.umask(0o077)
        run(options)
