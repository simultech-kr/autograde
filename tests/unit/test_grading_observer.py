"""Check the AMD64 diagnostic client and retry gates without a guest or installation media."""
import json
import os
from pathlib import Path
import sys
from types import SimpleNamespace
from unittest.mock import Mock, call

import pytest

if os.name != "posix":
    pytest.skip("The Ubuntu trial runner requires POSIX file operations.", allow_module_level=True)

saved = sys.path[:]
try:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "isolated/classroom_vm"))
    import check_grading_x86 as trial
    import grading_guest as guest
    from scripts.grading_check import events
    from scripts.maintenance import stable_run
finally:
    sys.path[:] = saved


SID = "bsub_" + "s" * 24
SANDBOX = "sandbox_execution_failed"
WORKER = "worker_interrupted"
CREATE = "/v1/assignments/private-task/submissions"
POLL = f"/v1/submissions/{SID}"
BEGIN, END = 1_900_000_000, 2_012_999_999


def receipt(phase, log="complete", code=SANDBOX):
    hints = dict.fromkeys((*events._PHASES, "unknown", "ambiguous"), 0)
    counts = dict(worker_interrupted=0, sandbox_execution_failed=0, latest=1, repeated=0, budget_exhausted=0)
    counts[code] = 1
    if phase == "budget_exhausted":
        counts[phase] = 1
    elif phase != WORKER:
        hints[phase] = 1
    return dict(schema="autograde.grading-check.v1", scope="receipt", platform="ubuntu",
                release="3d1ca87cd4ba", production_approved=False, status="interrupted",
                counts=counts, events=hints, log=log)


@pytest.mark.parametrize("phase,log", [
    *((phase, "complete") for phase in events._PHASES),
    ("ambiguous", "tail"), ("unknown", "unavailable"), ("unknown", "complete"),
    ("budget_exhausted", "not_needed"), (WORKER, "not_needed"),
])
def test_receipt_reports_only_the_matching_hint(phase, log):
    code = WORKER if phase == WORKER else SANDBOX
    assert guest._checked_phase(receipt(phase, log, code), code) == (phase, log)


@pytest.mark.parametrize("field,value", [
    ("scope", "course"), ("status", "clear"), ("platform", "macos"), ("release", "other"),
    ("schema", "other"), ("production_approved", 0), ("counts.latest", 0), ("counts.repeated", 1),
    ("counts.worker_interrupted", 1), ("counts.budget_exhausted", 1), ("events.unknown", 1),
    ("events.sandbox_create_failed", True), ("events.private-text", 0), ("log", "unavailable"),
])
def test_inconsistent_receipts_cannot_supply_a_hint(field, value):
    row = receipt("sandbox_create_failed")
    parent, _, key = field.rpartition(".")
    (row[parent] if parent else row)[key] = value
    with pytest.raises((AssertionError, ValueError)):
        guest._checked_phase(row, SANDBOX)


@pytest.mark.parametrize("error,expected", [("busy", "error_busy"), ("private-text", "error_unknown")])
def test_receipt_id_only_goes_to_pinned_checker_stdin(tmp_path, monkeypatch, error, expected):
    tool = tmp_path.resolve() / trial.EXTRA
    tool.write_bytes(b"synthetic checker")
    monkeypatch.setattr(guest, "TOOL", trial.digest(tool.read_bytes()))
    monkeypatch.setattr(guest, "sys", SimpleNamespace(argv=[str(tool)], executable=sys.executable))
    response = SimpleNamespace(returncode=2, stdout=json.dumps({"error": error}).encode(), stderr=b"")
    run = Mock(return_value=response)
    monkeypatch.setattr(guest, "subprocess", SimpleNamespace(run=run))
    assert guest._diagnose_submission(tmp_path, "course", SID, SANDBOX) == (expected, "unavailable")
    run.assert_called_once_with(
        [sys.executable, "-ISB", tool, "--root", tmp_path, "--course", "course", "--receipt-stdin", "--json"],
        input=(SID + "\n").encode(), env={"PATH": "/usr/bin:/bin"}, capture_output=True, timeout=90)
    with pytest.raises(AssertionError):
        guest._diagnose_submission(tmp_path, "course", SID + "\nother", SANDBOX)
    tool.write_bytes(b"changed")
    with pytest.raises(AssertionError):
        guest._diagnose_submission(tmp_path, "course", SID, SANDBOX)
    assert run.call_count == 1


