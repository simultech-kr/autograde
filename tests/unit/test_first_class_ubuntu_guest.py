"""Tiny synthetic first-class boot transcripts. Never boot a guest or read a classroom disk."""
import ast
from contextlib import nullcontext
from hashlib import sha256
import json
import os
from pathlib import Path
import sys
from types import SimpleNamespace

import pytest

if os.name != "posix":
    pytest.skip("POSIX Ubuntu rehearsal", allow_module_level=True)

ROOT = Path(__file__).resolve().parents[2]
old = sys.path[:]
try:
    sys.path[:0] = [str(ROOT), str(ROOT / "tests/isolated/classroom_vm")]
    import check_first_class_ubuntu as trial
    import first_class_payload as payload
finally:
    sys.path[:] = old


@pytest.fixture(autouse=True)
def guest_module_paths():
    # The legacy guest readers insert their own import directories on replay.
    saved = sys.path[:]
    try:
        yield
    finally:
        sys.path[:] = saved


def digest(value):
    return sha256(value).hexdigest()


def inputs(edition):
    return {"boot_candidate.py": payload.boot_program(edition), payload.recovery.NAME: b"test-only"}


def pair(edition, *, corrupt=None):
    """Use the actual recovery receipt format and controller digests on tiny synthetic inputs."""
    model = trial.replay_module().emergency
    origin, target = "a" * 64, "b" * 64
    settings = dict(configuration="c" * 64, cpu="arm64", edition=edition, rubrics=True, release=trial.FIRST_CLASS)
    transfer = dict(schema=1, phase="source", installation=settings, counts=dict(published=1, results=1, receipts=1),
                    production_approved=False, archive="d" * 64, source_check="e" * 64, machine=origin,
                    origin=origin, content="f" * 64)
    doc = dict(version=2, transfer=transfer, publications=dict.fromkeys(model.review.GROUPS, "6" * 64))
    source = previous = digest(trial.encode(doc))
    backup = dict(snapshot_id="20261229T121212Z-abcdef012345", created_at="2026-12-29T12:12:13Z")
    docs = {"source": doc}
    for phase in ("reserve", "rehearse", "restore"):
        machine = origin if phase == "reserve" else target
        docs[phase] = model.record(phase, doc, backup, source, "9" * 64, machine, previous)
        previous = digest(trial.encode(docs[phase]))
    docs["verify"] = dict(docs["restore"])
    if corrupt:
        docs[corrupt]["previous_sha256"] = "0" * 64
    first = dict(machine=origin, cert="1" * 64, boot="2" * 64, transfer="3" * 64, archive=transfer["archive"],
                 proof=source, length=8192, systemd=255, docker="28.0.1", score=100)
    after = dict(machine=target, cert="4" * 64, boot="5" * 64, transfer=first["transfer"],
                 checked_receipts=2, systemd=255, docker=first["docker"], score=60)
    reports = dict(zip(("checked-source", "sealed", "rehearsed", "restored", "verified"), docs, strict=True))
    evidence = []
    for step, row in enumerate((first, after)):
        program = trial.controller(inputs(edition), first if step else None, edition)["controller.py"]
        lines = ["[field] program-" + digest(program)]
        for event in trial.EVENTS[step]:
            if event in reports:
                phase = reports[event]
                tag = "report" if phase == "source" else "recovery"
                data = trial.encode(docs[phase])
                lines.append(f"[{tag}] {phase} {digest(data)} {data.decode().strip()}")
            if event.startswith("graded-"):
                lines.append("[lesson] " + trial.encode(trial.lesson(edition, step)).decode().strip())
            lines.append("[boot] " + event)
        raw = trial.encode(row).rstrip()
        lines.extend(("[boot] proof-" + digest(raw), "VZ OK", "STOP"))
        evidence.append(dict(serial="\n".join(lines) + "\n", raw=raw.decode()))
    return evidence


@pytest.mark.parametrize("edition", trial.EDITIONS)
def test_receipts_bind_both_editions_and_pin_the_controller_and_transfer(edition):
    files = inputs(edition)
    evidence = pair(edition)
    result = trial.verify(files, edition, evidence)
    assert result["current"] == 60 and result["previous_best"] == 100 and result["verified_receipts"] == 2
    assert result["admin_resumed"] and result["pending_start_refused"]
    assert not result["production_approved"] and not result["source_data_transferred"]
    assert result["reports"]["restore"] == result["reports"]["verify"]
    assert "transfer.tar.gz" not in result["inputs"][0]
    assert result["inputs"][1]["controller.py"] != result["inputs"][0]["controller.py"]
    with pytest.raises(ValueError):
        trial.verify({**files, payload.recovery.NAME: b"changed"}, edition, evidence)
    with pytest.raises(ValueError):
        trial.controller({"boot_candidate.py": files["boot_candidate.py"]}, None, edition)


