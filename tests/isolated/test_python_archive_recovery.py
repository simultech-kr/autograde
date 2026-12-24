"""Run two temporary Python classes, close one and restore the other offline."""
import base64
import http.client
from importlib.resources import files
import json
from pathlib import Path
import runpy
import secrets
import subprocess
import sys
import tarfile
from types import SimpleNamespace

import pytest

from autograde.course_admin import EnrollmentAdminService
from autograde.deployment_backup import create_snapshot
from autograde.platform_auth import create_or_load_auth_secret
from autograde.platform_state import PlatformNotFound
from autograde.settings import AppPaths


ROOT = Path(__file__).resolve().parents[2]


def _recover(command, snapshot, reference, target, *, stale):
    args = [sys.executable, "-m", "autograde.operations_cli", command, snapshot["archive"],
            "--sha256", snapshot["sha256"], "--compare-data-root", str(reference)]
    if command == "restore":
        args.extend(["--target", str(target)])
    completed = subprocess.run(args, capture_output=True, text=True, timeout=60)
    report = json.loads(completed.stdout)
    if stale:
        assert completed.returncode == 1 and report["ok"] is False
        assert report["error"] == "restore_would_revive_data"
        assert not target.exists()
        return
    assert completed.returncode == 0 and report["ok"], report.get("error")
    result = report["result"]
    assert result["restored"] is (command == "restore")
    assert target.exists() is result["restored"]
    checks = result["checks"]
    assert checks["closure_history_compared"] and checks["external_digest_checked"]
    assert checks["reference_closures"] == 1 and checks["submission_receipts"] == 1


def _check_archive(snapshot, *, identity, submission, raw_bundle, erased):
    # Compare the actual archive, including raw SQLite pages and cached copies.
    # First prove that each marker was detectable before closing the course.
    markers = [identity.encode(), submission.encode(), raw_bundle]
    found = set()
    with tarfile.open(snapshot["archive"], "r:gz") as archive:
        for entry in archive:
            if entry.isfile():
                data = archive.extractfile(entry).read()
                found.update(i for i, marker in enumerate(markers) if marker in data)
    assert found == (set() if erased else set(range(len(markers))))


def _drop_first_read(demo, monkeypatch, suffix, requests):
    """Discard one successful response without interrupting the real server."""
    dropped = False

    class LostFirstRead(http.client.HTTPConnection):
        def request(self, method, url, *args, **kwargs):
            requests.append((method, url))
            super().request(method, url, *args, **kwargs)

        def getresponse(self):
            nonlocal dropped
            response = super().getresponse()
            method, url = requests[-1]
            if not dropped and method == "GET" and url.endswith(suffix):
                assert response.status == 200
                response.read()
                dropped = True
                raise TimeoutError("simulated response loss")
            return response

    transport = SimpleNamespace(HTTPConnection=LostFirstRead, IncompleteRead=http.client.IncompleteRead)
    monkeypatch.setitem(demo.Browser.request.__globals__, "http", SimpleNamespace(client=transport))


