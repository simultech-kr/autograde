"""Build synthetic semester CSV/ZIP pairs with the actual SQLite and bundle services."""
from __future__ import annotations

import argparse
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter
from unittest.mock import patch
from zipfile import ZipFile

from autograde.instructor_submission_downloads import InstructorSubmissionDownloads
from autograde.platform_bundle import BundleStore
from autograde.platform_state import PlatformStateStore, utc_iso
from autograde.semester_results import semester_csv, semester_report


COURSE = "py101-2026-2-practice"
START = datetime(2026, 9, 2, 3, tzinfo=timezone.utc)


def _digest(text):
    return sha256(text.encode()).hexdigest()


def _enroll(state, key, name):
    student = state.upsert_local_student(student_key=key, auth_subject="demo:" + key, at=START)
    state.upsert_enrollment(student_id=student.id, course_key=COURSE, at=START)
    with state._write() as db:
        db.execute("INSERT INTO admin_student_profiles(student_id,name,updated_at) VALUES(?,?,?)",
                   (student.id, name, utc_iso(START)))
    device, user, token = (_digest(kind + key) for kind in ("device", "user", "token"))
    state.create_device_authorization(authorization_id="demo-dev-" + key, device_code_hash=device,
                                      user_code_hmac=user, course_key=COURSE, device_label="Demo",
                                      expires_at=START + timedelta(minutes=5), at=START)
    state.approve_device_authorization(user_code_hmac=user, auth_subject=student.auth_subject,
                                      course_key=COURSE, at=START)
    state.consume_device_authorization(
        device_code_hash=device, course_key=COURSE, session_id="session-" + key,
        token_family_id="family-" + key, access_token_hash=token,
        access_token_expires_at=START + timedelta(hours=2), refresh_token_hash=_digest("refresh" + key),
        refresh_token_expires_at=START + timedelta(days=1), at=START)
    return token


def _submit(service, work, token, key, lab, version, score):
    tag = f"{key}-{lab}-{version}"
    code = (f"# 모의 제출 {tag}\na, b = map(int, input().split())\n" +
            ("print(a + b)\n" if score == 100 else "print(abs(a) + abs(b))\n"))
    (work / "main.py").write_bytes(code.encode())
    bundle = service.store.create_from_directory(work, kind="submission")
    state = service.state
    at = START + timedelta(minutes=version, seconds=lab)
    state.create_accepted_bundle_submission(
        submission_id="bsub_" + tag, receipt_id="brcp_" + tag, access_token_hash=token, course_key=COURSE,
        assignment_id=f"assignment-{lab}", idempotency_key=tag, request_hash=_digest(tag),
        source_path=str(bundle.path), source_digest=bundle.digest, source_size_bytes=bundle.compressed_bytes, at=at)
    state.transition_bundle_submission("bsub_" + tag, "queued", at=at)
    state.transition_bundle_submission("bsub_" + tag, "running", at=at)
    state.record_bundle_graded_result("bsub_" + tag, result_id="grade-" + tag,
                                      score=score, max_score=100, at=at)
    state.publish_bundle_result("bsub_" + tag, at=at)
    return code.encode()


def _seed(service, work, count, labs, sample):
    state = service.state
    with state._write() as db:
        db.execute("""INSERT INTO admin_courses(course_key,code,status,created_at,updated_at)
                      VALUES(?,?,'active',?,?)""", (COURSE, "py101", utc_iso(START), utc_iso(START)))
    for lab in range(1, labs + 1):
        state.register_bundle_assignment_release(
            assignment_id=f"assignment-{lab}", assignment_key=f"lab{lab:02d}", release_id="release-1",
            title=f"실습 {lab:02d} · 부호가 있는 두 정수의 합", course_key=COURSE, starter_path="demo/starter",
            starter_digest="a"*64, starter_size_bytes=120, assessment_path="demo/assessment",
            assessment_digest="b"*64, runner_image="example.invalid/grader@sha256:" + "c"*64,
            rubric_version="v1", max_score=100, result_policy="immediate", ready=True, at=START)
    expected = {}
    for index in range(1, count + 1):
        key = str(990000 + index)
        token = _enroll(state, key, f"모의 학생 {index:02d}")
        for lab in range(1, labs + 1):
            scores = ((60, 100, 60), (100,), ())[index - 1] if sample else (100,)
            for version, score in enumerate(scores, 1):
                source = _submit(service, work, token, key, lab, version, score)
                expected[key, lab, version] = source
    return expected


def run(output, count, labs, sample=False):
    output.mkdir(mode=0o700, parents=True, exist_ok=False)
    timings = {}
    with TemporaryDirectory() as folder:
        root = Path(folder).resolve()
        work = root / "work"
        work.mkdir()
        state = PlatformStateStore(root / "state.sqlite3")
        service = InstructorSubmissionDownloads(state, BundleStore(root / "bundles"), root / "exports")
        with state.request_connections():
            expected = _seed(service, work, count, labs, sample)
        for policy in ("latest", "best"):
            start = perf_counter()
            # Keep the sample pair reproducible across machines and calendar dates.
            with patch("autograde.semester_results.utc_iso", return_value=utc_iso(START + timedelta(days=1))):
                report = semester_report(state, COURSE, policy=policy)
            csv = semester_csv(report)
            result = service.semester(COURSE, report)
            elapsed = perf_counter() - start
            with ZipFile(result["path"]) as archive:
                manifest = json.loads(archive.read("manifest.json"))
                assert archive.read("grades.csv") == csv and len(manifest["students"]) == count
                inventory = {}
                for student in manifest["students"]:
                    assert len(student["cells"]) == labs
                    for lab, cell in enumerate(student["cells"], 1):
                        key = student["student_key"]
                        if sample and key == "990003":
                            assert not cell["has_receipt"] and cell["score"] is None
                            continue
                        version = (3 if policy == "latest" else 2) if sample and key == "990001" else 1
                        assert cell["version"] == version and cell["score"] == (60 if version == 3 else 100)
                        path = cell["directory"] + "/main.py"
                        source = expected[key, lab, version]
                        assert archive.read(path) == source
                        inventory[path] = (len(source), "sha256:" + sha256(source).hexdigest())
                entries = manifest["file_inventory"]["files"]
                assert len(inventory) == len(entries) == (2 if sample else count * labs)
                assert inventory == {x["path"]: (x["size"], x["sha256"]) for x in entries}
            (output / (policy + ".csv")).write_bytes(csv)
            (output / (policy + ".zip")).write_bytes(result["path"].read_bytes())
            timings[policy] = dict(seconds=round(elapsed, 3), bytes=result["size_bytes"], files=len(entries))
    return dict(students=count, assignments=labs, exports=timings, synthetic=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="New folder for synthetic CSV/ZIP pairs")
    parser.add_argument("--size", choices=("sample", "60x12", "100x20"), default="60x12")
    args = parser.parse_args()
    sizes = {"sample": (3, 1), "60x12": (60, 12), "100x20": (100, 20)}
    print(json.dumps(run(args.output, *sizes[args.size], sample=args.size == "sample")))
