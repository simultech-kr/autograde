"""Exercise a real installed Ubuntu Python portal with disposable synthetic classes.

This is supplemental QA, not a native Linux installation/capacity pass. The Ubuntu
process sees no host files or Docker API. Each Py3.12 request is fingerprinted.
The host reconstructs only the pinned exercise and starts an independent disposable
linux/amd64 container for every case. No grade, expected output, code, host command
or filesystem path crosses the protocol. The guest scores each raw driver result.
"""
from argparse import ArgumentParser
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stdout
from hashlib import file_digest
from io import BytesIO
import json
import os
from pathlib import Path
import platform
import queue
import re
import secrets
import subprocess
import sys
import tarfile
import threading
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
try:
    import check_ubuntu_decimal as oci
    import ubuntu_class_stage as stage
finally:
    sys.path.pop(0)

require = stage.require
SOURCES = {
    "negative": "6f9bf87cf3cf2b7f526ccc16b004614a8a7eabdaf8f01b4ceb749a9a64931dd2",
    "solution": "e535bba9015f24849c9fa98b565a36a09a1e6051309063579c874abed01ade89",
    "partial": "b33e4bdeed80d7cfc354081c41e2c64fd617cee7dd6e380f356edc7c35e3755d",
}
INPUTS = (b"30\n", b"50\n", b"31\n", b"63\n", b"125\n")
NONCE = {"web": 16, "feedback": 20}
GUEST_FILES = ("classroom_https", "test_python_https_classroom", "test_python_batch_capacity",
               "python_class_load", "institution_capacity", "institution_capacity_export",
               "institution_web_capacity", "test_python_institution_install",
               "ubuntu_class_activities", "check_ubuntu_decimal", "ubuntu_class_stage", "check_ubuntu_class")
BOOT = stage.INIT + """
head -c "$1" | tar xf -
export AUTOGRADE_CHECK_FOLLOWUP=1
cd server/installation/Autograde-Institution-Python/source
exec ../.venv/bin/python -IB tests/isolated/check_ubuntu_class.py guest "$2" "$3" "$4"
"""


def checked_lesson(lab, edition):
    with lab.open("rb") as stream:
        require(file_digest(stream, "sha256").hexdigest() == stage.LAB, "Wrong Ubuntu bundle")
        with ZipFile(stream) as outer:
            kit, inner = stage.kit_from_setup(outer.read("operations/Autograde-Python-Setup-R10.49.19.zip"), edition)
    image, observation = oci.checked_image(BytesIO(inner))
    with tarfile.open(fileobj=BytesIO(kit), mode="r:gz") as archive:
        wheel, = [name for name in archive.getnames() if name.endswith(".whl") and "/source/release/" in name]
        raw = archive.extractfile(wheel).read()
    with ZipFile(BytesIO(raw)) as installed:
        prefix = "autograde/workshops/python_bicycle/instructor/"
        driver = installed.read("autograde/fixed_stdio_container_driver.py")
        tests = json.loads(installed.read(prefix + "tests.json"))["tests"]
        sources = {name: installed.read(prefix + name + ".py") for name in SOURCES}
    require(oci.digest(driver) == oci.DRIVER and tuple(test["input"].encode() for test in tests) == INPUTS,
            "Wrong driver or cases")
    require({k: oci.digest(v) for k, v in sources.items()} == SOURCES, "Unreviewed source")
    return image, observation, sources, driver, oci.digest(raw)


def rebuild(mode, sources, driver, message):
    """The only variable content is a hexadecimal comment added by the seat fixture."""
    label, suffix, index, marker = message
    require(label in SOURCES and index in "12345" and len(index) == 1, "Unknown example or test")
    require(suffix == "-" or (label != "negative" and len(suffix) == NONCE[mode]
                              and re.fullmatch("[0-9a-f]+", suffix)), "Unknown seat variant")
    source = sources[label] + (b"" if suffix == "-" else b"\n# " + suffix.encode() + b"\n")
    stage_name = "python_first" if index == "1" else "run"
    files = {"main.py": source, "stdin.in": INPUTS[int(index)-1], "empty.in": b"", "driver.py": driver,
             "request.json": json.dumps(dict(language="python", stage=stage_name, seconds=2)).encode()}
    require(oci.fingerprint(files) == marker, "Unexpected case content")
    return files