def test_python_archive_cannot_restore_personal_data_but_other_course_can_resume(
        tmp_path, isolated_image, isolated_runtime, monkeypatch):
    demo = SimpleNamespace(**runpy.run_path(str(ROOT / "scripts/demo_python_class.py")))
    paths = AppPaths(tmp_path.resolve() / "data").ensure()
    backups = tmp_path / "backups"
    backups.mkdir(mode=0o700)
    sample = files("autograde").joinpath("workshops/python_bicycle/instructor")
    partial = sample.joinpath("partial.py").read_bytes()
    correct = sample.joinpath("solution.py").read_bytes()
    closed_student, continuing_student = "991999", "990002"
    identity = "Synthetic archival identity"
    with demo._serve_demo(paths, isolated_image, isolated_runtime) as fresh:
        web, api, active, teacher, pins, admin, bundles = fresh
        courses = api.facade.courses
        closed = courses.create_course(code="py102", name="Synthetic archive", year=2026,
                                       semester="2")["course_key"]
        courses.set_status(closed, "active")
        students = EnrollmentAdminService(admin.state, create_or_load_auth_secret(paths.platform_auth_secret))
        pin = secrets.token_hex(12)
        demo.seed_members(admin.state, closed, {closed_student: pin})
        students.update_name(closed, closed_student, name=identity, expected_name="", reason="Synthetic archive")
        authorization = "Basic " + base64.b64encode(("instructor:" + teacher).encode()).decode()

        def publish(key):
            return demo.publish(demo.Browser(web, authorization), f"/courses/{key}/instructor", key, admin)

        closed_assignment, active_assignment = publish(closed), publish(active)
        old = demo.connect(web, api, closed, closed_student, pin, closed_assignment)
        old_id, old_score = demo.submit(old, closed_assignment, bundles, correct + b"\n# private answer\n")
        assert old_score["score"] == 100
        private_file = Path(admin.state.get_bundle_receipt(old_id).source_path)
        private_source = private_file.read_bytes()
        seat = demo.connect(web, api, active, continuing_student, pins[continuing_student], active_assignment)
        saved_id, saved_score = demo.submit(seat, active_assignment, bundles, partial)
        assert saved_score["score"] == 60
        saved_receipt = admin.state.get_bundle_receipt(saved_id)
        saved_source = Path(saved_receipt.source_path).read_bytes()

    before = create_snapshot(paths, backups, release_id="synthetic-python")
    _check_archive(before, identity=identity, submission=old_id, raw_bundle=private_source, erased=False)
    review = courses.privacy_archive_preview(closed)
    courses.set_status(closed, "archived", expected_state=review["expected_state"])
    archived = courses.archive_status(closed)
    assert archived["cleanup_status"] == "complete" and archived["aggregate"]["assignments"] == []
    assert not private_file.exists()
    after = create_snapshot(paths, backups, release_id="synthetic-python")
    _check_archive(after, identity=identity, submission=old_id, raw_bundle=private_source, erased=True)
    reference = tmp_path / "preserved"
    paths.root.rename(reference)
    for snapshot, stale in ((before, True), (after, False)):
        for command in ("rehearse-restore", "restore"):
            _recover(command, snapshot, reference, paths.root, stale=stale)

    with demo._serve_demo(paths, isolated_image, isolated_runtime, restored=(active, pins)) as resumed:
        web, api, _, _, _, admin, bundles = resumed
        assert api.facade.courses.archive_status(closed) == archived
        assert not private_file.exists()
        with pytest.raises(PlatformNotFound):
            admin.state.get_student_by_key(closed_student)
        with pytest.raises(PlatformNotFound):
            admin.state.get_bundle_receipt(old_id)
        demo.Browser(web).request("/courses/" + closed, expected=(403,))
        for client in (old, seat):
            demo.Browser(api, client.authorization).request("/v1/accepted-assignments", expected=(401,))
        assert admin.state.get_bundle_receipt(saved_id) == saved_receipt
        assert Path(saved_receipt.source_path).read_bytes() == saved_source
        requests = []
        with monkeypatch.context() as local:
            _drop_first_read(demo, local, "/v1/accepted-assignments", requests)
            client = demo.connect(web, api, active, continuing_student, pins[continuing_student], active_assignment)
        assert client.catalog_retries == 1
        assert [pair for pair in requests if pair[1].startswith("/v1/")] == [
            ("POST", "/v1/device-authorizations"), ("POST", "/v1/assignment-claims/redeem"),
            ("POST", "/v1/device-authorizations/token"), ("GET", "/v1/accepted-assignments"),
            ("GET", "/v1/accepted-assignments"), ("GET", f"/v1/assignments/{active_assignment}/starter")]
        assert client.request(f"/v1/submissions/{saved_id}/result")["result"] == saved_score
        # Lose a real HTTP response after the server has published the result.
        # A successful recovery must not send a third answer to the grader.
        requests.clear()
        with monkeypatch.context() as local:
            _drop_first_read(demo, local, "/result", requests)
            new_id, improved = demo.submit(client, active_assignment, bundles, correct)
        assert client.result_retries == 1
        assert sum(method == "POST" for method, _ in requests) == 1
        assert requests[-2:] == [("GET", f"/v1/submissions/{new_id}/result")] * 2
        assert new_id != saved_id and improved["score"] == 100
        assert improved["previous_best"]["score"] == 60
        assert improved["previous_best"]["submission_id"] == saved_id
