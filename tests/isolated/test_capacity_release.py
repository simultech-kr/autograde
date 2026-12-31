"""Offline regressions for the R10.49.57 concurrent HTTPS acceptance checks."""

import copy
from types import SimpleNamespace

import check_capacity_release as probe
import pytest


def responses(monkeypatch, *, state="published", change=None):
    portal = SimpleNamespace(portal=object(), scope="scope", revision="v")
    trial = SimpleNamespace(course="demo", assignment="a")
    prior = ("old", 100, "x", b"")
    record = ("new", 60, "y", b"")
    row = {
        "assignment_id": "a",
        "submission_id": "new",
        "code_version": "y",
        "previous_best_id": "old",
        "previous_best_score": 100,
        "state": state,
        "published_at": "t",
        "score": 60,
        "max_score": 100,
    }
    history = [{"submission_id": r[0], "score": r[1], "code_version": r[2]} for r in (record, prior)]
    body = {"latest": [row], "history": history}
    if change:
        change(body)
    monkeypatch.setattr(probe.clients, "_overview", lambda *a: (body, "csrf", "v"))
    return (portal, trial, "demo", record, prior), body


def test_observed_resubmission_uses_its_own_grade_and_previous_best(monkeypatch):
    args, _ = responses(monkeypatch)
    monitor = probe.Monitor()
    assert monitor.visible(*args) == "t"
    assert monitor.states == {"published": 1} and len(monitor.reads) == 1


@pytest.mark.parametrize(
    "change",
    [
        lambda b: b["latest"][0].update(score=100),
        lambda b: b["latest"][0].update(submission_id="old"),
        lambda b: b["latest"][0].update(assignment_id="other"),
        lambda b: b["latest"][0].update(code_version="x"),
        lambda b: b["latest"][0].update(previous_best_score=60),
        lambda b: b["latest"][0].update(previous_best_id="new"),
        lambda b: b["latest"][0].update(state="running"),
        lambda b: b["history"][0].update(score=100),
        lambda b: b["history"].clear(),
        lambda b: b["history"].reverse(),
    ],
)
def test_cannot_claim_success_for_stale_or_foreign_result(monkeypatch, change):
    args, _ = responses(monkeypatch, change=change)
    with pytest.raises(AssertionError):
        probe.Monitor().visible(*args)


@pytest.mark.parametrize("state", ["infra_failed", "assessment_failed"])
def test_terminal_state_never_counts_as_queue_latency(monkeypatch, state):
    args, _ = responses(monkeypatch, state=state)
    with pytest.raises(probe.clients._GradeInterrupted):
        probe.Monitor().visible(*args)


def test_interval_changes_only_after_explicit_state_update(monkeypatch):
    args, body = responses(monkeypatch)
    current = body["latest"][0]
    ticks = []
    origin = [0]
    monkeypatch.setattr(probe.time, "monotonic", lambda: origin[0])
    original = copy.deepcopy(current)
    current.update(state="queued", score=None, published_at=None)

    def advance(seconds):
        ticks.append(seconds)
        origin[0] += seconds
        if len(ticks) == 1:
            current.update(state="running")
        elif len(ticks) == 2:
            origin[0] = 61
        else:
            current.update(original)

    monkeypatch.setattr(probe.time, "sleep", advance)
    monitor = probe.Monitor()
    assert monitor.visible(*args) == "t"
    assert ticks == [3, 1, 15]
    assert monitor.states == {"queued": 1, "running": 2, "published": 1}


def test_metrics_ambiguity_is_refused():
    stream = probe.Metrics()
    with pytest.raises(ValueError):
        stream.record("WEB_CLASS_METRICS")
    stream.write('WEB_CLASS_METRICS {"students": 20}\n')
    stream.write('WEB_CLASS_TIMING final {"n": 20}\n')
    assert stream.record("WEB_CLASS_METRICS") == {"students": 20}
    stream.write('WEB_CLASS_METRICS {"students": 20}\n')
    with pytest.raises(ValueError):
        stream.record("WEB_CLASS_METRICS")


@pytest.fixture
def issued():
    import json
    from pathlib import Path

    root = Path(__file__).resolve().parents[2] / "docs/testing/assets/capacity57"
    return [
        json.loads((root / f"{edition}-{size}.json").read_bytes())
        for size in (20, 40)
        for edition in ("standard", "google")
    ]


