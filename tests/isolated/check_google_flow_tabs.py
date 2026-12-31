"""Exercise concurrent Google logins and editor renewal through local HTTPS."""
from argparse import ArgumentParser
from hashlib import sha256
import os
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory, gettempdir

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE), str(ROOT), str(ROOT / "src")]
import check_portal_layout as layout
from institution_guard import exclusive_rehearsal
from scripts import portal_source_bundle
from scripts.faculty_live import IMAGE
from scripts.maintenance import stable_run
from scripts.qa_files import _cli_path, _read, _require


def fingerprint():
    helpers = [Path(__file__), ROOT / "scripts/faculty_live.py", ROOT / "scripts/demo_python_class.py",
               ROOT / "scripts/maintenance/stable_run.py"]
    helpers.extend(HERE / path for path in (
        "conftest.py", "classroom_https.py", "check_portal_layout.py", "institution_guard.py",
        "test_google_flow_tabs.py", "test_python_https_classroom.py", "test_python_lesson_export.py",
        "test_python_practice_portal.py", "python_web_classroom.py"))
    return sha256(b"".join(sha256(_read(p, 2 << 20)).digest() for p in helpers)).hexdigest()


def run(options):
    from autograde.python_lab_browser import read_template, PACKAGE_SHA256
    template = read_template(options.lab, packaged=True)
    info, sources = portal_source_bundle.inspect(ROOT)
    tools = fingerprint()
    key = sha256(("local-google-browser-v1:" + PACKAGE_SHA256).encode()).hexdigest()
    with exclusive_rehearsal(), stable_run.attempt(options.output, ROOT / "web", retry_key=key) as (stage, proof):
        if stage is None:
            return
        layout.prepare(stage, sources, {})
        web = stage / "web"
        env = dict(layout.browser.environment(), NEXT_TELEMETRY_DISABLED="1", CI="1")
        for args in (["node_modules/typescript/bin/tsc", "--noEmit", "--incremental", "false"],
                     ["node_modules/next/dist/bin/next", "build", "--webpack"]):
            subprocess.run(["node", *args], cwd=web, env=env, check=True, timeout=420)
        # Don't retain a raw classroom, login headers, URLs or pytest logs on a failed run.
        with TemporaryDirectory(prefix="autograde-google-check-", dir=Path(gettempdir()).resolve()) as tmp:
            lab = Path(tmp) / "practice.html"
            lab.write_bytes(template)
            cmd = [sys.executable, "-B", "-m", "pytest", "-q", "--tb=short", "--disable-warnings",
                   "-p", "no:cacheprovider", "--basetemp", str(Path(tmp) / "pytest.noindex"),
                   "tests/isolated/test_google_flow_tabs.py",
                   "tests/isolated/test_python_practice_portal.py::test_python_editor_google_renewal",
                   "--classroom-nginx=native", "--classroom-http-server=uvicorn-asgi",
                   "--classroom-next=" + str(web), "--python-editor-browser=chrome",
                   "--isolated-grading-image=" + IMAGE]
            result = subprocess.run(cmd, cwd=ROOT, env=dict(os.environ, PYTEST_DISABLE_PLUGIN_AUTOLOAD="1",
                 PYTHONPATH=os.pathsep.join(map(str, (ROOT, stage / "src", HERE))),
                 AUTOGRADE_PYTHON_LAB_HTML=str(lab)), text=True, capture_output=True, timeout=660)
            if not result.returncode:
                files = list(Path(tmp).rglob("classroom-control.png"))
                _require(len(files) == 1, "교수자 화면 확인 필요")
                control = _read(files[0], 2 << 20)
        _require(not os.path.lexists(tmp), "임시 수업 확인 필요")
        if result.returncode or not re.search(r"^3 passed(?:, \d+ warnings?)? in ", result.stdout, re.M):
            for path, line, kind in re.findall(r"^(?:[\w./-]*/)?([\w.-]+\.py):(\d+): (\w+)",
                                               result.stdout, re.M):
                print("CHECK", path, line, kind)
            raise SystemExit("Google 탭·연장 시험에서 세 건 모두 통과하지 못했습니다.")
        assert tools == fingerprint() and info == portal_source_bundle.inspect(ROOT)[0]
        proof.update(synthetic=True, production_approved=False, passed=True, inputs_sha256=info["inputs_sha256"],
                     checks_sha256=tools, lab_sha256=PACKAGE_SHA256, grading_image=IMAGE,
                     provider="local", chrome=True, proxy="nginx-https", transport="uvicorn-asgi",
                     first_callbacks=["teacher", "student"], editor_renewal_grade=100,
                     preview_sha256=sha256(control).hexdigest(), widths=[320, 390, 1280],
                     disconnect=True, teacher_logout=True, student_remains_active=True,
                     scratch_bytes=sum(p.stat().st_size for p in stage.rglob("*")
                                       if not p.is_symlink() and p.is_file()))
    if options.preview:
        with options.preview.open("xb") as stream:
            stream.write(control)
    print("PASS · Classroom, student login and Python editor renewal")


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--output", required=True, type=_cli_path)
    parser.add_argument("--lab", required=True, type=_cli_path)
    parser.add_argument("--preview", type=_cli_path)
    if not sys.flags.isolated or not __debug__ or not sys.dont_write_bytecode or os.geteuid() == 0:
        parser.error("Python 3.12 -IB")
    os.umask(0o077)
    run(parser.parse_args())
