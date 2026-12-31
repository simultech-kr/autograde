"""Run the offline wizard and three loopback HTTPS classes with preloaded Docker images."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
from xml.etree import ElementTree

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.maintenance import qa_run
from scripts.qa_files import _read


CHECKS = "tests/isolated/test_rubric_oci.py"
SETUP = "tests/isolated/test_rubric_setup.py"
RESTORE = "tests/isolated/test_rubric_restore.py"
KEEP = {"python": "partial.png", "c": "corrected.png", "cpp": "not-run.png"}


def inputs(with_restore=False):
    files = {"tests/isolated/" + name for name in (
        "classroom_https.py", "test_python_https_classroom.py", "conftest.py", "check_setup_page.py",
        "check_institution_rubrics.py")}
    files.update({CHECKS, SETUP, "scripts/maintenance/qa_run.py", "scripts/qa_files.py",
                  "scripts/demo_python_class.py", "scripts/portal_setup/page.py", "web/.next/BUILD_ID"})
    files.update("scripts/deploy/" + name + ".py" for name in (
        "deployment_config", "installation_profile", "deploy", "supervisor"))
    files.update("src/autograde/" + name + ".py" for name in (
        "pilot_config", "pilot_portal_cli", "assignment_admin", "assignment_admin_grader", "platform_state",
        "platform_bundle_worker", "published_grade", "rubric_assessment", "rubric_cases", "rubric_engine",
        "rubric_catalog", "rubric_authoring", "instructor_rubric", "instructor_rubric_assessment", "instructor_web"))
    files.update("src/autograde/workshops/python_bicycle/instructor/" + name for name in (
        "partial.py", "solution.py", "tests.json"))
    if with_restore:
        files.add(RESTORE)
        files.update("src/autograde/" + name + ".py" for name in (
            "restore_rubrics", "deployment_backup", "backup_integrity", "backup_rubric_health",
            "operations_cli", "recovery_report", "course_privacy_archive", "course_privacy_files",
            "course_deletion_runtime", "rubric_store", "course_admin", "course_deletion"))
    return {name: sha256(_read(ROOT / name, 4 << 20)).hexdigest() for name in sorted(files)}


def run(work, label, image=None):
    folder = work / label
    folder.mkdir(mode=0o700)
    xml = folder / "results.xml"
    env = {k: v for k, v in os.environ.items()
           if not k.startswith(("PYTHON", "PYTEST_", "AUTOGRADE_"))}
    env.update(PYTEST_DISABLE_PLUGIN_AUTOLOAD="1", PYTHONPATH=os.pathsep.join(map(str, (ROOT, ROOT / "src"))))
    module = RESTORE if label == "restore" else CHECKS if image else SETUP
    args = [sys.executable, "-B", "-m", "pytest", "-p", "no:cacheprovider", "-q", "--tb=short",
            "--basetemp", folder / "pytest", "--junitxml", xml, "--python-editor-browser", "chrome"]
    if image:
        if module == RESTORE:
            env["AUTOGRADE_RESTORE_PREVIEW"] = str(folder / "report.html")
            args.append(module)
        else:
            env["AUTOGRADE_RUBRIC_OCI_PREVIEW"] = str(work / "capture")
            args.append(f"{module}::test_private_rubric_oci[{label}]")
        args += ["--classroom-nginx", "native",
                 "--classroom-http-server", "uvicorn-asgi", "--classroom-workers", "2",
                 "--isolated-grading-image", image, "--isolated-grading-runtime", "docker"]
    else:
        args.append(module)
    log = folder / "pytest.log"
    with log.open("xb") as stream:
        result = subprocess.run(args, env=env, cwd=ROOT, stdout=stream, stderr=subprocess.STDOUT)
    if result.returncode:
        raise RuntimeError(f"{label} 시험 실패 · 진단 파일을 보존했습니다. {log}")
    if qa_run.verified_cases(xml, [module]) != 1:
        raise RuntimeError(f"{label} 시험 누락 · {log}")
    print(label, "통과", flush=True)


def check_evidence(work, output, language):
    folder = work / "capture" / language
    result = json.loads(_read(folder / "result.json", 4096))
    expected = [0, 60, 100] if language == "python" else [0, 5, 10]
    screenshots = result["screenshots"]
    assert result["language"] == language and result["submissions"] == 3
    assert result["production_approved"] is False and result["previous_best"] == expected[1]
    assert result["official_before_after"] == expected and result["private_totals"] == [None, 50, 100]
    assert result["cases"] == (5 if language == "python" else 3)
    assert set(screenshots) == {"partial.png", "corrected.png", "not-run.png"}
    for filename, digest in screenshots.items():
        data = _read(folder / filename, 2 << 20)
        assert data.startswith(b"\x89PNG\r\n\x1a\n") and sha256(data).hexdigest() == digest
        if filename == KEEP[language]:
            target = output / (language + "-" + filename)
            with target.open("xb") as picture:
                picture.write(data)
                picture.flush()
                os.fsync(picture.fileno())
            assert _read(target, len(data)) == data
            result["retained"] = target.name
    return result


def check_restore(folder, destination):
    """Match the validated CLI report to the passing test before retiring its scratch."""
    xml = ElementTree.fromstring(_read(folder / "results.xml", 1 << 20))
    fingerprints = [p.get("value") for p in xml.findall(".//testcase/properties/property")
                    if p.get("name") == "restore_sha256"]
    html = _read(folder / "report.html", 1 << 20)
    digest = sha256(html).hexdigest()
    if fingerprints != [digest] or "교수자 비공개 평가 3건" not in html.decode("utf-8"):
        raise ValueError("복원 시험과 보고서가 일치하지 않아 진단 자료를 보존합니다.")
    target = destination / "restore.html"
    with target.open("xb") as out:
        out.write(html)
        out.flush()
        os.fsync(out.fileno())
    if _read(target, len(html)) != html:
        raise ValueError("복원 보고서 저장을 확인할 수 없습니다.")
    return {"retained": target.name, "sha256": digest}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--python-image", required=True)
    parser.add_argument("--compiled-image", required=True, help="Linux runner with C17 and C++17")
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--with-restore", action="store_true", help="합성 Python 수업 중지·백업·복원·재제출·보관도 시험")
    args = parser.parse_args()
    destination = args.output.absolute()
    if (not __debug__ or os.getuid() == 0 or destination.parent.resolve() != destination.parent
            or not destination.is_relative_to(ROOT / "build") or os.path.lexists(destination)):
        parser.error("일반 사용자로 실행하고 build 아래에 아직 없는 검사 폴더를 지정하세요.")
    for image in {args.python_image, args.compiled_image}:
        if not re.fullmatch(r"[a-z0-9][a-z0-9./:_-]{1,439}@sha256:[0-9a-f]{64}", image):
            parser.error("로컬에 준비한 채점 이미지의 저장소 이름과 SHA-256을 지정하세요.")
        subprocess.run(["docker", "image", "inspect", image], check=True, stdout=subprocess.DEVNULL)
    (ROOT / "build").mkdir(mode=0o700, exist_ok=True)
    with qa_run.attempt(destination, ROOT.parent / "output") as (work, report):
        report["inputs_sha256"] = inputs(args.with_restore)
        report["images"] = dict(python=args.python_image, compiled=args.compiled_image)
        report["classes"] = {}
        run(work, "setup")
        for language in KEEP:
            run(work, language, args.python_image if language == "python" else args.compiled_image)
            report["classes"][language] = check_evidence(work, destination, language)
        if args.with_restore:
            run(work, "restore", args.python_image)
            report["restore"] = check_restore(work / "restore", destination)
        assert inputs(args.with_restore) == report["inputs_sha256"]
        for result in report["classes"].values():
            name = KEEP[result["language"]]
            assert sha256(_read(destination / result["retained"], 2 << 20)).hexdigest() == result["screenshots"][name]
        total = sum(info.st_size for path in work.rglob("*") if stat.S_ISREG((info := path.lstat()).st_mode))
        report.update(passed=True, synthetic=True, production_approved=False,
                      tests=4 + int(args.with_restore), temporary_file_bytes=total)
    print("검사 완료 · 전용 임시 파일 정리 확인", destination / "summary.json")


if __name__ == "__main__":
    main()
