"""Single extraction for the Mac smoke test and two isolated, sequential portal installs.

Run as an ordinary Apple Silicon desktop user with synthetic data. The two
servers and all student profiles remain separate. No external URLs or accounts.
"""
import argparse
import json
import os
from pathlib import Path
import platform
import re
import runpy
import stat
import subprocess
import sys
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_rubric_installation import ROOT, Installation
from installed_mac_seat import exercise_seat
from institution_guard import check_ports, exclusive_rehearsal

from autograde.platform_runner_image import RunnerImageAvailabilityChecker, normalize_runner_image
from scripts.ide.package_macos_seat import PROGRESS_VERSION, SERVERS, INSTALLERS, _digest, _validated_pin
from scripts.maintenance import qa_run, verified_builds
from scripts.qa_files import _cli_path, _read


def _size(folder):
    return sum(meta.st_size for p in folder.rglob("*") if stat.S_ISREG((meta := p.lstat()).st_mode))


def _signature(bundle):
    subprocess.run(["/usr/bin/codesign", "--verify", "--deep", "--strict", bundle], check=True, timeout=120)
    result = subprocess.run(["/usr/bin/codesign", "-d", "--verbose=4", bundle], check=True,
                            timeout=15, capture_output=True)
    one, = re.findall(rb"^CandidateCDHashFull sha256=([a-f0-9]{64})$", result.stderr, re.M)
    return one.decode("ascii")


def _server(options, mode, bundle, cdhash):
    folder = options.output / mode
    args = SimpleNamespace(
        archive=getattr(options, mode),
        sha256=SERVERS["legacy"] if mode == "legacy" else INSTALLERS["standard", 2],
        operator="standard", image=options.image, offline=options.offline,
        mac_ide=options.mac_ide, mac_sha256=options.mac_sha256,
        mac_extension=PROGRESS_VERSION, mac_polling=mode,
    )
    with qa_run.attempt(folder, ROOT.parent / "output") as (stage, log):
        check_ports()
        assert _signature(bundle) == cdhash and _digest(args.archive) == args.sha256
        app = Installation(stage, args, log)
        exercise_seat(app, args, verified_bundle=bundle)
        check_ports()
        assert log["mac_cdhash"] == cdhash and len(log["routes"]) == 2
        assert _signature(bundle) == cdhash and _digest(args.archive) == args.sha256
        log.update(passed=True, synthetic=True, production_approved=False, temporary_file_bytes=_size(stage))
    summary = folder / "summary.json"
    assert _validated_pin(summary, args.mac_sha256, mode, version=PROGRESS_VERSION) == cdhash
    print("verified and cleaned", mode, flush=True)


def run(options):
    trial = runpy.run_path(str(ROOT / "scripts/ide/check-python-mac-trial.py"))
    sys.path.append(str(ROOT / "scripts"))
    image = normalize_runner_image(options.image)
    RunnerImageAvailabilityChecker().check(image)
    assert _digest(options.mac_ide) == options.mac_sha256
    assert _digest(options.legacy) == SERVERS["legacy"]
    assert _digest(options.disabled) == INSTALLERS["standard", 2]
    version = PROGRESS_VERSION
    with exclusive_rehearsal():
        options.output.mkdir(mode=0o700)
        with qa_run.attempt(options.output / "shared", ROOT.parent / "output") as (stage, log):
            bundle = trial["unpack"](options.mac_ide, options.mac_sha256, stage, version)
            cdhash = _signature(bundle)
            print("verified shared extraction", flush=True)
            rotation = trial["exercise"](bundle, image, stage)
            trial["publish"](options.output / "qa", version, options.mac_sha256, rotation)
            assert not any((stage / "seat").iterdir())
            print("verified graphical launch and student rotation", flush=True)
            for mode in ("legacy", "disabled"):
                _server(options, mode, bundle, cdhash)
            assert _digest(options.mac_ide) == _digest(stage / "pinned.zip") == options.mac_sha256
            assert not any((stage / "seat").iterdir())
            verified_builds.idle(stage)
            log.update(passed=True, production_approved=False, synthetic=True, extractions=1,
                       mac_ide_sha256=options.mac_sha256, mac_cdhash=cdhash, extension=version,
                       temporary_file_bytes=_size(stage))
        assert json.loads(_read(options.output / "shared/summary.json", 4096)) == dict(log, scratch_removed=True)
    print("verified both portals and removed shared extraction", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("mac-ide", "legacy", "disabled", "offline", "output"):
        parser.add_argument("--" + name, required=True, type=_cli_path)
    parser.add_argument("--mac-sha256", required=True)
    parser.add_argument("--image", required=True)
    args = parser.parse_args()
    if not __debug__ or sys.platform != "darwin" or platform.machine() != "arm64" or os.geteuid() == 0:
        parser.error("Apple Silicon의 일반 계정에서 최적화를 끈 Python으로 실행하세요.")
    if not re.fullmatch("[0-9a-f]{64}", args.mac_sha256):
        parser.error("별도로 확인한 Mac IDE ZIP 지문을 지정하세요.")
    if (not re.fullmatch(r"/private/tmp/aglab\.[a-zA-Z0-9]{8}/test", str(args.output))
            or args.output.parent.resolve(strict=True) != args.output.parent
            or args.output.parent.stat().st_uid != os.geteuid()
            or args.output.parent.stat().st_mode & 0o077 or os.path.lexists(args.output)
            or args.output.is_relative_to(args.offline.resolve())):
        parser.error("mktemp로 만든 시험 전용 폴더 아래 새 test 경로를 지정하세요.")
    os.umask(0o077)
    run(args)


if __name__ == "__main__":
    main()
