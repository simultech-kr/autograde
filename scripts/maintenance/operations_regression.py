"""Check one support workflow at a time and discard only its verified temporary copies."""
from argparse import ArgumentParser
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import subprocess
import sys
from tarfile import open as open_tar
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[2]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts.maintenance import qa_run, stable_run
from scripts.qa_files import _cli_path, _read, _require

TOOL = "Autograde-Installation-Info.py"
SOURCE = ROOT / "src/autograde/operations_identity.py"


def tests(work, media, *, packaging=False):
    if packaging:
        # Hundreds of temporary Git checkouts can keep Spotlight busy after
        # the last test exits. Use the shared, guarded pytest.noindex root.
        name = "python_institution_kit"
        count = qa_run.run_tests(ROOT, media, work, [name])
        return dict(tests=count, modules=["tests/unit/test_" + name + ".py"], failures=0, errors=0, skipped=0)
    files = [path.relative_to(ROOT).as_posix() for suite in ("unit", "integration")
             for path in sorted((ROOT / "tests" / suite).glob("test_operations*.py"))]
    files.extend("tests/unit/test_" + name + ".py" for name in
                 ("python_demo_guidance", "stable_run", "qa_run", "publication_regression"))
    files.extend(["tests/unit/test_platform_events.py", "tests/integration/test_instructor_stable_menu.py"])
    _require({"tests/unit/test_operations_identity.py", "tests/unit/test_operations_support.py",
              "tests/unit/test_operations_history.py", "tests/integration/test_operations_history_http.py",
              "tests/unit/test_operations_reasons.py", "tests/integration/test_operations_support_reasons_http.py",
              "tests/integration/test_operations_support_http.py"} <= set(files), "필수 운영 시험 누락")
    env = {k: v for k, v in os.environ.items() if not k.startswith(("PYTEST_", "PYTHON"))}
    env.update(PYTEST_DISABLE_PLUGIN_AUTOLOAD="1", PYTHONDONTWRITEBYTECODE="1", AUTOGRADE_SOURCE_TEST_KITS=str(media),
               PYTHONPATH=os.pathsep.join(map(str, (ROOT, ROOT / "src", ROOT / "tests/integration"))))
    xml = work / "results.xml"
    with (work / "tests.log").open("xb") as log:
        subprocess.run([sys.executable, "-B", "-m", "pytest", "-p", "no:cacheprovider", "--tb=short", "-q",
                        "--basetemp", work / "pytest", "--junitxml", xml, *files], cwd=ROOT, env=env,
                       stdout=log, stderr=subprocess.STDOUT, check=True)
    count = qa_run.verified_cases(xml, files)
    return dict(tests=count, modules=files, failures=0, errors=0, skipped=0)


def inventory(work, media):
    from scripts import build_publication_operations as kits

    body = _read(SOURCE, 65536)
    _require(_read(media / TOOL, 65536) == body, "도구 원본과 전달 파일이 다릅니다.")
    # Run the local reviewed copy only. Never execute code from supplied archives.
    script = work / TOOL
    script.write_bytes(body)
    entries = []
    for release, profile in kits.PROFILES.items():
        for edition, raw in kits.reviewed(media, release=release).items():
            source = kits.verified_server(BytesIO(raw), edition, profile.servers[edition])
            folder = work / (release + "-" + edition)
            (folder / "source").mkdir(parents=True)
            (folder / "data").mkdir()
            key = "source/.autograde-source-manifest.json"
            (folder / key).write_bytes(source[key])
            code = profile.manifests[edition][:16]
            metadata = dict(source_manifest=json.loads(source[key]), status="installed", release_id="fixture-" + code)
            (folder / "installation.json").write_text(json.dumps(metadata))
            result = subprocess.run([sys.executable, "-ISB", script, "--directory", folder, "--json"],
                                    stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True)
            expected = dict(state="matched", edition=edition, fingerprint=code, release=release)
            _require(json.loads(result.stdout) == expected and not result.stderr, "설치 기록 대조 실패")
            entries.append(expected)
    _require(bool(entries), "설치 원본이 없습니다.")
    return dict(tool_sha256=sha256(body).hexdigest(), synthetic=True, verified=entries)


