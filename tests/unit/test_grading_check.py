"""Exercise the packaged command with real release metadata, WAL and grading transitions."""
from datetime import timedelta
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
from zipfile import ZipFile

import pytest

if os.name != "posix":
    pytest.skip("Requires an installation owner on macOS or Ubuntu", allow_module_level=True)

from autograde.platform_bundle_worker import GRADING_BUDGET_MESSAGE
from autograde.platform_grader import InfrastructureGradingError
from autograde.platform_state import PlatformStateStore, ResultPolicy
from scripts import build_grading_check as kit
from scripts.grading_check import cli, snapshot
from scripts.portal_installer.prepare import verified_server
from scripts.portal_update import classwork_release as released
from test_grading_recovery import active_course, interrupt, retry_interrupted
from test_platform_bundle_worker import COURSE, NOW, RUNNER_IMAGE


SID = "bsub_gradingSyntheticNotForReport"
SECRET = "NeverCopyThisPrivateValue"
MEDIA = Path(os.environ.get("AUTOGRADE_SOURCE_TEST_KITS") or
             os.environ.get("AUTOGRADE_ASSISTED_MEDIA") or kit.ROOT.parent / "output")


@pytest.fixture(scope="module")
def sources():
    if not MEDIA.exists() and not os.environ.get("AUTOGRADE_SOURCE_TEST_KITS"):
        pytest.skip("Supply both archived review ZIPs")
    examples = {}
    for (edition, n), pin in released.INSTALLERS.items():
        name = released.COMMITS[n][:12]
        path = MEDIA / ("Autograde-Portal-Review-" + name) / "candidate/portal"
        raw = (path / f"Autograde-Portal-{edition}.zip").read_bytes()
        assert sha256(raw).hexdigest() == pin
        with ZipFile(BytesIO(raw)) as archive:
            digest = sha256(archive.read(edition + ".tar.gz")).hexdigest()
        files = verified_server(BytesIO(raw), edition, digest)
        selected = ["source/.autograde-source-manifest.json"]
        selected.extend("source/src/autograde/" + name + ".py" for name in cli.installation._MODULES)
        examples[edition, n] = {key: files[key] for key in selected}
    return examples


def _put(path, data):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    path.write_bytes(data)
    path.chmod(0o600)


@pytest.fixture
def room(tmp_path, sources, monkeypatch, request):
    edition, n, platform = getattr(request, "param", ("standard", 2, "macos"))
    tmp = tmp_path.resolve()
    tmp.chmod(0o700)
    root = tmp / "설치 " / SECRET
    root.mkdir(mode=0o700, parents=True)
    for folder in ("run", "logs", "data", "source", "source/src", "source/src/autograde"):
        (root / folder).mkdir(mode=0o700)
    files = sources[edition, n]
    for key, body in files.items():
        _put(root / key, body)
    manifest = json.loads(files["source/.autograde-source-manifest.json"])
    stamp = sha256(json.dumps(manifest, sort_keys=True).encode()).hexdigest()
    record = dict(status="installed", source_manifest=manifest, release_id="campus-" + stamp[:16])
    profile = dict(schema="autograde.deployment.v1", deployment="institution", platform=platform,
                   installation_id="campus", install_dir=str(root), runner_image=RUNNER_IMAGE,
                   http_server="uvicorn-asgi", instructor_assignment_languages="python")
    _put(root / "installation.json", json.dumps(record).encode())
    _put(root / "deployment.json", json.dumps(profile).encode())
    _put(root / "pilot.csv", ("key,value\ndata_root,data\nhttp_server,uvicorn-asgi\n"
                              "instructor_assignment_languages,python\ngrading_runtime,docker\n"
                              f"instructor_runner_image,{RUNNER_IMAGE}\n").encode())
    # The original unit fixture uses bundle_sub_01. Exercise the real bsub_ event writer.
    create = PlatformStateStore.create_accepted_bundle_submission
    def first(store, **kw):
        assert kw.pop("submission_id") == "bundle_sub_01"
        return create(store, **kw, submission_id=SID)
    with monkeypatch.context() as scoped:
        scoped.setattr(PlatformStateStore, "create_accepted_bundle_submission", first)
        h = active_course(root / "data", result_policy=ResultPolicy.IMMEDIATE)
    h.submission_id = SID
    tool = tmp / kit.PROGRAM
    _put(tool, kit.program())
    return root, h, tool