@pytest.mark.parametrize("phase", ["reserve", "rehearse", "restore", "verify"])
def test_rehashing_an_unlinked_receipt_does_not_authorize_recovery(phase):
    with pytest.raises(ValueError):
        trial.verify(inputs("standard"), "standard", pair("standard", corrupt=phase))


@pytest.mark.parametrize("key,value", [
    ("machine", "a" * 64), ("boot", "2" * 64), ("cert", "1" * 64), ("transfer", "0" * 64),
    ("docker", "28.0.2"), ("score", 100), ("checked_receipts", True), ("checked_receipts", 1),
    ("checked_receipts", 2.0), ("systemd", 0), ("unexpected", "data"),
])
def test_rewritten_final_digest_does_not_authorize_changed_host_or_grade(key, value):
    evidence = pair("standard")
    target = evidence[1]
    old = target["raw"]
    row = json.loads(old)
    row[key] = value
    target["raw"] = trial.encode(row).decode().strip()
    target["serial"] = target["serial"].replace(digest(old.encode()), digest(target["raw"].encode()))
    with pytest.raises(ValueError):
        trial.verify(inputs("standard"), "standard", evidence)


@pytest.mark.parametrize("old,new", [
    ("[boot] blocked-review-mismatch", "[boot] restored"),
    ("[boot] blocked-reserve", "Waiting for the offline clock 121\n[boot] blocked-reserve"),
    ("[boot] blocked-closure", "unrecognized console output\n[boot] blocked-closure"),
    ('"private_column_hidden":true', '"private_column_hidden":1'),
    ('"prior_best":100', '"prior_best":60'),
    ("VZ OK\nSTOP", "VZ OK"),
])
def test_guest_output_must_match_the_closed_transcript(old, new):
    evidence = pair("google")
    text = evidence[1]["serial"]
    assert old in text
    evidence[1]["serial"] = text.replace(old, new)
    with pytest.raises(ValueError):
        trial.verify(inputs("google"), "google", evidence)


@pytest.mark.parametrize("edition", trial.EDITIONS)
def test_install_program_rejects_a_normal_host_and_enforces_setup_guards(edition):
    boot = payload.boot_program(edition)
    namespace = {"__name__": "inspect_only"}
    exec(compile(boot, "boot_candidate.py", "exec"), namespace)
    namespace["sys"] = SimpleNamespace(flags=SimpleNamespace(isolated=False))
    with pytest.raises(ValueError, match="Disposable Ubuntu VM only"):
        namespace["guard"]()
    assert namespace["MANIFEST"] == trial.PROFILE.manifests[edition]
    assert namespace["EDITION"] == edition and namespace["RELEASE"] == trial.FIRST_CLASS
    text = boot.decode()
    assert text.count('control("start", deny=True)') == 2
    assert text.count('control("setup-status")["first_admin"] == "restore-pending"') == 2
    assert text.index('== "create"') < text.index('== "resume"') < text.index('== "ready"')
    assert 'assert not (ROOT / "run/supervisor.lock").exists()' in text
    script = trial.controller(inputs(edition), None, edition)["controller.py"]
    assert b"--reference" not in script and b"--compare-data-root" not in script


def test_lesson_reports_only_expected_fields_with_precise_types(tmp_path):
    # Extract only the result checker. All command callbacks are synthetic.
    script = trial.controller(inputs("standard"), None, "standard")["controller.py"]
    fn = next(f for f in ast.parse(script).body if isinstance(f, ast.FunctionDef) and f.name == "lesson")
    observed = trial.lesson("standard", 1)
    marks = []
    ctx = dict(HOME=tmp_path, ROOT=tmp_path, USER=(), json=json, mark=marks.append,
               control=lambda _: dict(first_admin="service-active"), run=lambda *_a, **_k: json.dumps(observed))
    exec(compile(ast.Module(body=[fn], type_ignores=[]), "lesson", "exec"), ctx)
    observed.update(current=60.0)
    ctx["lesson"]("after")
    assert marks == ["graded-60"]
    for key, value in (("private_column_hidden", 1), ("extra", "data"), ("current", 100), ("prior_best", None)):
        observed = dict(trial.lesson("standard", 1), **{key: value})
        with pytest.raises(AssertionError):
            ctx["lesson"]("after")
    assert marks == ["graded-60"]


