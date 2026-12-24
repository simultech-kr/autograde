"""The optional classmate may only use the reviewed disposable course and answers."""
from hashlib import sha256
from pathlib import Path
import ssl
import sys
import tempfile
import threading
import time
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from autograde.platform_bundle import BundleStore

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
try:
    from scripts import demo_python_class as demo
    from scripts.portal_trial import trial_cohort as cohort
finally:
    sys.path.pop(0)

SAMPLES = ROOT / "src/autograde/workshops/python_bicycle/instructor"
COURSE = "py101-2026-2-1234abcd"
TASK = "basn_bicycle"
PINS = {"990001": "a" * 24, "990002": "b" * 24, "990003": "c" * 24}


@pytest.fixture()
def lesson():
    tls = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)

    def server(port):
        return SimpleNamespace(public_base_url=f"https://127.0.0.1:{port}",
                               demo_tls_context=tls, server_address=("127.0.0.1", port + 10))

    web, api = server(23450), server(23451)
    with tempfile.TemporaryDirectory(prefix="autograde-python-demo-") as temp:
        bundles = BundleStore(Path(temp).resolve() / "data/bundles")
        starter = bundles.create_from_directory(SAMPLES.parent / "starter", kind="starter")
        accepted = dict(assignment_id=TASK, course_key=COURSE, delivery_mode="bundle",
                        environment_package="python-3.12", remote_practice_enabled=False,
                        starter=dict(size_bytes=starter.path.stat().st_size, sha256=starter.digest))
        state = SimpleNamespace(accepted=accepted, submissions=[], results=[], queries=[], closed=0,
                                intercept=lambda *_: None)
        client = SimpleNamespace(authorization=None)

        def authorize(recipient, code, task):
            assert recipient is client and code == "once" and task == TASK
            recipient.authorization = "Bearer secret"
            return accepted

        def request(path, *, expected=(200,), method=None, archive=None, idempotency_key=None):
            assert client.authorization == "Bearer secret"
            state.queries.append(path)
            if path == "/v1/sessions/current":
                assert method == "DELETE" and expected == (204,)
                state.closed += 1
                return
            if path == f"/v1/assignments/{TASK}/starter":
                return starter.path.read_bytes()
            if archive is not None:
                assert expected == (202,) and path == f"/v1/assignments/{TASK}/submissions"
                state.submissions.append((archive, idempotency_key))
                receipt = dict(submission_id=f"bsub_{len(state.submissions)}", assignment_id=TASK,
                               source_sha256="sha256:" + sha256(archive).hexdigest(), state="published")
                state.intercept("post", receipt)
                state.receipt = receipt
                return {"submission": receipt}
            receipt = state.receipt
            assert path.startswith("/v1/submissions/" + receipt["submission_id"])
            if not path.endswith("/result"):
                state.intercept("poll", receipt)
                return {"submission": receipt}
            first = len(state.submissions) == 1
            result = receipt | dict(score=60 if first else 100, max_score=100,
                                    previous_best=None if first else dict(submission_id="bsub_1", score=60))
            state.intercept("result", result)
            state.results.append(result)
            return {"result": result}

        client.request = request
        module = SimpleNamespace(__file__=demo.__file__, _submission_bundle=demo._submission_bundle,
                                 _authorize_claim=authorize, Browser=Mock(return_value=client),
                                 claim=Mock(return_value="once"))
        args = dict(demo=module, web=web, api=api, course=COURSE, pins=PINS, assignment=TASK,
                    bundles=bundles, samples=SAMPLES)
        state.args = args
        state.make = lambda **kw: cohort.DemoCohort(**(args | kw))
        yield state


def wait_for(worker, stage):
    end = time.monotonic() + 4
    while worker.snapshot()["stage"] not in ("failed", "done", stage) and time.monotonic() < end:
        time.sleep(.01)
    assert worker.snapshot() == {"stage": stage}


def test_two_real_bundles_once_and_no_other_students(lesson):
    worker = lesson.make()
    entered, release = threading.Event(), threading.Event()

    def intercept(event, receipt):
        if event == "post" and len(lesson.submissions) == 2:
            entered.set()
            assert release.wait(3)

    lesson.intercept = intercept
    assert worker.snapshot() == {"stage": "idle"} and not lesson.queries
    assert worker.start()
    try:
        assert entered.wait(3)
        assert worker.snapshot() == {"stage": "partial"}
        assert not any(worker.start() for _ in range(4))
        assert not lesson.closed and len(lesson.results) == 1
    finally:
        release.set()
    wait_for(worker, "done")
    assert worker.start() is False
    worker.close()
    assert [r["score"] for r in lesson.results] == [60, 100]
    assert lesson.closed == 1 and len(lesson.submissions) == 2
    lesson.args["demo"].Browser.assert_called_once_with(lesson.args["api"])
    lesson.args["demo"].claim.assert_called_once_with(lesson.args["web"], COURSE, "990001", PINS["990001"], TASK)
    keys = set()
    for (body, key), name in zip(lesson.submissions, ("partial", "solution"), strict=True):
        expected = demo._submission_bundle(lesson.args["bundles"], (SAMPLES / f"{name}.py").read_bytes())
        assert body == expected.path.read_bytes()
        assert key == sha256(f"trial-classmate/{TASK}/{expected.digest}".encode()).hexdigest()
        keys.add(key)
    assert len(keys) == 2


