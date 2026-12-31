"""Browser rehearsal adapter, with real bundle bytes and a synthetic student API."""
from __future__ import annotations

import importlib.util
import io
import json
from pathlib import Path
import tarfile
from types import SimpleNamespace

import pytest

from autograde import assignment_documents
from autograde.platform_bundle import BUNDLE_MANIFEST_NAME, BundleStore


SPEC = importlib.util.spec_from_file_location(
    "demo_python_class", Path(__file__).resolve().parents[2] / "scripts/demo_python_class.py"
)
demo = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(demo)
ASSIGNMENT = "basn_example"
COURSE = "py101-2026-2-test"
PREFIX = f"/v1/assignments/{ASSIGNMENT}"
SOURCE = "# 두 수의 합\na, b = map(int, input().split())\n"
README = "두 정수의 합을 출력하세요.\n"


@pytest.fixture
def lesson(tmp_path, monkeypatch):
    root = tmp_path / "autograde-python-demo-test" / "data"
    bundles = BundleStore(root / "bundles")
    starter = tmp_path / "starter"
    starter.mkdir()
    (starter / "README.md").write_bytes(README.encode())
    (starter / "main.py").write_bytes(SOURCE.encode())
    (starter / "notes.txt").write_bytes(b"unrelated attachment")
    release = SimpleNamespace(course_key=COURSE, release_id="revision-1", active=True, ready=True,
                              runner_image="sandbox@sha256:" + "a" * 64,
                              environment_package="python-3.12", rubric_version="fixed-stdio-oci-v1")
    accepted = dict(assignment_id=ASSIGNMENT, course_key=COURSE, release_id=release.release_id,
                    delivery_mode="bundle", environment_package="python-3.12", remote_practice_enabled=False)
    admin = SimpleNamespace(python_enabled=True, paths=SimpleNamespace(root=root), runner_image=release.runner_image,
                            state=SimpleNamespace(get_bundle_assignment=lambda key: release))
    web, api = [SimpleNamespace(public_base_url=f"http://127.0.0.1:{port}", server_address=("127.0.0.1", port))
                for port in (31234, 31235)]
    pins = {"990001": "1", "990002": "2", "990003": "3"}
    args = web, api, COURSE, "teacher", pins, admin, bundles
    state = SimpleNamespace(starter=starter, admin=admin, release=release, accepted=accepted, calls=[],
                            uploads={}, drop=False, result={}, open=lambda: demo.StudentWork(args, ASSIGNMENT))
    state.document = dict(assignment_id=ASSIGNMENT, content="수정된 안내", revision=2,
                          sha256=assignment_documents.digest("수정된 안내"), history=[dict(change_note="이전 수정 사유")])

    def pack(kind="starter"):
        bundle = bundles.create_from_directory(starter, kind=kind)
        state.archive = bundle.path.read_bytes()
        release.starter_size_bytes = bundle.compressed_bytes
        release.starter_digest = bundle.digest
        accepted["starter"] = dict(sha256=bundle.digest, size_bytes=bundle.compressed_bytes)

    state.pack = pack
    pack()

    def claim(*params):
        assert params == (web, COURSE, "990003", pins["990003"], ASSIGNMENT)
        state.calls.append("claim")
        return "student-claim"

    class Connection:
        def __init__(self, host, port, timeout):
            assert (host, port) == api.server_address

        def request(self, method, path, data, headers):
            state.calls.append(path)
            self.status = 200
            if path == "/v1/device-authorizations":
                assert json.loads(data)["claim_code"] == "student-claim"
                self.status, self.body = 201, {"device_code": "device"}
            elif path == "/v1/assignment-claims/redeem":
                self.body = {}
            elif path == "/v1/device-authorizations/token":
                self.body = {"access_token": "test-access"}
            else:
                assert headers["Authorization"] == "Bearer test-access"
                if path == "/v1/accepted-assignments":
                    self.body = {"assignments": [accepted]}
                elif path == PREFIX + "/starter":
                    self.body = state.archive
                elif path == PREFIX + "/document":
                    self.body = {"document": state.document}
                elif path == PREFIX + "/submissions":
                    assert method == "POST" and headers["Content-Type"] == "application/gzip"
                    key = headers["Idempotency-Key"]
                    submission = bundles.ingest(io.BytesIO(data), expected_kind="submission")
                    receipt = dict(submission_id=f"bsub_{len(state.uploads)+1}", assignment_id=ASSIGNMENT,
                                   source_sha256=submission.digest, state="received")
                    original, state.receipt = state.uploads.setdefault(key, (data, receipt))
                    self.status = 202 if original == data else 409
                    self.body = {"submission": state.receipt}
                    if state.drop:
                        state.drop = False
                        raise TimeoutError
                elif path == "/v1/sessions/current":
                    assert method == "DELETE"
                    self.status, self.body = 204, b""
                elif path.endswith("/result"):
                    self.body = {"result": state.result}
                else:
                    assert path.startswith("/v1/submissions/")
                    self.body = {"submission": state.receipt}

        def getresponse(self):
            return SimpleNamespace(status=self.status, getheaders=lambda: [],
                                   getheader=lambda *_: "" if isinstance(self.body, bytes) else "application/json",
                                   read=lambda: self.body if isinstance(self.body, bytes) else json.dumps(self.body).encode())

        def close(self):
            pass

    monkeypatch.setattr(demo, "claim", claim)
    monkeypatch.setattr(demo.http.client, "HTTPConnection", Connection)
    return state