@pytest.fixture
def pending(tmp_path, monkeypatch):
    """Generate a real retry ticket with one tiny prior snapshot held open by a fake indexer."""
    media, home = [tmp_path.resolve() / name for name in ("media", "run")]
    media.mkdir(mode=0o700)
    home.mkdir(mode=0o700)
    blank = home / "base/autograde-classroom.Ab12Cd"
    blank.mkdir(mode=0o700, parents=True)
    (blank.parent / "path").write_text(str(blank))
    monkeypatch.setattr(trial, "material", lambda _, edition: inputs(edition))

    def no_vm(*_args, **_kwargs):
        pytest.fail("cleanup and receipt replay must never prepare or boot a new VM")

    for action in ("prepare", "observe"):
        monkeypatch.setattr(trial.move, action, no_vm)
    monkeypatch.setattr(trial.move.boot.vm.base, "precheck", no_vm)
    monkeypatch.setattr(trial.verified_builds, "idle", lambda _path: None)
    failed = None

    def probe(path):
        if path == failed:
            raise trial.verified_builds.StillOpen()

    monkeypatch.setattr(trial.verified_builds, "wait_idle", probe)
    pins = {}
    for edition in trial.EDITIONS:
        scope = home / edition
        key = trial.retry_key(edition, blank)
        if edition == "standard":
            with pytest.raises(RuntimeError, match="simulated failure"):
                with trial.stable_run.attempt(scope, media, retry_key=key) as (failed, _):
                    (failed / "fixture").write_bytes(b"preserve until verified")
                    raise RuntimeError("simulated failure")
        blocked = pytest.raises(ValueError, match="이전 시험 사본") if edition == "standard" else nullcontext()
        with blocked, trial.stable_run.attempt(scope, media, retry_key=key) as (_, proof):
            proof.update(trial.verify(inputs(edition), edition, pair(edition)), temporary_file_bytes=29 << 30)
        pins[edition] = trial.record(scope, inputs(edition), edition, archived=False)
    assert trial.pending_work(home / "standard") == [failed]
    assert not trial.pending_work(home / "google")
    result = dict(passed=True, production_approved=False, release=trial.FIRST_CLASS, editions=pins, guests=4,
                  blank_logical_bytes=15 << 30, blank_disks_removed=True, trial_disks_removed=True,
                  source_data_transferred=False)
    (home / "result.json").write_bytes(trial.move.encode(result))
    monkeypatch.setattr(trial.verified_builds, "wait_idle", lambda _path: None)
    monkeypatch.setattr(trial.verified_builds, "_open_names", lambda _path: set())
    return media, home, failed


def test_busy_prior_copy_waits_for_release_then_only_retires_that_copy(pending, monkeypatch):
    media, home, failed = pending
    marker = (home / "result.json").read_bytes()
    monkeypatch.setattr(trial.verified_builds, "_open_names", lambda _path: {"fixture"})
    with pytest.raises(trial.verified_builds.StillOpen):
        trial.run(media, home, cleanup=True, wait=0)
    assert (failed / "fixture").exists()
    with pytest.raises(ValueError):
        trial.run(media, home, check=True)
    waits = []

    def released(delay):
        waits.append(delay)
        assert (failed / "fixture").exists()
        monkeypatch.setattr(trial.verified_builds, "_open_names", lambda _path: set())

    monkeypatch.setattr("time.sleep", released)
    trial.run(media, home, cleanup=True, wait=100)
    assert waits == [60] and not failed.exists()
    assert (home / "result.json").read_bytes() == marker
    trial.run(media, home, cleanup=True)
    home.chmod(0o500)
    try:
        trial.run(media, home, check=True)
    finally:
        home.chmod(0o700)


@pytest.mark.parametrize("tamper", ["prior", "ticket", "record", "edition", "extra", "blank", "alias"])
def test_cleanup_keeps_prior_data_on_mismatched_receipt_or_path(pending, tamper):
    media, home, failed = pending
    folder = failed.parent
    if tamper == "prior":
        (failed / "fixture").write_bytes(b"changed")
    elif tamper == "ticket":
        next(folder.glob("pending-*.json")).write_bytes(b"{}")
    elif tamper == "record":
        path = folder / "verified.json"
        path.write_bytes(path.read_bytes().replace(b'"current": 60', b'"current": 0'))
    elif tamper == "edition":
        path = home / "result.json"
        data = json.loads(path.read_bytes())
        data["editions"]["standard"] = data["editions"]["google"]
        path.write_bytes(trial.move.encode(data))
    elif tamper == "extra":
        (folder / "unrelated").write_bytes(b"keep")
    elif tamper == "blank":
        (Path((home / "base/path").read_text()) / "root.img").touch()
    else:
        link = failed
        failed = home / "saved"
        link.rename(failed)
        link.symlink_to(failed, target_is_directory=True)
    prior = (failed / "fixture").read_bytes()
    with pytest.raises(ValueError):
        trial.run(media, home, cleanup=True)
    assert (failed / "fixture").read_bytes() == prior
    assert list(folder.glob("pending-*.json"))