@pytest.mark.parametrize("invalid", [
    "nonlocal", "http", "path", "alias", "tls", "hostname", "listener", "store", "course", "assignment",
    "pins", "extra", "pin", "samples",
])
def test_untrusted_class_never_makes_a_request(lesson, invalid, tmp_path):
    args = lesson.args
    web, api = args["web"], args["api"]
    if invalid == "nonlocal":
        api.public_base_url = "https://example.org:12345"
    elif invalid == "http":
        web.public_base_url = "http://127.0.0.1:12345"
    elif invalid == "path":
        api.public_base_url += "/external"
    elif invalid == "alias":
        web.public_base_url = api.public_base_url
    elif invalid == "tls":
        api.demo_tls_context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    elif invalid == "hostname":
        web.demo_tls_context.check_hostname = False
    elif invalid == "listener":
        api.server_address = ("0.0.0.0", 12345)
    elif invalid == "store":
        args["bundles"] = BundleStore(tmp_path / "data/bundles")
    elif invalid == "course":
        args["course"] = "come2201"
    elif invalid == "assignment":
        args["assignment"] = "basn_bicycle/../other"
    elif invalid == "pins":
        args["pins"] = {"990001": PINS["990001"]}
    elif invalid == "extra":
        args["pins"] = PINS | {"another": "d" * 24}
    elif invalid == "pin":
        args["pins"] = PINS | {"990001": "000123"}
    else:
        args["samples"] = tmp_path
    worker = lesson.make()
    assert worker.start()
    wait_for(worker, "failed")
    assert not lesson.queries
    args["demo"].claim.assert_not_called()


def test_modified_packaged_solution_blocks_both_submissions(lesson, tmp_path):
    lesson.args["demo"].__file__ = tmp_path / "scripts/demo_python_class.py"
    samples = tmp_path.resolve() / "src/autograde/workshops/python_bicycle/instructor"
    samples.mkdir(parents=True)
    (samples / "partial.py").write_bytes((SAMPLES / "partial.py").read_bytes())
    (samples / "solution.py").write_text("private")
    worker = lesson.make(samples=samples)
    assert worker.start()
    wait_for(worker, "failed")
    assert not lesson.queries
    lesson.args["demo"].claim.assert_not_called()


@pytest.mark.parametrize("field, bad", [
    ("course_key", "other"), ("assignment_id", "basn_foreign"), ("environment_package", "python-3.10"),
    ("remote_practice_enabled", True), ("delivery_mode", "other"), ("starter", {"size_bytes": 1}),
])
def test_invalid_claim_revokes_session_without_submitting(lesson, field, bad):
    lesson.accepted[field] = bad
    worker = lesson.make()
    worker.start()
    wait_for(worker, "failed")
    assert not lesson.submissions and lesson.closed == 1
    assert not worker.start()


@pytest.mark.parametrize("event, field, bad", [
    ("post", "source_sha256", "private"), ("post", "state", "infra_failed"),
    ("post", "submission_id", "bsub_bad/URL"), ("post", "assignment_id", "wrong"),
    ("result", "source_sha256", "other"), ("result", "submission_id", "bsub_other"),
    ("result", "previous_best", {"score": 60}), ("result", "score", 100),
    ("result", "state", "running"), ("result", "max_score", 200),
])
def test_mismatches_stop_the_second_submission_and_cannot_be_replayed(lesson, event, field, bad):
    def intercept(stage, body):
        if stage == event:
            body[field] = bad

    lesson.intercept = intercept
    worker = lesson.make()
    worker.start()
    wait_for(worker, "failed")
    assert len(lesson.submissions) == 1 and lesson.closed == 1
    assert worker.start() is False


def test_same_receipt_cannot_count_twice(lesson):
    def intercept(stage, body):
        if stage == "post":
            body["submission_id"] = "bsub_1"
    lesson.intercept = intercept
    worker = lesson.make()
    worker.start()
    wait_for(worker, "failed")
    assert len(lesson.results) == 1 and lesson.closed == 1
    assert not worker.start()


def test_interrupted_upload_never_repeats_or_leaks_details(lesson, capsys):
    def fail(*_):
        raise ConnectionError("Bearer secret 000123")
    lesson.intercept = fail
    worker = lesson.make()
    worker.start()
    wait_for(worker, "failed")
    assert worker.snapshot() == {"stage": "failed"}
    assert not worker.start() and len(lesson.submissions) == 1 and lesson.closed == 1
    assert "secret" not in "".join(capsys.readouterr())


def test_wait_and_teardown_are_interruptible(lesson):
    waiting = threading.Event()

    def intercept(stage, body):
        if stage == "post":
            body["state"] = "queued"
        if stage == "poll":
            waiting.set()

    lesson.intercept = intercept
    worker = lesson.make()
    assert worker.start() and waiting.wait(3)
    assert worker.snapshot() == {"stage": "running"}
    worker.close()
    assert lesson.closed == 1 and len(lesson.submissions) == 1
    assert not worker.start() and worker.snapshot() == {"stage": "failed"}


def test_closing_unstarted_worker_never_posts(lesson):
    worker = lesson.make()
    worker.close()
    assert not worker.start()
    assert not lesson.queries
