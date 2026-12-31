"""Negative checks for the .61 operator, without starting the application."""
from contextlib import closing
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import sqlite3
import tarfile
from types import SimpleNamespace
from zipfile import ZipFile

import pytest

from scripts import build_server_operations as build
from scripts.portal_setup import ide_recovery as recovery, operations as ops
from scripts.portal_update import ide_release as spec


SID = "20261226T231510Z-012345abcdef"
RELEASE = "classroom-" + spec.MANIFESTS["standard"][:16]
PERSON = "synthetic-private-student"


def write_db(path, query, params=()):
    with closing(sqlite3.connect(path)) as db, db:
        db.execute(query, params)


@pytest.fixture
def scenario(tmp_path):
    where = tmp_path.resolve()
    root = where / "server"
    reference = where / "prior"
    for directory in (root, root / "data", root / "run", reference):
        directory.mkdir(mode=0o700)
    db = reference / "state.sqlite3"
    write_db(db, "CREATE TABLE student_accounts(student_key,student_id,active,verified)")
    write_db(db, "INSERT INTO student_accounts VALUES(?,1,1,1)", (PERSON,))
    write_db(db, "CREATE TABLE student_course_registrations(request_id,student_key,course_key,status)")
    write_db(db, "INSERT INTO student_course_registrations VALUES('A',?,'C','pending')", (PERSON,))
    archive = where / ("autograde-backup-" + SID + ".tar.gz")
    manifest = dict(schema="autograde-backup-v1", source_root=str(root / "data"),
                    snapshot_id=SID, release_id=RELEASE)
    with tarfile.open(archive, "w:gz") as package:
        entry = tarfile.TarInfo("manifest.json")
        payload = json.dumps(manifest).encode()
        entry.size = len(payload)
        package.addfile(entry, BytesIO(payload))
        package.add(db, "data/state.sqlite3")
    archive.chmod(0o600)
    request = SimpleNamespace(action="restore", archive=archive, sha256=sha256(archive.read_bytes()).hexdigest(),
                              compare_data_root=reference, confirm=SID, profile=where, kits=where)
    return SimpleNamespace(root=root, request=request, db=db, calls=[])


def reply(command):
    if command == "status":
        return dict(running=False)
    checks = {k: True for k in (*ops.HISTORY, "external_digest_checked", "checkpoint_history_compared",
                                "extension_history_compared")}
    checks.update({key: 3 for key in recovery.CORE_COUNTS})
    checks.update(closure_history_source="installation", learning_checkpoints=2,
                  ide_extensions_published=1, ide_extension_releases=2, private=PERSON)
    common = dict(checks=checks, snapshot_id=SID, access_review_required=False, private=PERSON)
    if command == "rehearse":
        rows = {key: dict(backup=n, reference=n, missing=0, extra=0, changed=0)
                for key, n in (("receipts", 3), ("results", 2), ("published", 1))}
        return dict(common, restored=False, services_started=False, offline_checks_passed=True,
                    submission_comparison=rows)
    assert command == "restore"
    return dict(common, restored=True, started=False, release_id=RELEASE, restored_course_count=1)


def run(case, modify=None):
    def execute(command, *_):
        case.calls.append(command)
        result = reply(command)
        if modify:
            modify(command, result)
        return {"ok": True, "result": result}

    return recovery.recover(ops.recover, case.root, RELEASE, case.request, execute)


@pytest.mark.parametrize("action", ["rehearse", "restore"])
def test_counts_only(scenario, capsys, action):
    scenario.request.action = action
    result = run(scenario)
    recovery.display(result)
    text = capsys.readouterr().out
    assert "저장본 2개" in text and "공식 접수 3건 · 채점 2건 · 공개 1건" in text
    assert result["official"] == dict(receipts=3, results=2, published=1)
    assert result["roster_counts"]["student_course_registrations"] == 1
    assert result["roster_counts"]["student_accounts"] == 1 and result["roster_compared"]
    assert result["started"] is False and result["restored"] is (action == "restore")
    assert PERSON not in json.dumps(result) + text