def test_first_pass_writes_result_before_busy_old_copy_then_retires_without_reboot(tmp_path, monkeypatch):
    media, home = (tmp_path.resolve() / name for name in ("media", "run"))
    media.mkdir(mode=0o700)
    home.mkdir(mode=0o700)
    blank = home / "base/autograde-classroom.Ab12Cd"
    blank.mkdir(mode=0o700, parents=True)
    (blank.parent / "path").write_text(str(blank))
    marker = trial.move.encode({})
    (home / "blank.json").write_bytes(marker)
    monkeypatch.setattr(trial, "material", lambda _, ed: inputs(ed))
    monkeypatch.setattr(trial.move.boot.vm.base, "precheck", lambda _: None)
    monkeypatch.setattr(trial.move, "inspect_blank", lambda _: (blank, {}))
    monkeypatch.setattr(trial, "scratch_bytes", lambda _: 29 << 30)
    monkeypatch.setattr(trial.field, "release_disks", lambda _base, _stamp: 15 << 30)
    retry = trial.retry_key("standard", blank)
    with pytest.raises(RuntimeError, match="first failure"):
        with trial.stable_run.attempt(home / "standard", media, retry_key=retry) as (old_work, _):
            (old_work / "tiny").write_bytes(b"unchanged")
            raise RuntimeError("first failure")

    calls = []
    def observe(_blank, scratch, _payload, step):
        edition = scratch.parent.name
        calls.append((edition, step))
        data = pair(edition)[step]
        return data, trial.decode(data, step), b"fixture"

    def busy(path):
        if path == old_work:
            raise trial.verified_builds.StillOpen()

    monkeypatch.setattr(trial.move, "observe", observe)
    monkeypatch.setattr(trial.verified_builds, "wait_idle", busy)
    monkeypatch.setattr(trial.verified_builds, "idle", busy)
    monkeypatch.setattr(trial.verified_builds, "_open_names", lambda p: {"tiny"} if p == old_work else set())
    with pytest.raises(trial.verified_builds.StillOpen, match="--cleanup"):
        trial.run(media, home, resume=digest(marker))
    assert (home / "result.json").exists()
    assert trial.pending_work(home / "standard") == [old_work]
    assert old_work.joinpath("tiny").read_bytes() == b"unchanged"
    monkeypatch.setattr(trial.verified_builds, "wait_idle", lambda _: None)
    monkeypatch.setattr(trial.verified_builds, "idle", lambda _: None)
    monkeypatch.setattr(trial.verified_builds, "_open_names", lambda _: set())
    trial.run(media, home, cleanup=True)
    trial.run(media, home, check=True)
    assert calls == [(edition, step) for edition in trial.EDITIONS for step in (0, 1)]
    assert not old_work.exists()


@pytest.mark.parametrize("change", ["ticket", "changed", "current", "inspection"])
def test_execute_never_defers_other_errors_during_pending_replay(pending, monkeypatch, change):
    media, home, failed = pending
    blank = Path((home / "base/path").read_text())
    monkeypatch.setattr(trial, "blank_identity", lambda _: (blank, {}))
    if change == "ticket":
        next(failed.parent.glob("pending-*.json")).write_bytes(b"{}")
    elif change == "changed":
        (failed / "fixture").write_bytes(b"edited")
    else:
        def reject(_):
            if change == "current":
                raise trial.verified_builds.StillOpen("현재 사본")
            raise ValueError("열린 파일 확인 불가")
        # A positive busy probe is handled by stable_run itself. Simulate
        # errors outside the allowed prior-copy diagnostic at context entry.
        monkeypatch.setattr(trial.stable_run, "attempt", lambda *a, **kw: reject(None))
    with pytest.raises(ValueError):
        trial.execute(home, media, "standard", check=False)
    assert failed.exists()
    assert list(failed.parent.glob("pending-*.json"))
