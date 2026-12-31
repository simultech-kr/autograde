"""Cross-CPU smoke test for the exact exercise ZIPs in the classroom release.

Needs an already-local, pinned multi-architecture Python OCI index, a Linux
Docker engine with both child images, Playwright and Chrome. No pulls, installs,
student files, host mounts, changes to Docker contexts or server writes.
"""
from __future__ import annotations

import argparse
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import platform
from tempfile import TemporaryDirectory
from zipfile import ZipFile

import test_institution_own_lesson as lesson
from scripts.grading import build_python_runtime as pins, prepare_runtime as runtime

INDEX = "docker.io/library/python@sha256:" + pins.INDEX
TARGETS = {"arm64": "aarch64", "amd64": "x86_64"}
OPTIONS = ("--network=none", "--read-only", "--cap-drop=ALL", "--security-opt=no-new-privileges",
           "--user=65534:65534", "--pids-limit=16", "--memory=96m", "--cpus=1",
           "--entrypoint=/usr/local/bin/python3", "-i")


def _workshop(archive):
    with TemporaryDirectory() as work:
        addition, _, _ = lesson._author(archive, Path(work).resolve())
    assert sha256(addition).hexdigest() == lesson.ASSIGNMENT.digest
    # Bind all executable examples to the fixed instructor package, including
    # between the browser export above and the second read below.
    raw = archive.read_bytes()
    assert (len(raw), sha256(raw).hexdigest()) == lesson.WORKSHOP
    with ZipFile(BytesIO(raw)) as z:
        bicycle = z.read("lab/bicycle-120/instructor-only/Autograde-Instructor-Python.zip")
        examples = [z.read(f"instructor-only/attempt-{n}/main.py") for n in (1, 2, 3)]
    assert sha256(bicycle).hexdigest() == lesson.bulk.PRIVATE_ZIP
    programs = []
    with ZipFile(BytesIO(addition)) as z:
        for label in ("negative", "solution"):
            with ZipFile(BytesIO(z.read(label + ".zip"))) as program:
                programs.append(program.read("main.py"))
    return {"bicycle": (bicycle, examples, [60, 120, 60], 7),
            "addition": (addition, programs, [70, 100], 2)}


def _engine():
    # Use the same local Unix socket guard as the classroom installer. It still
    # requires a native host engine, while individual runs specify their CPU.
    host = runtime.NATIVE.get(platform.machine().lower())
    if host not in TARGETS:
        raise ValueError("Unsupported host CPU")
    before = runtime.ARCH
    try:
        runtime.ARCH = host
        call, _ = runtime.local_engine(runtime.docker)
    finally:
        runtime.ARCH = before
    return host, call


def _image(call, arch, material):
    manifest = pins.PINS[arch][0]
    selection = ("--platform", f"linux/{arch}")
    metadata = call("image", "inspect", *selection, INDEX, "--format", "{{.Os}} {{.Architecture}} {{.Id}}")
    assert metadata == f"linux {arch} sha256:{manifest}", "Missing or mismatched local child manifest"

    def run(source, stdin):
        return call("run", "--rm", "--pull=never", *selection, *OPTIONS, INDEX, "-ISB", "-c",
                    source, stdin=stdin, timeout=40)

    probe = run("import os; print(os.uname().machine); " + runtime.PROBE, b"41\n")
    assert probe == f"{TARGETS[arch]}\npython-3.12.14 1000"
    outputs, runs = {}, 0
    for key, (archive, programs, expected, count) in material.items():
        with ZipFile(BytesIO(archive)) as z:
            tests = json.loads(z.read("document.json"))["tests"]
        assert len(tests) == count and sum(c["weight"] for c in tests) == max(expected)
        scores = []
        for code in programs:
            score = 0
            for case in tests:
                actual = run(code.decode(), case["input"].encode())
                runs += 1
                if actual == case["output"].strip():
                    score += case["weight"]
            scores.append(score)
        assert scores == expected, (arch, key, scores)
        outputs[key] = scores
    return {"manifest": manifest, "runs": runs, "scores": outputs, "probe": "ok"}


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--workshop", required=True, type=Path)
    args = parser.parse_args()
    if not __debug__:
        parser.error("Requires enabled assertions")
    host, call = _engine()
    material = _workshop(args.workshop)
    results = {arch: dict(native_cpu=host == arch, **_image(call, arch, material)) for arch in TARGETS}
    assert results["amd64"]["scores"] == results["arm64"]["scores"]
    print(json.dumps(dict(host_cpu=host, index=pins.INDEX, results=results,
                          simulated_scores=True, official_submissions=False, seat_handoff_tested=False)))


if __name__ == "__main__":
    main()