def test_student_only_download_and_release_revision(lesson):
    work = lesson.open()
    assert work.starter == {"source": SOURCE, "readme": README}
    assert lesson.calls.count(PREFIX + "/starter") == 1
    work.close()
    work.close()
    assert lesson.calls.count("/v1/sessions/current") == 1
    with pytest.raises(RuntimeError, match="세션"):
        work.submit(b"pass", "a" * 48)
    lesson.accepted["document"] = {"revision": 2}
    work = lesson.open()
    assert work.starter == {"source": SOURCE, "readme": "수정된 안내"}
    work.close()


@pytest.mark.parametrize("first_open", [True, False])
def test_correction_keeps_only_the_accepted_immutable_practice_appendix(lesson, first_open):
    examples = [dict(title="합 <script>", input=" 1 2\n", output="3"),
                dict(title="여백", input="", output="\n\n")]
    original = assignment_documents.student_readme("이전 안내", examples)
    (lesson.starter / "README.md").write_text(original, encoding="utf-8")
    lesson.pack()
    lesson.accepted.update(document={"revision": 1 if first_open else 0}, practice_examples=examples,
                           private_tests=[dict(output="hidden-answer")])
    work = lesson.open()
    if not first_open:
        assert work.starter["readme"] == original and work.revision == 0
        work.refresh_instructions(1)
    assert work.revision == 2
    assert work.starter == {"readme": original.replace("이전 안내", "수정된 안내"), "source": SOURCE}
    work.refresh_instructions(2)
    assert lesson.calls.count("claim") == lesson.calls.count(PREFIX + "/starter") == 1
    assert lesson.calls.count(PREFIX + "/document") == 1
    work.close()


@pytest.mark.parametrize("invalid", [
    dict(assignment_id="basn_other"), dict(revision=1), dict(revision=True),
    dict(sha256="wrong"), dict(content="unverified"), dict(content=None),
])
def test_failed_correction_cannot_replace_instructions(lesson, invalid):
    work = lesson.open()
    lesson.document.update(invalid)
    with pytest.raises(ValueError):
        work.refresh_instructions(2)
    assert work.revision == 0 and work.starter == {"source": SOURCE, "readme": README}
    work.close()


def test_practice_examples_must_be_in_immutable_student_file(lesson):
    lesson.accepted.update(practice_examples=[dict(title="new", input="1", output="answer")])
    with pytest.raises(ValueError, match="연습 예제"):
        lesson.open()
    assert lesson.calls[-1] == "/v1/sessions/current"


@pytest.mark.parametrize("issue", ["pilot", "foreign", "hidden", "wrong-language", "custom-runner"])
def test_unsupported_release_never_consumes_claim(lesson, issue):
    if issue == "pilot":
        lesson.admin.python_enabled = False
    else:
        attr, value = {"foreign": ("course_key", "other"), "hidden": ("active", False),
                       "wrong-language": ("environment_package", None),
                       "custom-runner": ("rubric_version", "custom")}[issue]
        setattr(lesson.release, attr, value)
    with pytest.raises(ValueError):
        lesson.open()
    assert not lesson.calls