def test_report_is_reproducible(issued):
    import capacity_report as report

    source = report.ROOT / "docs/testing/assets/capacity57/index.html"
    assert source.read_bytes() == report.render(issued) == report.render(list(reversed(issued)))
    with pytest.raises(ValueError):
        report.render(issued + [issued[0]])
    assert report.render(issued).count(b"<section id=") == 4


@pytest.mark.parametrize(
    "edit",
    [
        lambda x: x.update(client_wheel_sha256="0" * 64),
        lambda x: x.update(page_sha256="0" * 64),
        lambda x: x.update(server_sha256="0" * 64),
        lambda x: x.update(production_approved=True),
        lambda x: x.update(physical_seats=True),
        lambda x: x.update(external_google_account_tested=True),
        lambda x: x.update(clean_stop=False),
        lambda x: x.update(edition="invalid"),
        lambda x: x.update(edition="google"),
        lambda x: x.update(students=True),
        lambda x: x.update(student_key="hidden"),
        lambda x: x["metrics"].update(previous_verified=0),
        lambda x: x["metrics"].update(cross_student_denials=0),
        lambda x: x["metrics"]["final_receipt_seconds"].update(p95=float("inf")),
        lambda x: x["metrics"]["first_receipt_seconds"].update(max=-1),
        lambda x: x["metrics"]["final_visible_seconds"].update(max=0),
        lambda x: x["metrics"]["first_result_seconds"].update(p95=0),
        lambda x: x["metrics"]["retry_stages"]["export"].update(web_429=10),
        lambda x: x["portal_reads"]["states"].update(running=123456),
        lambda x: x["portal_reads"]["states"].update(unknown=16),
        lambda x: x["restore"].update(stale_denied=0),
        lambda x: x["guidance"].update(messages=0),
        lambda x: x["waves"]["first"].update(running_peak=8),
        lambda x: x["waves"]["first"].update(queue_peak=200),
        lambda x: x["waves"]["first"]["timeline"].pop(),
        lambda x: x["waves"]["final"]["timeline"][-1].__setitem__(4, 1),
        lambda x: x["waves"]["first"]["timeline"][2].__setitem__(0, -5),
        lambda x: x["waves"]["final"]["timeline"][3].__setitem__(2, 7),
        lambda x: x["waves"]["first"].update(timeline=[]),
        lambda x: x["waves"]["final"]["running_to_graded_seconds"].update(max=9000),
    ],
)
def test_report_refuses_mismatched_or_partial_evidence(issued, edit):
    import capacity_report as report

    edit(issued[0])
    with pytest.raises(ValueError):
        report.render(issued)


def test_queue_snapshot_excludes_seed_and_previous_wave():
    from contextlib import contextmanager

    @contextmanager
    def connection():
        def execute(query, values):
            assert values == ("only-this-assignment",)
            assert "WHERE assignment_id=?" in query and "SELECT submission_id,state" in query
            rows = [
                {"submission_id": str(i), "state": state}
                for i, state in enumerate(
                    ("published", "published", "accepted", "queued", "running", "graded", "published")
                )
            ]
            return SimpleNamespace(fetchall=lambda: rows)

        yield SimpleNamespace(execute=execute)

    state = SimpleNamespace(_connection=connection)
    assert probe.Monitor().snapshot(state, "only-this-assignment", {"0", "1"}) == [2, 1, 1, 1]


def test_monitor_does_not_convert_failed_probes_to_zero(monkeypatch):
    monitor = probe.Monitor()

    def failed(*args):
        raise RuntimeError("sample unavailable")

    monkeypatch.setattr(monitor, "snapshot", failed)
    monkeypatch.setattr(monitor, "observe", lambda *args: {"one": 1})
    with pytest.raises(RuntimeError, match="sample unavailable"):
        monitor.queued(None, None, set(), [object()])
    assert not monitor.waves


def test_monitor_requires_complete_publication(monkeypatch):
    monitor = probe.Monitor()
    monkeypatch.setattr(monitor, "snapshot", lambda *args: [0, 0, 1, 0])
    monkeypatch.setattr(monitor, "observe", lambda *args: {"one": 1})
    with pytest.raises(AssertionError):
        monitor.queued(None, None, set(), [object()])
    assert not monitor.waves


def test_mismatched_joined_fixture_is_rejected(tmp_path):
    name = "Autograde-Server-R10.49.57"
    folder = tmp_path / name
    folder.mkdir()
    (folder / f"{name}-standard-macos-arm64.zip").write_bytes(b"bad")
    with pytest.raises(ValueError, match="Unreviewed"):
        probe.pin_client_package(tmp_path, "standard", tmp_path)
    assert not (tmp_path / "wheel").exists()