@pytest.mark.parametrize("query", [
    "INSERT INTO student_accounts VALUES('new',2,1,1)",
    "UPDATE student_accounts SET verified=0",
    "DELETE FROM student_accounts",
    "UPDATE student_course_registrations SET status='approved'",
    "DELETE FROM student_course_registrations",
])
def test_roster_change_blocks_before_restore(scenario, query):
    write_db(scenario.db, query)
    with pytest.raises(recovery.Incomplete, match="^roster_changed$"):
        run(scenario)
    assert scenario.calls == ["status", "rehearse"]


@pytest.mark.parametrize("suffix", ["-journal", "-wal", "link"])
def test_unsettled_database_is_never_a_baseline(scenario, suffix):
    sidecar = scenario.db.with_name(scenario.db.name + ("-wal" if suffix == "link" else suffix))
    if suffix == "link":
        sidecar.symlink_to(scenario.db.parent / "absent")
    else:
        sidecar.write_bytes(b"pending")
    with pytest.raises(recovery.Incomplete, match="^roster_unavailable$"):
        run(scenario)
    assert scenario.calls == ["status"]


def test_even_a_byte_identical_replacement_requires_a_new_rehearsal(scenario):
    def change(command, _):
        if scenario.calls == ["status", "rehearse", "status"]:
            replacement = scenario.db.with_suffix(".new")
            replacement.write_bytes(scenario.db.read_bytes())
            replacement.replace(scenario.db)

    with pytest.raises(recovery.Incomplete, match="^roster_changed$"):
        run(scenario, change)
    assert "restore" not in scenario.calls


@pytest.mark.parametrize("key,value", [
    ("learning_checkpoints", False), ("learning_checkpoints", -1), ("learning_checkpoints", 2**53),
    ("ide_extensions_published", 3), ("ide_extension_releases", None), ("ide_extensions_published", 1.0),
    ("checkpoint_history_compared", False), ("extension_history_compared", 1),
    ("closure_history_source", "archive"), ("submission_receipts", "3"), ("report_templates", 0),
    ("report_revisions", 1), ("report_history_compared", True),
])
def test_partial_history_never_treated_as_zero(scenario, key, value):
    def mutate(command, result):
        if command == "rehearse":
            if value is None:
                del result["checks"][key]
            else:
                result["checks"][key] = value

    with pytest.raises(recovery.Incomplete):
        run(scenario, mutate)
    assert "restore" not in scenario.calls


@pytest.mark.parametrize("key", ["missing", "changed", "extra", "reference", "backup"])
def test_official_comparison_must_be_complete(scenario, key):
    def difference(command, result):
        if command == "rehearse":
            result["submission_comparison"]["results"][key] = 1

    with pytest.raises(recovery.Incomplete, match="^history$"):
        run(scenario, difference)
    assert "restore" not in scenario.calls


def test_report_history_is_optional_but_must_be_consistent(scenario):
    def mismatch(command, result):
        if command != "status":
            result["checks"].update(report_history_compared=True, report_templates=2,
                                    report_revisions=3 if command == "rehearse" else 4)

    with pytest.raises(recovery.Incomplete, match="^result_changed$"):
        run(scenario, mismatch)
    assert scenario.calls[-1] == "restore"


def test_generated_operator_maps_private_data_failure_to_safe_code(scenario, monkeypatch):
    # Use the embedded operation source. No installed server or deletion required.
    data = build.tool(61)
    assert sha256(data).hexdigest() == spec.OPERATIONS_PIN
    namespace = {"__name__": "scripts.portal_setup.operations", "__package__": "scripts.portal_setup"}
    with ZipFile(BytesIO(data)) as pack:
        source = pack.read("scripts/portal_setup/operations.py")
        assert pack.read("scripts/portal_setup/ide_recovery.py") == Path(recovery.__file__).read_bytes()
    exec(compile(source, "operator.py", "exec"), namespace)
    namespace["_inspect"] = lambda *_: (scenario.root, {}, RELEASE)
    namespace["_execute"] = lambda root, env, cmd, *args: dict(ok=True, result=reply(cmd))
    monkeypatch.setattr(namespace["driver"], "environment", lambda *_: {})
    write_db(scenario.db, "DELETE FROM student_accounts")
    with pytest.raises(namespace["Problem"]) as failure:
        namespace["operate"](scenario.request, {})
    assert failure.value.code == "roster_changed"
    assert str(failure.value) == recovery.HINTS["roster_changed"]
    assert PERSON not in str(failure.value)