def validate_runs(mode, counts):
    expected = Counter({"solution": 1, "negative": 1})
    if mode == "web":
        expected.update(("partial", "solution"))
    for number in "12345":
        answers = [(name, suffix) for (name, suffix, i), count in counts.items() if i == number for _ in range(count)]
        fixed = Counter(name for name, token in answers if token == "-")
        unique = [(name, token) for name, token in answers if token != "-"]
        require(fixed == expected and Counter(n for n, _ in unique) == {"solution": 20, "partial": 20}
                and len(set(unique)) == len(unique), "Missing, repeated or unexpected OCI run")
        if number == "1":
            first = Counter(answers)
        else:
            require(Counter(answers) == first, "Incomplete set of inputs for a submission")


def transfer(inspection):
    prefix = stage.SOURCE.relative_to("/tmp").as_posix() + "/"
    files = {"inspect.json": json.dumps(inspection).encode()}
    for name in GUEST_FILES:
        files[prefix + "tests/isolated/" + name + ".py"] = (HERE / (name + ".py")).read_bytes()
    for name in ("demo_python_class.py", "check_python_institution.py"):
        files[prefix + "scripts/" + name] = (stage.ROOT / "scripts" / name).read_bytes()
    return oci.packet(files)


class Exchange:
    """Multiplex bounded requests without blocking other grading workers."""
    def __init__(self, image):
        self.image = image
        self.guard = threading.Lock()
        self.waiters = {}
        self.seq = 0
        self.out = sys.__stdout__.buffer
        threading.Thread(target=self.receive, daemon=True).start()

    def receive(self):
        buf = b""
        while chunk := os.read(0, 4096):
            buf += chunk
            while b"\n" in buf:
                line, buf = buf.split(b"\n", 1)
                seq, data = line.split(b" ", 1)
                with self.guard:
                    self.waiters[int(seq)].put_nowait(data + b"\n")
            require(len(buf) <= 4120, "Oversized case response")

    def send(self, image, request, timeout):
        require(image == self.image, "Wrong image")
        content = {p.name: p.read_bytes() for p in request.iterdir()}
        source = content["main.py"]
        tail = re.search(rb"\n# ([0-9a-f]{16,20})\n\Z", source)
        suffix = tail.group(1).decode() if tail else "-"
        digest = oci.digest(source[:tail.start()] if tail else source)
        label, = [k for k, v in SOURCES.items() if v == digest]
        number = INPUTS.index(content["stdin.in"]) + 1
        marker = oci.fingerprint(content)
        reply = queue.Queue(1)
        with self.guard:
            self.seq += 1
            seq = self.seq
            self.waiters[seq] = reply
            self.out.write(f"case {seq} {label} {suffix} {number} {marker}\n".encode())
            self.out.flush()
        try:
            return reply.get(timeout=timeout)
        finally:
            with self.guard:
                self.waiters.pop(seq, None)


def guest(image, edition, mode):
    from importlib.util import find_spec
    from unittest.mock import patch
    import autograde
    from autograde.fixed_stdio_grader import FixedStdioContainerGrader
    from autograde.platform_grader import ProcessResult, SubprocessExecutor
    from autograde.platform_runner_image import _INSPECT_FORMAT
    sys.path.insert(0, str(HERE))
    from ubuntu_class_activities import run

    info = json.loads((stage.APP / "qa.json").read_bytes())
    release = platform.freedesktop_os_release()
    flags = dict(r.split(":", 1) for r in Path("/proc/self/status").read_text().splitlines() if ":" in r)
    active = {f.parent.name for f in Path("/sys/class/net").glob("*/flags") if int(f.read_text(), 16) & 1}
    require(__debug__ and Path.cwd() == stage.SOURCE and release["ID"] == "ubuntu" and release["VERSION_ID"] == "24.04"
            and os.getuid() == 1000 and int(flags["CapEff"], 16) == 0 and int(flags["NoNewPrivs"]) == 1
            and active == {"lo"} and not Path("/var/run/docker.sock").exists() and platform.machine() == "x86_64",
            "Only disposable offline Ubuntu 24.04/amd64 classrooms are allowed")
    require(Path(autograde.__file__).resolve().is_relative_to(stage.APP / ".venv")
            and sys.version_info[:2] == (3, 12) and info["edition"] == edition
            and (find_spec("google") is not None) == (edition == "google"), "Wrong installed server")
    observation = Path("/tmp/inspect.json").read_bytes()

    def inspect_only(_self, argv, **kwargs):
        require(tuple(argv) == ("docker", "image", "inspect", "--format", _INSPECT_FORMAT, image),
                "Only pinned image inspection is allowed")
        return ProcessResult(0, stdout=observation)

    transport = Exchange(image)
    with (redirect_stdout(sys.stderr), patch.object(SubprocessExecutor, "run", inspect_only),
          patch.object(FixedStdioContainerGrader, "_execute_case", transport.send),
          patch.object(FixedStdioContainerGrader, "reconcile_orphans", return_value=0)):
        metrics = run(image, mode)
    result = dict(metrics=metrics, info=info, python=platform.python_version(), os=release["PRETTY_NAME"],
                  arch=platform.machine(), requests=transport.seq)
    print("result", json.dumps(result, ensure_ascii=False, allow_nan=False), flush=True)


