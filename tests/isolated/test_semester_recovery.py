"""Local acceptance of cross-installation evidence. No services, keys or student data."""
from hashlib import sha256
import io
import json
from types import SimpleNamespace
import zipfile

import pytest

from autograde.instructor_submission_downloads import InstructorSubmissionDownloads
from autograde.platform_bundle import BundleStore
from autograde.semester_results import _snapshot, semester_csv
import semester_recovery as recovery


@pytest.fixture()
def export(tmp_path):
    state = SimpleNamespace(course="test", assignment="a")
    bundle = BundleStore(tmp_path / "objects")
    download = InstructorSubmissionDownloads(None, bundle, tmp_path / "cache")
    folder = tmp_path / "source"
    folder.mkdir()
    source = b"print(5)\n"
    (folder / "main.py").write_bytes(source)
    artifact = bundle.create_from_directory(folder, kind="submission")
    download._semester_receipts = lambda *args: {"second": {"source_size_bytes": artifact.compressed_bytes}}

    def render(as_of="now", latest="third", received="original", expected=source, version=2):
        column = dict(assignment_id="a", assignment_key="sum", title="합", max_score=100, release_id="one")
        cell = dict(**column, status="결과 공개", state="published", has_receipt=True,
                    submission_id="second", receipt_id="receipt", version=version, score=100,
                    source_digest=artifact.digest, needs_review=False, received_at=received,
                    latest=dict(submission_id=latest, status="결과 공개"))
        student = dict(student_key="990001", student_id=1, name="", active=True, total=100, total_max=100,
                       review_count=0, cells=[cell])
        report = _snapshot(dict(course_key=state.course, course={}, policy="best", students=[student],
                                assignments=[column], as_of=as_of))
        data = download._semester_guarded(state.course, report)["path"].read_bytes()
        return recovery._report(semester_csv(report), data, state, "best",
                                ("second", 100, artifact.digest, 2, expected), "third")
    return render


def test_only_preview_time_can_change_during_recovery(export):
    baseline = export()
    assert export(as_of="after restore") == baseline
    assert export(received="changed") != baseline


@pytest.mark.parametrize("change", [{"expected": b"print('wrong')"}, {"latest": "second"}, {"version": 3}])
def test_swapped_code_or_stale_latest_is_rejected_even_with_the_same_grade(export, change):
    with pytest.raises(RuntimeError, match="Synthetic semester recovery") as exc:
        export(**change)
    assert not any(word in str(exc.value) for word in ("print(", "990001", "second"))


def test_handover_proof_is_private_and_single_use(tmp_path):
    path = tmp_path / "semester.json"
    baseline = {"draft": sha256(b"private").hexdigest()}
    path.write_text(json.dumps(baseline))
    path.chmod(0o644)
    with pytest.raises(RuntimeError):
        recovery._consume(path)
    path.chmod(0o600)
    assert recovery._consume(path) == baseline
    assert not path.exists()


def test_draft_check_reads_only_saved_preview_and_detects_hidden_data_or_changed_solution():
    base = "/courses/test/instructor"
    path = base + "/drafts/draft_1"
    pages = {
        path: (f'{recovery._TITLE} data-case-batch<a data-student-preview-link '
               f'href="{path}/student-preview?revision=4&amp;check=ok">미리보기</a>').encode(),
        path + "/student-preview?revision=4&check=ok": "기본 덧셈 60점 음수 결과를 그대로 출력하세요.".encode(),
    }

    def request(url):
        if url.startswith(base + "/assignments?"):
            return f'<a href="{path}?q=x">{recovery._TITLE}</a>'.encode()
        return pages[url]

    def check(solution):
        tests = [{"weight": 60, "public": True, "practice": True},
                 {"weight": 40, "public": False, "input": "-10 1", "output": "-9\n"}]
        stream = io.BytesIO()
        with zipfile.ZipFile(stream, "w") as files:
            files.writestr("tests.json", json.dumps(dict(tests=tests)))
            files.writestr("solution/main.py", solution)
            files.writestr("negative/main.py", b"pass")
        pages[path + "/downloads/grading.zip"] = stream.getvalue()
        return recovery._draft(SimpleNamespace(request=request), "test")

    assert check("print(1)") != check("print(2)")
    pages[path + "/student-preview?revision=4&check=ok"] += b" -10 1"
    with pytest.raises(RuntimeError, match="student preview"):
        check("print(1)")