@pytest.fixture
def observers(monkeypatch):
    diagnose, engine = Mock(), Mock()
    monkeypatch.setattr(guest, "_diagnose_submission", diagnose)
    monkeypatch.setattr(guest, "_engine_history", engine)
    monkeypatch.setattr(guest, "time", SimpleNamespace(time_ns=Mock(side_effect=[BEGIN, END])))
    return diagnose, engine


@pytest.mark.parametrize("index,revision,ordinal", [(0, 0, 1), (1, 0, 2), (0, 1, 3), (1, 1, 4)])
def test_success_forwards_calls_and_objects_without_diagnostics(observers, capsys, index, revision, ordinal):
    accepted = {"submission": {"submission_id": SID}}
    published = {"submission": {"state": "published"}}
    result = {"result": {"private": "answer"}}
    submitted = SID, result["result"]
    client = SimpleNamespace(request=Mock(side_effect=[accepted, published, result]))
    bundles = object()

    def submit(proxy, task, files, source):
        assert task == "private-task" and files is bundles and source == b"private source"
        assert proxy.request(CREATE, archive=source, expected=(202,)) is accepted
        assert proxy.request(POLL) is published
        assert proxy.request(POLL + "/result") is result
        return submitted

    actual = guest._observed_submission({"submit": submit}, None, "course", client, "private-task",
                                        bundles, b"private source", index, revision)
    assert actual is submitted
    assert client.request.call_args_list == [
        call(CREATE, archive=b"private source", expected=(202,)), call(POLL), call(POLL + "/result")]
    for probe in observers:
        probe.assert_not_called()
    assert capsys.readouterr() == (f"[grade-check] published {ordinal}\n", "")


@pytest.mark.parametrize("code", [SANDBOX, WORKER, "private-error"])
@pytest.mark.parametrize("unavailable", [False, True])
def test_observation_keeps_original_exception_and_never_prints_private_data(observers, capsys, code, unavailable):
    diagnose, engine = observers
    error = RuntimeError("private error " + SID)
    app = SimpleNamespace(root="/private/root")
    accepted = {"submission": {"submission_id": SID}}
    failed = {"submission": {"state": "infra_failed", "failure": {"code": code, "message": "private"}}}
    client = SimpleNamespace(request=Mock(side_effect=[accepted, failed]))
    hint = (WORKER, "not_needed") if code == WORKER else ("sandbox_create_failed", "tail")
    diagnose.return_value = hint
    engine.return_value = guest._case_history(b"start 1900000000\ndie 2012999999 137\n", BEGIN, END)
    if unavailable:
        diagnose.side_effect = ValueError("private receipt")
        engine.side_effect = OSError("private engine")

    def submit(proxy, *args):
        proxy.request(CREATE)
        proxy.request(POLL)
        diagnose.assert_not_called()
        engine.assert_not_called()
        raise error

    with pytest.raises(RuntimeError) as caught:
        guest._observed_submission({"submit": submit}, app, "private-course", client, "private-task",
                                   None, b"private source", 0, 1)
    assert caught.value is error
    if code == "private-error":
        diagnose.assert_not_called()
        engine.assert_not_called()
        assert capsys.readouterr() == ("", "")
        return
    diagnose.assert_called_once_with(app.root, "private-course", SID, code)
    engine.assert_called_once_with(BEGIN, END)
    phase = "unavailable unavailable" if unavailable else " ".join(hint)
    totals = "unavailable" if unavailable else "0 1 1 0 0 0 1 112"
    assert capsys.readouterr() == (
        f"[grade-check] interrupted 3 {code} 112\n[grade-check] receipt {phase}\n[grade-check] engine {totals}\n", "")


