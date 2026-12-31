"""Interleave two verified server wheels with the same 25-seat synthetic IDE exercise.

No deployment files, credentials, personal identifiers, host sockets in a
container, or external image pulls. Use a Mac with the bundled Python image.
"""
from argparse import ArgumentParser
from hashlib import sha256
import json
from math import ceil
import os
from pathlib import Path
import platform
import subprocess
import sys
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
SEQUENCES = {46: (45, 46, 46, 45), 49: (48, 49, 49, 48)}
BACKENDS = {45: "c3491ca7f28adfee2759d429da4bc43eed4735dff340dce46c5c2d25c64a4924",
            46: "b1292f36c4cb73c19fbcbb78f53ccb38b25973aa2b4fa2f13ef174fff0660541",
            48: "b1292f36c4cb73c19fbcbb78f53ccb38b25973aa2b4fa2f13ef174fff0660541",
            49: "0f5a75581bc79273bf398df1539d12be0f371018e8f7bbf2a9f66c22b6bc7a9f"}


def run_cohort(site, target, image):
    # Use pytest's normal fixtures but import the already installed distribution.
    sys.path[:0] = [str(site), str(HERE)]
    import pytest
    from autograde import fixed_stdio_grader as backend
    module = Path(backend.__file__).resolve()
    assert module.is_relative_to(site) and sha256(module.read_bytes()).hexdigest() == BACKENDS[target]
    os.environ["PYTEST_DISABLE_PLUGIN_AUTOLOAD"] = "1"
    code = pytest.main(["-q", "-s", "-o", "addopts=", "-o", "pythonpath=", "-p", "no:cacheprovider",
                        "--isolated-grading-image", image, str(HERE / "test_fixed_stdio_capacity.py") +
                        "::test_twenty_five_concurrent_receipts_four_actual_oci_workers[python-workshop]"])
    assert code == 0
    assert all(Path(m.__file__).resolve().is_relative_to(site) for n, m in sys.modules.items()
               if n.startswith("autograde.") and getattr(m, "__file__", None))


def decode(log, target):
    assert target in BACKENDS

    def record(key):
        line, = [line for line in log.splitlines() if line.startswith(key + " ")]
        return json.loads(line.split(" ", 1)[1])

    timing, metrics = record("OCI_TIMING"), record("ISOLATED_CAPACITY")
    assert metrics["students"] == metrics["unique_receipts"] == metrics["grade_calls"] == 25
    assert metrics["peak_grading_jobs"] == metrics["worker_count"] == 4
    assert metrics["remaining_instance_containers"] == 0
    assert metrics["exercise"] == "bicycle" and metrics["language"] == "python"
    assert timing["grade"]["calls"] == 25 and timing["create_admission"]["calls"] == 125
    physical = timing["inspect"]["calls"]
    assert type(physical) is int
    if target == 49:
        assert metrics["logical_image_checks"] == 25
        assert ceil(25 / 4) <= physical <= 25
    else:
        # Historical transcripts predate the extra counter. Every check in
        # those releases necessarily invoked the runtime exactly once.
        assert physical == 25
        if "logical_image_checks" in metrics:
            assert metrics["logical_image_checks"] == 25
    stages = {"create", "start", "rm"} if target == 45 else {"run"}
    assert set(timing) == stages | {"grade", "create_admission", "inspect"}
    assert all(timing[stage]["calls"] == 125 for stage in stages)
    return {"version": "R10.49." + str(target), "timings": timing, "metrics": metrics}


def verified_archive(folder, target):
    """Pin the whole server before installing anything, even for identical backends."""
    import build_quiz_recovery_institution as before
    import build_fast_classroom as after
    if target in (45, 46):
        release = before if target == 45 else after
        return release.read_verified(folder, "standard")
    from portal_update import next_release, lab_release
    release = {48: next_release, 49: lab_release}[target]
    assert release.VERSION == f"R10.49.{target}"
    return after.legacy._read_edition(folder, "standard", release.ARCHIVES)


def compare(args):
    sys.path.insert(0, str(ROOT / "scripts"))
    import build_bicycle_institution as provider
    from faculty_live import IMAGE

    assert not os.environ.get("DOCKER_HOST")
    assert subprocess.check_output(["docker", "context", "inspect", "--format",
                                    "{{.Endpoints.docker.Host}}"], text=True, timeout=10).startswith("unix:///")
    version = subprocess.check_output(["docker", "version", "--format", "{{.Server.Version}}"],
                                      text=True, timeout=15).strip()
    subprocess.run(["docker", "image", "inspect", IMAGE], stdout=subprocess.DEVNULL, timeout=15, check=True)
    rows, pins = [], {}
    for target in SEQUENCES[args.target]:
        folder = args.after if target == args.target else args.before
        data, _, pin = verified_archive(folder.resolve(strict=True), target)
        pins[f"R10.49.{target}"] = pin
        with TemporaryDirectory(prefix="ag-class-bench-") as tmp:
            work = Path(tmp).resolve()
            archive = work / "standard.tar.gz"
            archive.write_bytes(data)
            with provider.installed_site(provider.builder(), archive, args.wheelhouse) as (site, _):
                child = subprocess.run([sys.executable, "-IB", __file__, "--cohort", str(site), str(target), IMAGE],
                                       cwd=work, text=True, stdout=subprocess.PIPE, timeout=320)
                if child.returncode:
                    print(child.stdout[-2500:], file=sys.stderr)
                    raise RuntimeError("Synthetic classroom failed")
                row = decode(child.stdout, target)
        assert not work.exists()
        rows.append(row)
        print(row["version"], row["metrics"]["admission_to_all_published_seconds"], file=sys.stderr, flush=True)
    return dict(synthetic=True, loopback=True, portal_display_tested=False, production_approved=False,
                archives=pins, grading_image=IMAGE, docker=version, python=platform.python_version(),
                platform=platform.system(), arch=platform.machine(), temporary_classes_removed=True, trials=rows)


if __name__ == "__main__":
    if not sys.flags.isolated or not __debug__ or sys.version_info[:2] != (3, 12):
        raise RuntimeError("Use Python 3.12 -IB")
    os.umask(0o077)
    if sys.argv[1:2] == ["--cohort"]:
        run_cohort(Path(sys.argv[2]), int(sys.argv[3]), sys.argv[4])
    else:
        parser = ArgumentParser(description=__doc__, allow_abbrev=False)
        parser.add_argument("--target", type=int, choices=tuple(SEQUENCES), default=46,
                            help="Compare .45 with .46 (default) or .48 with .49")
        for arg in ("before", "after", "wheelhouse"):
            parser.add_argument("--" + arg, type=Path, required=True)
        print(json.dumps(compare(parser.parse_args()), indent=2))
