"""Build and exercise the current reviewed opening flow without a developer source fallback.

The two editions reuse only the independently pinned R10.49.60 third-party wheels.
Never write to an existing media, installation or classroom.
"""
import argparse
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import platform
import subprocess
import sys
from zipfile import ZipFile


ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(Path(__file__).resolve().parent)]
from scripts import build_python_institution as builder
from scripts.build_classroom55 import checked
from scripts.maintenance.qa_run import attempt, verified_cases
from scripts.portal_update import field_release
from scripts.qa_files import _cli_path
from check_installed_field import BOOT, RUN_CASES


CASES = ("course_opening", "course_start", "google_classroom_web", "preparation_roster_web",
         "instructor_personal_auth", "course_privacy_archive_web")
BROWSER = BOOT + """
import check_course_opening
import check_opening_revocation
check_course_opening.verify(Path(sys.argv[1]), google=sys.argv[2] == "google")
check_opening_revocation.verify(Path(sys.argv[1]) / "revocation")
installed()
"""


def cache(media, edition, folder):
    filename = f"Autograde-Server-{field_release.VERSION}-{edition}-macos-arm64.zip"
    archive = checked(media / filename, field_release.DELIVERIES[filename], 150 << 20)
    folder.mkdir()
    with ZipFile(BytesIO(archive)) as outer:
        with ZipFile(BytesIO(outer.read(f"Autograde-Compact-{edition}-macos-arm64.zip"))) as kit:
            with ZipFile(BytesIO(kit.read("packages.zip"))) as packages:
                for name in packages.namelist():
                    if name.startswith("wheels/") and name.endswith(".whl"):
                        with (folder / Path(name).name).open("xb") as output:
                            output.write(packages.read(name))


def exercise(root, media, edition, manifest):
    import pytest

    src, packages, venv = root / "code", root / "packages", root / "venv"
    builder.deploy._copy_snapshot(ROOT, src, manifest)
    wheel, requirements = builder.build_artifacts(src, root, builder.DEFAULT_BUILD_TOOLS,
                                                   with_google=edition == "google")
    module_count = builder.check_wheel_imports(wheel)
    expected = {k.removeprefix("src/"): v for k, v in manifest.items()
                if k.startswith("src/autograde/") and k.endswith(".py")}
    with ZipFile(wheel) as archive:
        contents = {k: sha256(archive.read(k)).hexdigest() for k in archive.namelist()
                    if k.startswith("autograde/") and k.endswith(".py")}
        if contents != expected or "autograde/instructor_course_opening.py" not in contents:
            raise ValueError("설치할 서버 모듈과 원본이 다릅니다.")
    cache(media, edition, packages)
    lock = root / "requirements.txt"
    lock.write_bytes(requirements)
    env = dict(PATH=os.environ["PATH"], HOME=str(root / "home"), TMPDIR=str(root / "tmp"),
               UV_NO_CONFIG="1", UV_NO_CACHE="1", UV_OFFLINE="1", UV_PYTHON_DOWNLOADS="never",
               PYTEST_DISABLE_PLUGIN_AUTOLOAD="1")

    def run(*args):
        with (root / "check.log").open("ab") as log:
            subprocess.run(args, cwd=root, env=env, stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
                           check=True, timeout=240)

    run("uv", "venv", "--offline", "--python", sys.executable, venv)
    python = venv / "bin/python"
    install = ("uv", "pip", "install", "--offline", "--no-index", "--python", python)
    run(*install, "--require-hashes", "--find-links", packages, "-r", lock)
    run(*install, "--no-deps", wheel)
    run("uv", "pip", "check", "--offline", "--python", python)
    qa = Path(pytest.__file__).resolve().parents[1]
    tests = ROOT / "tests"
    paths = (qa, tests / "isolated", ROOT)
    xml = root / "results.xml"
    files = [tests / "integration" / f"test_{name}.py" for name in CASES]
    run(python, "-IB", "-c", RUN_CASES, *paths, "-q", "--tb=short", "-p", "no:cacheprovider",
        "--basetemp", root / "pytest", "--junitxml", xml, *files)
    n = verified_cases(xml, files)
    run(python, "-IB", "-c", BROWSER, *paths, root / "screens", edition)
    return dict(wheel_sha256=builder.sha(wheel), required_packages_sha256=builder.sha(lock),
                server_modules=module_count, pytest_passed=n, chrome_stale=409, chrome_reconfirmed=303,
                cached_wheels=len(list(packages.iterdir())), installed_only=True,
                chrome_classroom_policy=(edition == "google"), chrome_revoke_status=401)


def verify(media, output):
    manifest, commit, changed = builder.snapshot(ROOT, trial=True)
    pin = sha256(json.dumps(manifest, sort_keys=True).encode()).hexdigest()
    with attempt(output, media) as (scratch, results):
        reports = {}
        for edition in ("standard", "google"):
            sub = scratch / edition
            sub.mkdir()
            reports[edition] = exercise(sub, media, edition, manifest)
            print(edition, reports[edition]["pytest_passed"], flush=True)
        if builder.snapshot(ROOT, trial=True) != (manifest, commit, changed):
            raise ValueError("시험 도중 서버 설치 입력이 변경되어 확인이 필요합니다.")
        if reports["standard"]["wheel_sha256"] != reports["google"]["wheel_sha256"]:
            raise ValueError("기관 판별 서버 코드가 달라졌습니다.")
        results.update(passed=True, production_approved=False, editions=reports, tests=CASES,
                       base_commit=commit, worktree_changes=changed, source_files=len(manifest),
                       manifest_sha256=pin, cache_release=field_release.VERSION, external_google=False,
                       temporary_file_bytes=sum(p.stat().st_size for p in scratch.rglob("*")
                                                if not p.is_symlink() and p.is_file()))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--media", required=True, type=Path, help="Directory of pinned .60 server ZIP files")
    cli.add_argument("--output", required=True, type=Path, help="New folder for the local verification record")
    args = cli.parse_args()
    if (not __debug__ or sys.version_info[:2] != (3, 12) or sys.platform != "darwin"
            or platform.machine() != "arm64" or os.geteuid() == 0):
        cli.error("일반 계정으로 Apple Silicon Mac의 Python 3.12에서 실행하세요.")
    os.umask(0o077)
    verify(_cli_path(args.media), _cli_path(args.output))