def test_lifecycle_counts_only_events_within_submission_clock():
    raw = (b"die 1899999999 137\ncreate 1900000000\nstart 1900000001\nother 1900000002 private\n"
           b"die 1900000003 0\nkill 2000000000\noom 2000000001\ndestroy 2000000002\n"
           b"die 2012999999 137\ndie 2013000000 1\n")
    assert guest._case_history(raw, BEGIN, END) == dict(
        create=1, start=1, die=2, destroy=1, kill=1, oom=1, nonzero=1, last_die_ms=112)


@pytest.mark.parametrize("raw", [b"die 1900000000 private", b"die 1900000000 1 extra",
                                 b"create 1900000000\n" * 17, b" " * 16385])
def test_unbounded_or_malformed_history_is_rejected(raw):
    with pytest.raises(AssertionError):
        guest._case_history(raw, BEGIN, END)


@pytest.fixture(scope="module")
def manifests():
    # The four large inputs are represented only by their approved hashes.
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(sys, "path", sys.path[:])
        base = trial.baseline.trial._instrumented()
        pairs = {}
        for edition in ("standard", "google"):
            packet = base.payload("amd64", edition)
            before = {name: trial.digest(body) for name, body in packet.items()}
            before.update({"old.zip": base.INSTALLERS[edition, 1], "new.zip": base.INSTALLERS[edition, 2],
                           "checker.pyz": base.amd.CHECKER, "update.pyz": base.kit.PIN})
            source = packet[trial.LESSON]
            after = {**before, trial.LESSON: trial.digest(trial.script(source)), trial.EXTRA: guest.TOOL}
            pairs[edition] = SimpleNamespace(before=before, after=after, source=source)
        return pairs


@pytest.mark.parametrize("edition", ["standard", "google"])
def test_only_the_observer_and_tool_differ_from_pinned_inputs(manifests, edition):
    inputs = manifests[edition]
    host = SimpleNamespace(encode=stable_run._encoded)
    assert trial._prior(edition, inputs.after, host) == inputs.before
    assert trial.digest(host.encode(inputs.after)) == trial.OBSERVED[edition]
    with pytest.raises(ValueError):
        trial.script(inputs.source + b"\n")
    for key in (trial.EXTRA, "new.zip", "checker.pyz", "seat_update_guest.py", "extra"):
        with pytest.raises(ValueError):
            trial._prior(edition, {**inputs.after, key: "f" * 64}, host)


@pytest.fixture
def guarded(monkeypatch, tmp_path, manifests):
    media = tmp_path.resolve() / "media"
    monkeypatch.setattr(trial, "OUTPUT", tmp_path.resolve() / "trial")
    monkeypatch.setattr(sys, "path", sys.path[:])
    source = trial._private_module("classwork_x86")
    host = source.amd64()
    # Keep the original failure limit, but make runtime access impossible.
    host.runner = SimpleNamespace(check_runtime=Mock(side_effect=AssertionError("unexpected launch")))
    retry = Mock(return_value="0ffd4c85627b74967fc2a152bcda471947df89544ec442352a868dc09491d66e")
    collect, read = Mock(), Mock()
    host.retry_key, host.collect, host.read = retry, collect, read
    host.inputs = lambda source, edition, tar=None: manifests[edition].after.copy()
    host.spec = lambda edition: {"ag-trial": edition.encode()}
    source.amd64 = lambda: host
    monkeypatch.setattr(trial, "_private_module", lambda name: source)
    return SimpleNamespace(host=trial.amd64(media), media=media, retry=retry, collect=collect, read=read)


@pytest.mark.parametrize("edition", ["standard", "google"])
def test_retry_key_binds_work_boot_files_and_new_inputs(guarded, manifests, edition):
    host, media, retry = guarded.host, guarded.media, guarded.retry
    before, observed = manifests[edition].before, manifests[edition].after
    files = host.spec(edition)
    retry.reset_mock()
    host.retry_key(edition, trial.WORK, observed, files)
    retry.assert_called_once_with(edition, trial.WORK, before, files)
    for work, pins, boot in [(media, observed, files), (trial.WORK, observed, {}),
                             (trial.WORK, before, files), (trial.WORK, {**observed, trial.LESSON: "other"}, files)]:
        with pytest.raises(ValueError):
            host.retry_key(edition, work, pins, boot)
    with pytest.raises(ValueError):
        host.inputs(media.parent, edition)
    assert retry.call_count == 1


