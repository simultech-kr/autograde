#!/usr/bin/env python3
"""Test the unmodified backup and restore CLI from each trusted local release wheel.

.cache/asgi-acceptance/bin/python -IB tests/isolated/check_semester_default_restore.py \
  ../output/Autograde-Python-Institution-R10.49.38

Use a trusted internal build directory, never a third-party archive. Only fresh,
private temporary classrooms are created. No live installation path is accepted.
"""
from argparse import ArgumentParser
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import subprocess
import sys
import sysconfig
import tarfile
from tempfile import TemporaryDirectory
import venv
from zipfile import ZipFile


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def run_cli(*args, denied=False):
    result = subprocess.run([sys.executable, "-IB", "-m", "autograde.operations_cli", *args],
                            capture_output=True, text=True, timeout=60)
    assert not result.stderr and result.returncode == int(denied), (args[0], result.returncode)
    reply = json.loads(result.stdout)
    assert reply["ok"] is not denied
    if denied:
        assert reply["error"] == "student_publication_mismatch"
        assert not any(value in result.stdout for value in
                       ("0007", "0008", "come2201", "faculty-note", str(Path.cwd())))
        return reply["error"]
    return reply["result"]


def classroom():
    """Run in the private venv, with only the packaged application importable."""
    from openpyxl import Workbook
    from autograde import operations_cli, restore_students
    from autograde.course_admin import CourseAdminService, EnrollmentAdminService
    from autograde.course_gradebook import CourseGradebook
    from autograde.platform_auth import create_or_load_auth_secret
    from autograde.platform_state import PlatformStateStore
    from autograde.settings import AppPaths

    root = Path.cwd()
    assert Path(sys.prefix) == root / "venv"
    for module in (operations_cli, restore_students):
        assert Path(module.__file__).resolve().is_relative_to(Path(sys.prefix))
    paths = AppPaths(root / "data").ensure()
    course = "come2201"
    config = root / "pilot.csv"
    config.write_text(f"key,value\ncourse_key,{course}\ndata_root,data\nlisten,127.0.0.1\n"
                      "port,18080\npublic_base_url,http://127.0.0.1:18080\n", encoding="utf-8")
    state = PlatformStateStore(paths.database)
    CourseAdminService(state)
    students = EnrollmentAdminService(state, create_or_load_auth_secret(paths.platform_auth_secret))
    marks = {"0007": (87, None), "0008": (0, 9.5)}
    for key in marks:
        students.add_student(course, student_key=key, name="Synthetic " + key, password="63" + key)
    grades = CourseGradebook(state)
    book = Workbook()
    data = BytesIO()
    try:
        book.active.append(["학번", "중간고사", "출석", "교수자 메모"])
        for key, values in marks.items():
            book.active.append([key, *values, "faculty-note-" + key])
        book.save(data)
    finally:
        book.close()
    draft = grades.import_workbook(course, data.getvalue(), "synthetic.xlsx")
    dest = root / "backups"
    dest.mkdir(mode=0o700)

    def backup():
        info = run_cli("backup", "--config", config, "--destination", dest, "--release-id", "trial")
        archive = Path(info["archive"]).resolve(strict=True)
        assert archive.parent == dest and digest(archive) == info["sha256"]
        return info

    stale = backup()
    published = grades.publish(course, draft["draft_id"], draft["revision"],
                               selected_columns=["column_2", "column_3"])
    fresh = backup()
    assert stale["snapshot_id"] != fresh["snapshot_id"]
    reference = paths.root.rename(root / "preserved")

    def reference_bytes():
        return {p.relative_to(reference): digest(p) for p in reference.rglob("*") if p.is_file()}

    original = reference_bytes()
    rejected = {}
    for denied, snapshot in ((True, stale), (False, fresh)):
        for action in ("rehearse-restore", "restore"):
            activating = action == "restore"
            extra = ["--target", paths.root] if activating else []
            response = run_cli(action, snapshot["archive"], "--sha256", snapshot["sha256"],
                               "--compare-data-root", reference, *extra, denied=denied)
            assert reference_bytes() == original
            assert paths.root.exists() == (activating and not denied)
            if denied:
                assert not list(root.glob("data.restored-config-*"))
                rejected[action] = response
                continue
            assert response["snapshot_id"] == fresh["snapshot_id"]
            assert response["restored"] is activating and not response["access_review_required"]
            assert response["checks"]["identity_history_compared"]
            assert response["checks"]["submission_history_compared"]
            if not activating:
                assert response["offline_checks_passed"]

    current = PlatformStateStore(paths.database)
    restored = CourseGradebook(current)
    assert restored.current_for_instructor(course) == published
    for key, (exam, attendance) in marks.items():
        credential = current.get_student_password_credential(student_key=key, course_key=course)
        view = restored.student_view(course, credential)
        assert view["publication_id"] == published["draft_id"]
        assert view["items"] == [
            {"key": "column_2", "label": "중간고사", "value": exam},
            {"key": "column_3", "label": "출석", "value": attendance},
        ]
    return dict(stale=rejected, fresh_rehearsal=True, fresh_restore=True,
                private_notes_preserved=True, student_views_verified=len(marks),
                restored_exam_scores=[v[0] for v in marks.values()], zero_distinct_from_blank=True,
                preserved_copy_unchanged=True, guard_sha256=digest(Path(restore_students.__file__)))