@pytest.mark.parametrize("issue", ["digest", "private", "extra-code", "missing", "oversize", "nul", "encoding"])
def test_invalid_starter_revokes_session_without_exposing_files(lesson, issue):
    if issue == "digest":
        lesson.archive = b"x" + lesson.archive[1:]
    elif issue == "private":
        lesson.pack(kind="assessment")
    else:
        if issue == "extra-code":
            (lesson.starter / "solution.py").write_bytes(b"pass")
        elif issue == "missing":
            (lesson.starter / "README.md").unlink()
        else:
            (lesson.starter / "main.py").write_bytes(
                {"nul": b"bad\x00", "encoding": b"\xff", "oversize": b"x" * (512 * 1024 + 1)}[issue])
        lesson.pack()
    with pytest.raises(ValueError):
        lesson.open()
    assert lesson.calls[-1] == "/v1/sessions/current"


def test_receipt_loss_replays_the_same_attempt_and_only_submits_main(lesson):
    work = lesson.open()
    lesson.drop = True
    source = (SOURCE + "print(a+b)\n").encode()
    with pytest.raises(TimeoutError):
        work.submit(source, "a" * 48)
    assert work.pending_digest == lesson.receipt["source_sha256"]
    sid, digest = work.submit(source, "a" * 48)
    assert (sid, digest) == ("bsub_1", work.pending_digest)
    assert list(lesson.uploads) == ["a" * 48]
    assert not any(p.startswith("/v1/submissions/") for p in lesson.calls)
    with tarfile.open(fileobj=io.BytesIO(lesson.uploads["a" * 48][0]), mode="r:gz") as archive:
        assert sorted(archive.getnames()) == [BUNDLE_MANIFEST_NAME, "main.py"]
        assert archive.extractfile("main.py").read() == source
    with pytest.raises(RuntimeError, match="409"):
        work.submit(b"pass", "a" * 48)
    assert work.submit(source, "b" * 48) == ("bsub_2", digest)
    work.close()


def test_check_ownership_source_and_publication_before_returning_result(lesson):
    work = lesson.open()
    sid, digest = work.submit(b"pass", "a" * 48)
    for status in ("received", "running", "graded", "infra_failed"):
        lesson.receipt["state"] = status
        assert work.result(sid, digest) is None
    assert not any(path.endswith("/result") for path in lesson.calls)
    lesson.receipt["state"] = "published"
    for other in ("bsub_other", "../other"):
        with pytest.raises(RuntimeError):
            work.result(other, digest)
    with pytest.raises(RuntimeError):
        work.result(sid, "other")
    assert not any(path.endswith("/result") for path in lesson.calls)
    result = dict(state="published", submission_id=sid, source_sha256=digest, score=60, rubric={}, diagnostics=[])
    for field in ("submission_id", "source_sha256", "state"):
        lesson.result = {**result, field: "other"}
        with pytest.raises(RuntimeError):
            work.result(sid, digest)
    lesson.result = result
    assert work.result(sid, digest) == result
    work.close()


def test_invalid_attempt_or_source_cannot_send_a_submission(lesson):
    work = lesson.open()
    for source in (b"\xff", b"\x00", b"x" * (512 * 1024 + 1)):
        with pytest.raises(ValueError):
            work.submit(source, "a" * 48)
    with pytest.raises(ValueError):
        work.submit(b"pass", "")
    assert work.pending_digest is None and not lesson.uploads
    work.close()


def test_demo_accepts_docker_desktop_repo_digest_without_relaxing_server_policy():
    short = "autograde-fixed-stdio@sha256:" + "a" * 64
    full = "docker.io/library/" + short
    assert demo.demo_image_reference(short, "docker") == full
    for runtime in ("docker", "podman"):
        assert demo.demo_image_reference(full, runtime) == full
        private = "registry.example.edu:5000/grading/" + short
        assert demo.demo_image_reference(private, runtime) == private
    with pytest.raises(demo.RunnerImageAvailabilityError):
        demo.demo_image_reference(short, "podman")
    for invalid in ("autograde-fixed-stdio:demo", "sha256:" + "a" * 64,
                    "pilot-local:v1", short[:-1], short + " ", short + "@sha256:" + "b" * 64):
        with pytest.raises(demo.RunnerImageAvailabilityError):
            demo.demo_image_reference(invalid, "docker")
