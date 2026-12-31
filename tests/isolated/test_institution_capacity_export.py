"""No network or grader. Exercise the production CSV and ZIP serializers."""
import io
import json
import stat
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit
import zipfile

import pytest

from autograde.instructor_semester_web import _actions
from autograde.instructor_submission_downloads import InstructorSubmissionDownloads
from autograde.platform_bundle import BundleStore
from autograde.semester_results import _snapshot, semester_csv
from institution_capacity_export import verify_exports


@pytest.fixture(scope="module")
def exports(tmp_path_factory):
    root = tmp_path_factory.mktemp("synthetic")
    bundles = BundleStore(root / "objects")
    downloads = InstructorSubmissionDownloads(None, bundles, root / "cache")
    sizes, students, outputs = {}, {}, {}
    downloads._semester_receipts = lambda *args: sizes
    folder = root / "source"
    folder.mkdir()
    for n in range(41):
        key = str(990001 + n)
        students[key] = []
        for score in ((100, 60) if n % 2 else (60, 100)):
            source = f"print({n}, {score})\n".encode()
            (folder / "main.py").write_bytes(source)
            artifact = bundles.create_from_directory(folder, kind="submission")
            sid = f"sub_{n}_{score}"
            sizes[sid] = {"source_size_bytes": artifact.compressed_bytes}
            students[key].append((sid, score, artifact.digest, source))

    column = dict(assignment_id="task", assignment_key="bicycle", title="대여료", max_score=100, release_id="one")
    for policy in ("latest", "best"):
        rows = []
        for key, attempts in students.items():
            chosen = attempts[-1] if policy == "latest" else max(attempts, key=lambda item: item[1])
            sid, score, digest, _ = chosen
            published = dict(status="결과 공개", state="published", has_receipt=True)
            cell = dict(**column, **published, submission_id=sid, score=score, source_digest=digest,
                        latest=dict(**published, submission_id=attempts[-1][0]), receipt_id=sid + "_receipt",
                        version=attempts.index(chosen) + 1, needs_review=False,
                        prior_pending_count=0, prior_pending=None)
            rows.append(dict(student_key=key, student_id=int(key), active=True, total=score, total_max=100, name="", cells=[cell],
                             review_count=0, prior_pending_count=0))
        report = _snapshot(dict(course_key="test", course={}, policy=policy, students=rows, assignments=[column],
                                as_of="2026-10-10T00:00:00Z"))
        assert report["prior_pending_count"] == report["prior_pending_students"] == 0
        outputs[policy] = (semester_csv(report), downloads._semester_guarded("test", report)["path"].read_bytes())
    return students, outputs


def _verify(students, outputs, duplicate_link=False):
    base = "/courses/test/instructor/semester-results"

    def request(url):
        parsed = urlsplit(url)
        policy = parse_qs(parsed.query)["policy"][0]
        if parsed.path == base:
            common = {"policy": policy, "snapshot": "signed-" + policy}
            page = _actions(base, common, "page", "page") + _actions(base, common, "all", "all")
            return (page * (2 if duplicate_link else 1)).encode()
        assert parse_qs(parsed.query)["scope"] == ["all"]
        return outputs[policy][int(parsed.path.endswith(".zip"))]

    teacher = SimpleNamespace(server=SimpleNamespace(public_base_url="https://127.0.0.1:20010"), request=request)
    verify_exports(teacher, "test", "task", students)


def test_latest_and_best_across_all_three_pages(exports):
    _verify(*exports)


def test_ambiguous_download_link(exports):
    with pytest.raises(RuntimeError, match="ambiguous download link"):
        _verify(*exports, duplicate_link=True)


@pytest.mark.parametrize("mutation", [
    "grade", "receipt", "latest", "duplicate-student", "swapped-source", "wrong-folder",
    "traversal", "symlink", "duplicate-csv", "duplicate-key", "extra-file", "duplicate-member",
    "wrong-digest", "wrong-assignment",
])
def test_inconsistent_export_is_rejected_without_leaking_data(exports, mutation):
    students, outputs = exports
    grades, data = outputs["best"]
    rewritten = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(data)) as src, zipfile.ZipFile(rewritten, "w") as dst:
        report = json.loads(src.read("manifest.json"))
        student, other = report["students"][1:3]
        cell = student["cells"][0]
        target = cell["directory"] + "/main.py"
        if mutation == "grade":
            grades = grades.replace(b",100,100\r\n", b",60,100\r\n", 1)
            assert grades != outputs["best"][0]
        elif mutation == "receipt":
            cell["submission_id"] = other["cells"][0]["submission_id"]
        elif mutation == "wrong-digest":
            cell["source_digest"] = other["cells"][0]["source_digest"]
        elif mutation == "wrong-assignment":
            report["assignments"][0]["assignment_id"] = "other"
        elif mutation == "latest":
            cell["latest"]["submission_id"] = cell["submission_id"]
        elif mutation == "duplicate-student":
            report["students"][1] = other
        elif mutation == "wrong-folder":
            cell["directory"] = other["cells"][0]["directory"]
        elif mutation == "duplicate-csv":
            grades += grades.splitlines(keepends=True)[1]
        elif mutation == "extra-file":
            dst.writestr(InstructorSubmissionDownloads._zip_info("wrong.py"), b"unexpected")
        manifest = json.dumps(report).encode()
        if mutation == "duplicate-key":
            manifest = b'{"policy":"latest",' + manifest[1:]
        for item in src.infolist():
            body = src.read(item)
            if item.filename == "manifest.json":
                body = manifest
            elif item.filename == "grades.csv":
                body = grades
            elif item.filename == target:
                if mutation == "swapped-source":
                    body = src.read(other["cells"][0]["directory"] + "/main.py")
                elif mutation == "traversal":
                    item.filename = "../other.py"
                elif mutation == "symlink":
                    item.external_attr = (stat.S_IFLNK | 0o777) << 16
            dst.writestr(item, body)
        if mutation == "duplicate-member":
            with pytest.warns(UserWarning, match="Duplicate name"):
                dst.writestr(InstructorSubmissionDownloads._zip_info(target), b"duplicate")
    with pytest.raises(RuntimeError) as caught:
        _verify(students, outputs | {"best": (grades, rewritten.getvalue())})
    assert not any(value in str(caught.value) for value in ("990002", "sub_", "signed-", "print("))