def serve(proc, image, mode, sources, driver):
    counts = Counter()
    hashes = {}
    guard = threading.Lock()

    def respond(seq, files):
        try:
            raw = oci.execute(image, files)
            with guard:
                proc.stdin.write(str(seq).encode() + b" " + raw)
                proc.stdin.flush()
                hashes[seq] = (oci.fingerprint(files), oci.digest(raw))
        except Exception:
            proc.kill()
            raise

    futures = []
    with ThreadPoolExecutor(max_workers=8) as pool:
        for _ in range(225):
            line = proc.stdout.readline(65537)
            if line.startswith(b"result "):
                report = json.loads(line[7:])
                break
            require(line.startswith(b"case ") and len(line) < 200, "Unexpected Ubuntu test stop or packet")
            _, seq, *fields = line.decode("ascii").split()
            require(seq == str(len(futures)+1) and len(fields) == 4, "Invalid test response number")
            files = rebuild(mode, sources, driver, fields)
            counts[tuple(fields[:3])] += 1
            futures.append(pool.submit(respond, int(seq), files))
            if len(futures) % 25 == 0:
                print("OCI", mode, len(futures), flush=True)
        else:
            raise ValueError("Unexpected number of OCI commands")
        for future in futures:
            future.result()
        proc.stdin.close()
        require(proc.wait(timeout=35) == 0 and not proc.stdout.read(1), "Invalid exit")
    require(len(futures) == len(hashes) == report["requests"], "Missing OCI results")
    validate_runs(mode, counts)
    report.update(case_receipts_sha256=oci.digest(json.dumps(sorted(hashes.items())).encode()),
                  approved_answers=sorted(SOURCES), linked_answers=40)
    return report


def run(args):
    record = json.loads(args.record.read_bytes())
    edition = record["edition"]
    require(record["lab"] == stage.LAB and record["kit"] == stage.KITS[edition]
            and record["node"] == stage.NODE and record["python"] == stage.RUNTIME
            and isinstance(record["runid"], str), "Mismatched stage")
    stage.validate_image(record["image"], runid=record["runid"])
    image, inspection, sources, driver, wheel = checked_lesson(args.lab, edition)
    payload = transfer(inspection)
    name = "ag-class-" + secrets.token_hex(10)
    cmd = ["docker", "run", "--rm", "--init", "--name", name, "-i", *stage.FLAGS, record["image"],
           "-c", BOOT, "_", str(len(payload)), image, edition, args.mode]
    with subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE) as child:
        timer = threading.Timer(1200, child.kill)
        timer.start()
        try:
            child.stdin.write(payload)
            child.stdin.flush()
            report = serve(child, image, args.mode, sources, driver)
        finally:
            timer.cancel()
            if child.poll() is None:
                child.kill()
            if child.wait(timeout=30) != 0:
                subprocess.run(["docker", "rm", "-f", name], capture_output=True, timeout=30)
    require(report["info"]["wheel"] == wheel and report["info"]["edition"] == edition,
            "Unexpected wheel after grading")
    report.update(mode=args.mode, edition=edition, synthetic=True, production_approved=False,
                  native_host_rehearsal=False, host_socket_shared=False, kit_sha256=record["kit"],
                  artifact_sha256=record["lab"], grader_manifest_sha256=oci.MANIFEST,
                  driver_sha256=oci.DRIVER, ubuntu_image=record["ubuntu"], payload_sha256=oci.digest(payload),
                  transport="QA fingerprint-only stdio with fresh linux/amd64 Docker siblings",
                  external_network=False, grading_workers=8, passed=True)
    with args.output.open("x") as out:
        json.dump(report, out, indent=2, ensure_ascii=False, allow_nan=False)
        out.write("\n")
    print(edition, args.mode, report["requests"], "OCI cases complete", flush=True)


if __name__ == "__main__":
    os.umask(0o077)
    if sys.argv[1:2] == ["guest"]:
        guest(*sys.argv[2:])
    else:
        parser = ArgumentParser(description=__doc__)
        parser.add_argument("--mode", choices=NONCE, required=True)
        for name in ("lab", "record", "output"):
            parser.add_argument("--" + name, type=Path, required=True)
        choice = parser.parse_args()
        if os.path.lexists(choice.output):
            parser.error("Choose a fresh output path")
        run(choice)