def verify(archive, receipt):
    raw = archive.read_bytes()
    assert sha256(raw).hexdigest() == receipt["sha256"]
    with tarfile.open(fileobj=BytesIO(raw), mode="r:gz") as source:
        wheel, = [m for m in source if m.name.endswith(".whl")]
        assert wheel.isfile() and wheel.name.startswith("Autograde-Institution-Python/source/release/")
        binary = source.extractfile(wheel).read()
        assert sha256(binary).hexdigest() == receipt["wheel_sha256"]
    with TemporaryDirectory(prefix="semester-restore-") as tmp:
        home = Path(tmp).resolve()
        runtime = home / "venv"
        venv.EnvBuilder(symlinks=True, with_pip=False).create(runtime)
        packages = runtime / "lib/python3.12/site-packages"
        with ZipFile(BytesIO(binary)) as installed:
            for item in installed.infolist():
                if item.filename.startswith("autograde/"):
                    assert ".." not in item.filename.split("/") and "\\" not in item.filename
                    installed.extract(item, packages)
        # Add dependencies as a plain path. Reprocessing the original venv's
        # editable-install .pth would expose the developer checkout.
        (packages / "acceptance-deps.pth").write_text(sysconfig.get_path("purelib") + "\n")
        command = ("import runpy,sys,json; "
                   "print(json.dumps(runpy.run_path(sys.argv[1])['classroom']()))")
        result = subprocess.check_output([runtime / "bin/python", "-IB", "-c", command, Path(__file__).resolve()],
                                         env=dict(PATH=os.environ["PATH"], HOME=str(home), TMPDIR=str(home)),
                                         cwd=home, timeout=150)
        checked = json.loads(result)
        assert checked["guard_sha256"] == digest(packages / "autograde/restore_students.py")
    return dict(archive_sha256=receipt["sha256"], wheel_sha256=receipt["wheel_sha256"], **checked)


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("installation", type=Path)
    args = parser.parse_args()
    if not __debug__ or sys.version_info[:2] != (3, 12) or not sys.flags.isolated:
        parser.error("Use Python 3.12 -IB with assertions enabled")
    server = args.installation.resolve(strict=True)
    pins = {name: checksum for checksum, name in
            (line.split("  ", 1) for line in (server / "SHA256SUMS").read_text().splitlines())}
    assert pins["CHECK.json"] == digest(server / "CHECK.json")
    info = json.loads((server / "CHECK.json").read_bytes())
    assert set(info["editions"]) == {"standard", "google"}
    results = {}
    for edition, receipt in info["editions"].items():
        filename = f"server/{edition}.tar.gz"
        assert pins[filename] == receipt["sha256"]
        assert receipt.get("google_client_available", False) is (edition == "google")
        results[edition] = verify(server / filename, receipt)
    assert results["standard"]["wheel_sha256"] == results["google"]["wheel_sha256"]
    print(json.dumps(dict(candidate=info["candidate"], synthetic=True,
                          cli="autograde.operations_cli", editions=results), indent=2, sort_keys=True))


if __name__ == "__main__":
    os.umask(0o077)
    main()