def test_only_four_ordered_publications_can_pass_collection(guarded, tmp_path):
    host, collect = guarded.host, guarded.collect
    pins = host.inputs(guarded.media, "standard")
    log = tmp_path.resolve() / "guest.log"
    lines = [f"[grade-check] published {n}\r\n".encode() for n in range(1, 5)]
    for sequence in (lines, lines[1:], lines[::-1], lines + lines[:1], lines + [b"[grade-check] interrupted\n"]):
        body = b"unrelated\n" + b"".join(sequence)
        log.write_bytes(body)
        collect.return_value = {}, trial.digest(body)
        if sequence == lines:
            assert host.collect(log.parent, "standard", pins) == collect.return_value
        else:
            with pytest.raises(ValueError):
                host.collect(log.parent, "standard", pins)
    log.write_bytes(b"".join(lines))
    with pytest.raises(ValueError):
        host.collect(log.parent, "standard", pins)


@pytest.fixture
def first_failure(guarded, monkeypatch):
    host, media = guarded.host, guarded.media
    guard = host.stable_run
    assert guard is not stable_run
    folder = trial.OUTPUT / "standard"
    original = folder / trial.ORIGINAL
    original.mkdir(parents=True)
    log = original / "guest.log"
    log.write_bytes(b"synthetic failure")
    monkeypatch.setattr(trial, "FIRST", trial.digest(log.read_bytes()))
    key = guarded.retry.return_value
    fd = os.open(folder, os.O_RDONLY | os.O_DIRECTORY)
    try:
        identity = guard.qa_run._identity(original.stat())
        marker = guard._failure(folder, fd, media, key, trial.ORIGINAL, identity)
        guard.qa_run._record(fd, guard._marker(trial.ORIGINAL), marker)
        host.first()
        yield folder, fd
    finally:
        os.close(fd)


def test_second_failure_prevents_a_third_guest(guarded, first_failure):
    folder, _ = first_failure
    host, media = guarded.host, guarded.media
    (folder / "failed-0123456789abcdef.json").write_bytes(b"second failure")
    with pytest.raises(ValueError, match="두 차례 실패"):
        host.run_one(media, "standard", folder, trial.WORK, trial.NODE,
                     host.inputs(media, "standard"), host.spec("standard"))
    host.runner.check_runtime.assert_not_called()


def test_first_failure_is_preserved_and_completed_trial_not_restarted(guarded, first_failure):
    folder, fd = first_failure
    host, media = guarded.host, guarded.media
    guard, key = host.stable_run, guarded.retry.return_value
    prior = {trial.ORIGINAL: guard._review(folder, fd, media, key, trial.ORIGINAL)}
    proof, summary = folder / "verified.json", folder / "summary.json"
    proof.write_bytes(b"verified")
    summary.write_bytes(b"summary")
    stamp = guard.verified_builds.stamp(proof.lstat())
    guard._retire_prior(folder, fd, media, key, prior, proof.read_bytes(), stamp, summary.read_bytes())
    assert set(os.listdir(folder)) == host.COMPLETE | {trial.ORIGINAL, guard._marker(trial.ORIGINAL)}
    pins, files = host.inputs(media, "standard"), host.spec("standard")
    host.run_one(media, "standard", folder, trial.WORK, trial.NODE, pins, files)
    guarded.read.assert_called_once_with(folder, "standard", pins, files, pending=True)
    (folder / trial.ORIGINAL / "guest.log").write_bytes(b"altered failure")
    for path in (folder, folder.parent / "other"):
        with pytest.raises(ValueError):
            host.run_one(media, "standard", path, trial.WORK, trial.NODE, pins, files)
    host.runner.check_runtime.assert_not_called()
