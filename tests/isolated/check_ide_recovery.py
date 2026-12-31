"""Exercise IDE backup and recovery from fresh standard and Google server wheels.

Reuse only pinned third-party packages from the local .60 installation media.
On success, keep the verification records and remove both disposable installations.
"""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import platform
import subprocess
import sys
from zipfile import ZipFile


ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(Path(__file__).resolve().parent)]
from check_installed_field import BOOT
from check_opening_packages import cache
from scripts import build_python_institution as builder
from scripts.maintenance.qa_run import attempt, verified_cases
from scripts.portal_update import field_release
from scripts.qa_files import _cli_path


CASES = ("restore_extensions", "restore_learning_checkpoints", "recovery_report",
         "backup_ide_health", "operations_ide_changes", "backup_health")
FILES = tuple(ROOT / "tests/unit" / f"test_{name}.py" for name in CASES)
MODULES = ("backup_checkpoints", "backup_extensions", "backup_ide_health",
           "operations_live_view", "operations_live_browser", "operations_readiness")
RUN = BOOT + """
from hashlib import sha256
from importlib import import_module

for name, pin in json.loads(sys.argv.pop(1)).items():
    module = import_module("autograde." + name)
    path = Path(module.__file__).resolve(strict=True)
    assert path.is_relative_to(prefix) and sha256(path.read_bytes()).hexdigest() == pin, name
installed()
import pytest
status = pytest.main(sys.argv[1:])
installed()
sys.exit(status)
"""


def exercise(root, media, edition, manifest):
    import pytest

    source, packages, venv = root / "code", root / "packages", root / "venv"
    builder.deploy._copy_snapshot(ROOT, source, manifest)
    wheel, requirements = builder.build_artifacts(source, root, builder.DEFAULT_BUILD_TOOLS,
                                                  with_google=edition == "google")
    module_count = builder.check_wheel_imports(wheel)
    expected = {name.removeprefix("src/"): pin for name, pin in manifest.items()
                if name.startswith("src/autograde/") and name.endswith(".py")}
    pins = {name: expected[f"autograde/{name}.py"] for name in MODULES}
    with ZipFile(wheel) as archive:
        modules = {item.filename: sha256(archive.read(item)).hexdigest() for item in archive.infolist()
                   if item.filename.startswith("autograde/") and item.filename.endswith(".py")}
        if modules != expected:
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

    python = venv / "bin/python"
    run("uv", "venv", "--offline", "--python", sys.executable, venv)
    install = ("uv", "pip", "install", "--offline", "--no-index", "--python", python)
    run(*install, "--require-hashes", "--find-links", packages, "-r", lock)
    run(*install, "--no-deps", wheel)
    run("uv", "pip", "check", "--offline", "--python", python)
    paths = (Path(pytest.__file__).resolve().parents[1], ROOT / "tests/isolated", ROOT)
    xml = root / "results.xml"
    run(python, "-IB", "-c", RUN, *paths, json.dumps(pins), "-q", "--tb=short", "-p", "no:cacheprovider",
        "--basetemp", root / "pytest", "--junitxml", xml, *FILES)
    return dict(wheel_sha256=builder.sha(wheel), required_packages_sha256=builder.sha(lock),
                server_modules=module_count, installed_modules_sha256=pins, installed_only=True,
                cached_wheels=len(list(packages.iterdir())), offline_pip_check=True,
                pytest_passed=verified_cases(xml, FILES))


def verify(media, output):
    manifest, commit, changed = builder.snapshot(ROOT, trial=True)
    tests = {p.name: builder.sha(p) for p in FILES}
    with attempt(output, media) as (scratch, result):
        reports = {}
        for edition in ("standard", "google"):
            root = scratch / edition
            root.mkdir(mode=0o700)
            reports[edition] = exercise(root, media, edition, manifest)
            print(edition, reports[edition]["pytest_passed"], flush=True)
        if (builder.snapshot(ROOT, trial=True) != (manifest, commit, changed)
                or tests != {p.name: builder.sha(p) for p in FILES}):
            raise ValueError("검사 중 설치 입력 또는 시험 파일이 변경되었습니다.")
        for field in ("wheel_sha256", "pytest_passed"):
            if reports["standard"][field] != reports["google"][field]:
                raise ValueError("표준판과 Google 연동판의 검사 결과가 다릅니다. " + field)
        result.update(passed=True, production_approved=False, synthetic=True, external_google=False,
                      editions=reports, tests=CASES, tests_sha256=tests, base_commit=commit,
                      worktree_changes=changed, source_files=len(manifest), cache_release=field_release.VERSION,
                      manifest_sha256=sha256(json.dumps(manifest, sort_keys=True).encode()).hexdigest(),
                      temporary_file_bytes=sum(p.stat().st_size for p in scratch.rglob("*")
                                               if not p.is_symlink() and p.is_file()))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--media", required=True, type=_cli_path, help="Directory of pinned .60 server ZIP files")
    cli.add_argument("--output", required=True, type=_cli_path, help="New folder for verification records")
    args = cli.parse_args()
    if (not __debug__ or sys.version_info[:2] != (3, 12) or sys.platform != "darwin"
            or platform.machine() != "arm64" or os.geteuid() == 0):
        cli.error("일반 계정으로 Apple Silicon Mac의 Python 3.12에서 실행하세요.")
    os.umask(0o077)
    verify(args.media, args.output)