def invoke(room, *args, stdin="", code=0):
    root, h, tool = room
    response = subprocess.run([sys.executable, "-ISB", tool, "--root", root, *args], input=stdin.encode(),
                              capture_output=True, timeout=12, cwd=tool.parent, env={"PATH": os.defpath})
    output = (response.stdout + response.stderr).decode()
    assert all(s not in output for s in (SECRET, SID, COURSE, str(root), "s001", "bundle_rcp_01", RUNNER_IMAGE))
    assert response.returncode == code, output[:250]
    return json.loads(response.stdout) if "--json" in args and response.stdout else output


def fail_sandbox(room, capsys, reason):
    root, h, _ = room
    h.grader.error = InfrastructureGradingError(reason, SECRET)
    assert h.processor.process(SID).state == "infra_failed"
    emitted = capsys.readouterr().err
    assert SID in emitted and SECRET not in emitted
    log = root / "logs/portal.log"
    _put(log, (SECRET + "\n" + emitted).encode())
    return h.state.get_bundle_submission(SID)


@pytest.mark.parametrize("room", [
    (edition, n, platform) for edition, n in released.INSTALLERS for platform in ("ubuntu", "macos")], indirect=True)
def test_verified_metadata_queued_interrupted_retried_published(room):
    root, h, _ = room
    manifest = json.loads((root / "installation.json").read_bytes())["source_manifest"]
    pin = sha256(json.dumps(manifest, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    edition, n = released.RELEASES[pin]
    initial = invoke(room, "--json")
    assert (initial["release"], initial["edition"]) == (released.COMMITS[n][:12], edition)
    assert initial["scope"] == "institution" and initial["counts"]["waiting"] == 1
    assert initial["status"] == "clear" and not initial["production_approved"]
    receipt = h.state.get_bundle_receipt(SID)
    for step in ("queued", "running"):
        h.state.transition_bundle_submission(SID, step)
    assert invoke(room, "--json", "--course", COURSE)["counts"]["running"] == 1
    attempt = interrupt(h)
    row = invoke(room, "--json", "--receipt-stdin", "--course", COURSE, stdin=SID, code=1)
    assert row["status"] == "interrupted" and row["log"] == "not_needed" and row["scope"] == "receipt"
    assert row["counts"]["worker_interrupted"] == row["counts"]["latest"] == 1
    assert not any(row["events"].values())
    retry_interrupted(h.state, **attempt)
    assert invoke(room, "--json")["counts"]["waiting"] == 1
    assert h.processor.process(SID).state == "published"
    assert invoke(room, "--json", "--receipt-stdin", stdin=SID + "\n")["counts"]["published"] == 1
    assert invoke(room, "--json")["counts"]["published"] == 0
    assert h.state.get_bundle_receipt(SID) == receipt


@pytest.mark.parametrize("reason,event", [
    ("sandbox_create_failed", "sandbox_create_failed"),
    ("fixed_stdio_execution_failed", "fixed_stdio_execution_failed"),
    ("fixed_stdio_toolchain_unavailable", "fixed_stdio_toolchain_unavailable"),
    ("fixed_stdio_input_permissions", "fixed_stdio_input_permissions"),
    ("unknown-private-worker-error", "sandbox_execution_failed"),
    ("fixed_stdio_budget_exhausted", None)])
def test_actual_worker_evidence_not_reused_for_a_later_attempt(room, capsys, reason, event):
    root, h, _ = room
    failed = fail_sandbox(room, capsys, reason)
    row = invoke(room, "--course", COURSE, "--json", code=1)
    assert row["scope"] == "course" and row["counts"]["sandbox_execution_failed"] == 1
    if event:
        assert row["events"][event] == 1 and row["log"] == "complete"
    else:
        assert failed.failure_message == GRADING_BUDGET_MESSAGE == snapshot.BUDGET
        assert row["counts"]["budget_exhausted"] == 1 and row["log"] == "not_needed"
    retry_interrupted(h.state, course_key=COURSE, submission_id=SID, failure_at=failed.updated_at, actor_id="teacher")
    h.grader.error = InfrastructureGradingError("sandbox_cleanup_failed", SECRET)
    h.processor.process(SID)
    row = invoke(room, "--receipt-stdin", "--json", stdin=SID, code=1)
    assert row["log"] == "not_needed" and row["counts"]["repeated"] == 1
    assert not any(row["events"].values())


@pytest.mark.parametrize("issue,expected", [
    ("missing", "database"), ("schema", "schema"), ("marker", "busy"),
    ("swapped", "installation"), ("release", "release"), ("pilot", "installation"),
    ("source", "release"), ("hardlink", "database"), ("aliased", "installation"), ("role", "installation"),
    ("permissions", "database"), ("corrupt", "database")])
def test_refuses_unverified_assemblies_without_leaking_or_creating_a_new_db(room, issue, expected):
    root, h, _ = room
    db = h.state.database
    if issue == "missing":
        db.rename(root / "former")
    elif issue == "schema":
        with h.state._write() as conn:
            conn.execute("DELETE FROM platform_schema_migrations WHERE version=29")
    elif issue == "marker":
        _put(root / "run/upgrade.json", b"{}")
    elif issue == "swapped":
        config = json.loads((root / "deployment.json").read_bytes())
        config["install_dir"] = str(root.parent)
        _put(root / "deployment.json", json.dumps(config).encode())
    elif issue == "release":
        info = json.loads((root / "installation.json").read_bytes())
        info["release_id"] = "invalid"
        _put(root / "installation.json", json.dumps(info).encode())
    elif issue == "pilot":
        _put(root / "pilot.csv", b"key,value\ndata_root,other\n")
    elif issue == "source":
        _put(root / "source/src/autograde/platform_bundle_worker.py", SECRET.encode())
    elif issue == "hardlink":
        os.link(db, root / "duplicate")
    elif issue == "aliased":
        alias = root.parent / "link"
        alias.symlink_to(root)
        room = (alias, *room[1:])
    elif issue == "role":
        root.chmod(0o755)
    elif issue == "permissions":
        db.chmod(0o666)
    else:
        db.write_bytes(b"corrupt")
    row = invoke(room, "--json", code=2)
    assert row == dict(error=expected, production_approved=False, status="unavailable")
    if issue == "missing":
        assert not db.exists()


def test_scope_and_receipt_entry_never_disclose_a_student(room):
    for raw in ("", SECRET, SID + "x"*160, 'bsub_@x', "bsub_x/../", "bsub_한글"):
        assert invoke(room, "--json", "--receipt-stdin", stdin=raw, code=2)["error"] == "arguments"
    for args in (("--course", "absent"), ("--receipt-stdin",)):
        row = invoke(room, "--json", *args, stdin="bsub_absent\n", code=2)
        assert row["error"] == "not_found"
    for args in (("--course", COURSE, "--course", "another"), ("--receipt", SID),
                 ("--json", "--json"), ("--save", SECRET, "--html"), ("--badkey", SECRET)):
        assert "선택 항목" in invoke(room, *args, code=2)
    raw = invoke(room, "--html")
    assert "채점 대기" in raw and "설치 " + SECRET not in raw


@pytest.mark.parametrize("flag", ["inactive", "missing", "modified"])
def test_inconsistent_receipt_never_recommends_an_automatic_retry(room, flag):
    _, h, _ = room
    for state in ("queued", "running"):
        h.state.transition_bundle_submission(SID, state)
    interrupt(h)
    change = {"inactive": "UPDATE bundle_assignment_releases SET active=0",
              "missing": "DELETE FROM bundle_submission_receipts",
              "modified": "UPDATE bundle_submission_requests SET source_digest='wrong'"}[flag]
    with h.state._write() as db:
        db.execute(change)
    counts = invoke(room, "--json", code=1)["counts"]
    assert counts["blocked"] == 1 and not counts["latest"] and not counts["older"]


def test_old_interruption_and_newer_published_work_are_separate(room):
    _, h, _ = room
    for state in ("queued", "running"):
        h.state.transition_bundle_submission(SID, state)
    interrupt(h)
    h.state.create_accepted_bundle_submission(
        submission_id="bsub_newer", receipt_id="brcp_updated", access_token_hash=h.token, course_key=COURSE,
        assignment_id="bundle_asn_01", idempotency_key="distinct-receipt", request_hash="0"*64,
        source_path="/test/second", source_digest="e"*64, source_size_bytes=1500,
        at=NOW + timedelta(minutes=2))
    for state in ("queued", "running"):
        h.state.transition_bundle_submission("bsub_newer", state)
    h.state.record_bundle_graded_result("bsub_newer", result_id="unpublic", score=5, max_score=10, rubric={},
                                        diagnostics=[], at=NOW + timedelta(minutes=3))
    row = invoke(room, "--json", "--receipt-stdin", stdin="bsub_newer")
    assert row["counts"]["graded"] == 1 and not row["counts"]["published"]
    counts = invoke(room, "--json", code=1)["counts"]
    assert counts["older"] == 1 and not counts["latest"] and not counts["graded"]


def test_live_wal_is_observed_and_a_retry_during_log_read_requires_a_new_check(room, capsys, monkeypatch):
    root, h, _ = room
    with sqlite3.connect(h.state.database) as connection:
        assert connection.execute("PRAGMA journal_mode=WAL").fetchone() == ("wal",)
        failed = fail_sandbox(room, capsys, "sandbox_create_failed")
        assert h.state.database.with_name("state.sqlite3-wal").exists()
        assert invoke(room, "--json", code=1)["events"]["sandbox_create_failed"] == 1
        def recover(*args):
            retry_interrupted(h.state, course_key=COURSE, submission_id=SID, failure_at=failed.updated_at,
                              actor_id="teacher")
            return "unavailable", {}
        monkeypatch.setattr(cli.events, "hints", recover)
        with pytest.raises(snapshot.Failure, match="changed"):
            cli.check(root)
    connection.close()


def test_read_limit_and_submission_integrity(room, monkeypatch):
    root, h, _ = room
    with monkeypatch.context() as scoped:
        scoped.setattr(snapshot, "LIMIT", 0)
        with pytest.raises(snapshot.Failure, match="limit"):
            cli.check(root)
    h.processor.process(SID)
    with h.state._write() as db:
        db.execute("UPDATE bundle_submission_requests SET source_digest='different'")
    assert invoke(room, "--receipt-stdin", "--json", stdin=SID, code=2)["error"] == "mismatch"


def test_offline_report_only_created_on_request_and_never_overwritten(room, capsys):
    root, _, tool = room
    fail_sandbox(room, capsys, "fixed_stdio_execution_failed")
    target = tool.parent / "진단.html"
    assert "새 HTML" in invoke(room, "--save", target, code=1)
    raw = target.read_bytes()
    assert b"default-src 'none'" in raw and target.stat().st_mode & 0o777 == 0o600
    assert "채점 중단 1건".encode() in raw
    assert not any(k.encode() in raw for k in (SECRET, SID, COURSE, str(root)))
    link = tool.parent / "alias.html"
    link.symlink_to(target)
    for output in (target, link, root / "logs/report.html", tool.parent / "report.txt"):
        assert "폴더" in invoke(room, "--save", output, code=2)
    assert target.read_bytes() == raw


def test_missing_receipt_failure_requires_record_review(room):
    _, h, _ = room
    with h.state._write() as db:
        db.execute("DELETE FROM bundle_submission_receipts")
        db.execute("UPDATE bundle_submission_requests SET state='infra_failed', "
                   "failure_code='submission_receipt_missing'")
    for args in ((), ("--course", COURSE), ("--receipt-stdin",)):
        assert invoke(room, "--json", *args, code=2, stdin=SID)["error"] == "mismatch"
    assert "원본과 백업" in invoke(room, code=2)


def test_other_infra_failure_does_not_qualify_for_retry(room):
    _, h, _ = room
    h.builder.error = FileNotFoundError(SECRET)
    h.processor.process(SID)
    row = invoke(room, "--json", code=1)
    assert row["status"] == "review" and row["counts"]["other_failures"] == 1
    assert not sum(row["events"].values())


def test_delivery_is_reproducible_and_refuses_to_replace_a_release(tmp_path):
    path = tmp_path.resolve() / (kit.NAME + ".zip")
    first = kit.build(path)
    assert first == kit.build(path, check=True)
    assert sha256(path.read_bytes()).hexdigest() == first["archive_sha256"]
    with ZipFile(path) as z:
        assert sorted(z.namelist()) == sorted(f"{kit.NAME}/{f}" for f in ("START.txt", "SHA256SUMS", kit.PROGRAM))
        assert z.read(kit.NAME + "/" + kit.PROGRAM) == kit.program()
    path.write_bytes(b"changed")
    for check in (True, False):
        with pytest.raises(ValueError):
            kit.build(path, check=check)
    assert path.read_bytes() == b"changed"
