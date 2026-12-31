"""Exercise the exact shared retry-release wheel in a private install, then discard it."""
from argparse import ArgumentParser
from hashlib import sha256
from importlib.util import find_spec
from io import BytesIO
import os
from pathlib import Path
import re
import subprocess
import sys
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "tests/isolated")]
from scripts.institution_receiving.receive import _write
from scripts.maintenance import qa_run
from scripts.portal_installer.prepare import verified_server
from scripts.portal_update import retry_release
from scripts.qa_files import _cli_path, _read, _require
from check_rubric_installation import exclusive_rehearsal

WHEEL = "school_autograde-0.1.0-py3-none-any.whl"
PIN = "36162376565246adf73be929d889c98c27b87b146c8b37650d7233ed6a9b98f6"
MODULES = ("grading_recovery", "instructor_grading_recovery", "instructor_navigation",
           "instructor_recovery_browser", "instructor_recovery_progress", "instructor_web", "platform_http")
CASES = ["tests/unit/test_grading_recovery.py", "tests/unit/test_recovery_progress.py",
         "tests/integration/test_instructor_grading_recovery.py",
         "tests/isolated/test_python_budget_recovery.py", "tests/isolated/test_python_recovery.py"]
BOOT = """
from pathlib import Path
import sys
installed = Path(sys.argv.pop(1))
sys.path.insert(0, str(installed))
import autograde
assert Path(autograde.__file__).resolve().is_relative_to(installed)
sys.path.extend(str(Path.cwd() / part) for part in ('', 'tests/integration', 'tests/isolated'))
import pytest
code = pytest.main(sys.argv[1:])
for key, mod in tuple(sys.modules.items()):
    if key == 'autograde' or key.startswith('autograde.'):
        if getattr(mod, '__file__', None):
            assert Path(mod.__file__).resolve().is_relative_to(installed), key
sys.exit(code)
"""


def wheel(kit):
    for edition in ("standard", "google"):
        raw = _read(kit / f"Autograde-Portal-{edition}.zip", 34 << 20)
        _require(sha256(raw).hexdigest() == retry_release.INSTALLERS[edition, 2], "설치 ZIP 지문 오류")
        files = verified_server(BytesIO(raw), edition, retry_release.ARCHIVES[edition])
        payload = files["source/release/" + WHEEL]
        _require(sha256(payload).hexdigest() == PIN, "서버 패키지 지문 오류")
        with ZipFile(BytesIO(payload)) as zipped:
            for module in MODULES:
                path = "autograde/" + module + ".py"
                _require(files["source/src/" + path] == zipped.read(path) == _read(ROOT / "src" / path, 1 << 20),
                         "설치판·패키지·작업본이 일치하지 않습니다. " + module)
    return payload


def main():
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--kit", type=_cli_path, required=True)
    parser.add_argument("--output", type=_cli_path, required=True)
    parser.add_argument("--image", required=True)
    parser.add_argument("--browser", choices=("chrome", "chromium"), default="chrome")
    args = parser.parse_args()
    if not __debug__ or not os.getuid() or not re.fullmatch(r"[a-z0-9][a-z0-9./:_-]{1,439}@sha256:[a-f0-9]{64}", args.image):
        parser.error("일반 계정에서 검증을 켜고 로컬 채점 이미지의 지문을 지정하세요.")
    _require(not args.output.is_relative_to(args.kit.resolve(strict=True)), "설치본 바깥의 별도 위치를 지정하세요.")
    payload = wheel(args.kit)
    env = {k: v for k, v in os.environ.items() if not k.startswith(("PYTHON", "PYTEST_", "PIP_", "AUTOGRADE_"))}
    env.update(PYTEST_DISABLE_PLUGIN_AUTOLOAD="1", PIP_CONFIG_FILE=os.devnull)
    # Some uv-created test environments intentionally omit pip. Only the installer
    # uses the underlying interpreter in that case, always with an isolated target.
    installer = sys.executable if find_spec("pip") else sys._base_executable
    with exclusive_rehearsal(), qa_run.attempt(args.output, ROOT.parent / "output") as (stage, log):
        _write(stage / WHEEL, payload)
        site, xml = stage / "site", stage / "cases.xml"
        with (stage / "tests.log").open("xb") as journal:
            for interpreter, command in (
                (installer, ["-m", "pip", "install", "--disable-pip-version-check", "--no-cache-dir", "--no-index",
                 "--no-deps", "--no-compile", "--target", site, stage / WHEEL]),
                (sys.executable, ["-c", BOOT, site, "-p", "no:cacheprovider", "-o", "junit_family=xunit1",
                 "-q", "--tb=short", "-x",
                 "--basetemp", stage / "pytest", "--junitxml", xml, *CASES,
                 "--python-editor-browser", args.browser, "--isolated-grading-image", args.image]),
            ):
                subprocess.run([interpreter, "-IB", *command], cwd=ROOT, env=env, check=True,
                               stdin=subprocess.DEVNULL, stdout=journal, stderr=subprocess.STDOUT)
        passed = qa_run.verified_cases(xml, CASES)
        _require(payload == wheel(args.kit), "검사 중에 설치본이 바뀌었습니다.")
        log.update(passed=True, production_approved=False, synthetic=True, tests=passed, modules=CASES, image=args.image,
                   browser=args.browser, wheel_sha256=PIN, matched_modules=MODULES,
                   temporary_file_bytes=sum(p.lstat().st_size for p in stage.rglob("*")
                                            if not p.is_symlink() and p.is_file()))
    print(f"설치 패키지 검증 완료 · {passed}건")


if __name__ == "__main__":
    os.umask(0o077)
    main()