def package(work, edition, lab):
    from scripts import build_python_institution as kit

    archive = work / (edition + ".tar.gz")
    with (work / "build.log").open("xb") as log:
        command = [sys.executable, "-ISB", ROOT / "scripts/build_python_institution.py", "--trial", "--output", archive]
        if lab:
            command.extend(["--python-lab", lab])
        if edition == "google":
            command.append("--with-google")
        subprocess.run(command, cwd=ROOT, stdout=log, stderr=subprocess.STDOUT, check=True)
    with open_tar(archive, "r:gz") as bundle:
        meta = json.load(bundle.extractfile(kit.NAME + "/RELEASE.json"))
        _require(meta["trial"] is True and meta["production_approved"] is False
                 and meta.get("google_client_available", False) is (edition == "google"), "시험판 종류 확인 실패")
        wheel_name, = [p for p in bundle.getnames() if p.endswith(".whl")]
        wheel = work / Path(wheel_name).name
        wheel.write_bytes(bundle.extractfile(wheel_name).read())
        _require(kit.sha(wheel) == meta["wheel_sha256"], "서버 패키지 확인 실패")
        guide = bundle.extractfile(kit.NAME + "/source/docs/operations/institution-operations.md").read()
        _require("설치판 확인과 지원 요청".encode() in guide, "설치판 설명 누락")
    modules = kit.check_wheel_imports(wheel)
    with ZipFile(wheel) as files:
        for key in ("operations", "operations_identity", "operations_support", "operations_web",
                    "operations_live_view", "operations_live_browser", "operations_readiness", "operations_reasons",
                    "operations_history", "operations_portal", "platform_events",
                    "instructor_course_board", "instructor_course_board_browser"):
            name = "autograde/" + key + ".py"
            _require(files.read(name) == (ROOT / "src" / name).read_bytes(), "서버 모듈 누락 또는 변경")
    # Mirror the installed layout. The grader reads its adjacent source files.
    installed = work / "installed"
    subprocess.run(["uv", "pip", "install", "--offline", "--no-cache", "--no-config", "--no-python-downloads",
                    "--no-deps", "--no-index", "--python", sys.executable, "--target", installed, wheel],
                   env=kit.build_environment(work), cwd=work, check=True)
    code = """
import sys
sys.path.insert(0, sys.argv[1])
from autograde import operations_web, operations, operations_identity
sys.path.insert(0, sys.argv[2])
import check_operations_support as smoke
assert all(m.__file__.startswith(sys.argv[1] + '/') for m in (operations_web, operations, operations_identity))
document, text, packet = smoke.fixture()
assert text in document and packet['overview']['support_text'].startswith(text)
assert "[validation.image_only]" in text and "data-support-jump" in document
from autograde import operations_history as history
assert history.PATH in document and "저장된 점검 이력이 없습니다" in history.render((), False)
# The UI fixture imports development helpers. Verify the actual installed
# modules and exercise completion independently of a browser or polling.
import time
from types import SimpleNamespace
from pathlib import Path
from autograde import operations_readiness, operations_portal, platform_events
from autograde.settings import AppPaths
from autograde.platform_state import PlatformStateStore
assert all(m.__file__.startswith(sys.argv[1] + '/') for m in
           (history, operations_readiness, operations_portal, platform_events))
base = AppPaths(Path.cwd() / 'demo').ensure()
PlatformStateStore(base.database)
check = operations_readiness.ClassroomReadiness(
    public_web_url='https://web.invalid', public_api_url='https://api.invalid',
    probe=lambda *a, **kw: dict(state='ok', code='ok', http_status=200),
    portal_probe=lambda *_: dict(dict.fromkeys(operations_portal.CHECKS, 'ok'), javascript='timeout'))
service = operations.OperationsService(base, readiness=check, workers=(SimpleNamespace(healthy=True),))
assert service.check_readiness()
deadline = time.monotonic() + 5
while check.recent_checks()[1] and time.monotonic() < deadline:
    time.sleep(.01)
rows, pending = check.recent_checks()
assert not pending and len(rows) == 1
assert '[portal.javascript.timeout]' in history.render(rows, pending)
assert '[portal.javascript.timeout]' in history.text(rows) and '.invalid' not in history.text(rows)
"""
    run = subprocess.run([sys.executable, "-IB", "-c", code, installed, ROOT / "tests/isolated"], cwd=work,
                         stderr=subprocess.PIPE, check=True)
    events = [json.loads(line) for line in run.stderr.splitlines() if b'readiness_completed' in line]
    _require(len(events) == 1 and events[0]['checks']['portal'] == dict(state='error', reasons=['javascript.timeout']),
             "설치한 서버의 점검 이력과 로그를 대조할 수 없습니다.")
    return dict(history_verified=True, wheel_sha256=meta["wheel_sha256"], server_modules=modules, render_verified=True,
                archive_sha256=kit.sha(archive), archive_bytes=archive.stat().st_size, trial=True)


def main():
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--check", choices=("tests", "packaging", "standard", "google", "inventory"), required=True)
    parser.add_argument("--media", required=True, type=_cli_path)
    parser.add_argument("--output", required=True, type=_cli_path)
    parser.add_argument("--python-lab", type=_cli_path)
    args = parser.parse_args()
    if not __debug__ or not args.media.is_dir() or args.media.resolve() != args.media:
        parser.error("원본 경로와 Python 실행 옵션을 확인하세요.")
    os.umask(0o077)
    with stable_run.attempt(args.output, args.media) as (work, record):
        if args.check in ("tests", "packaging"):
            details = tests(work, args.media, packaging=args.check == "packaging")
        elif args.check == "inventory":
            details = inventory(work, args.media)
        else:
            details = package(work, args.check, args.python_lab)
        record.update(check=args.check, passed=True, production_approved=False, **details)
    if not json.loads(_read(args.output / "summary.json", 128 << 10))["scratch_removed"]:
        parser.exit(2, "점유 중인 시험 자료를 보존했습니다. summary.json을 확인하세요.\n")
    print(args.check, "passed, scratch removed")


if __name__ == "__main__":
    main()
