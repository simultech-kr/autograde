"""An operator must see an unprotected private review even with no new official submissions."""
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from autograde import backup_health, backup_rubric_health as live, deployment_backup, operations_live_view
from autograde.management_ses import load_json
from autograde.rubric_assessment import ConnectedRubricAssessment
from autograde.rubric_store import RubricStore
from test_backup_health import campus, observe  # noqa: F401


EXAMPLES = Path(__file__).resolve().parents[2] / "examples/rubric"
WHO = "private-sentinel"
ROOT_KEY = (12, 34)


@pytest.fixture
def ledger(tmp_path):
    store = RubricStore(tmp_path.resolve() / "rubric-catalog.sqlite3")
    store.initialize()
    return store


def marker(store):
    return dict(snapshot_id="synthetic", last_success_at="now",
                rubric_stamp=live.rubric_stamp(store.path.parent, ROOT_KEY, "synthetic", "now"))


def register(store):
    return store.register(load_json(EXAMPLES / "observer.rubric.json"), WHO)


def test_creation_registration_approval_import_and_catalog_removal(ledger):
    root = ledger.path.parent
    old = marker(ledger)
    assert live.changes(root, old, ROOT_KEY) == "same"
    row = register(ledger)
    assert live.changes(root, old, ROOT_KEY) == "changed"
    registered = marker(ledger)
    scope = row["course_key"], row["rubric_id"], row["version"]
    ledger.approve(*scope, expected_digest=row["digest"], actor=WHO)
    assert live.changes(root, registered, ROOT_KEY) == "changed"
    approved = marker(ledger)
    ledger.assess(*scope, profile=load_json(EXAMPLES / "hybrid.profile.json"),
                  evidence=load_json(EXAMPLES / "synthetic.evidence.json"), request_key="req", actor=WHO)
    assert live.changes(root, approved, ROOT_KEY) == "changed"
    saved = marker(ledger)
    assert WHO not in json.dumps(saved)
    assert live.changes(root, saved, ROOT_KEY) == "same"
    assert live.changes(root, saved, (12, 35)) == "unknown"
    assert live.changes(root, saved | {"snapshot_id": "different"}, ROOT_KEY) == "unknown"
    assert live.changes(root, {}, ROOT_KEY) == "unknown"
    ledger.path.unlink()
    assert live.changes(root, saved, ROOT_KEY) == "unknown"
    assert live.changes(root, {}, ROOT_KEY) is None
    assert not ledger.path.exists()


def test_separate_approval_and_web_assessment_even_when_main_db_is_unchanged(ledger):
    register(ledger)
    ConnectedRubricAssessment(ledger, None, None).initialize()
    root, registered = ledger.path.parent, marker(ledger)
    with ledger._connect() as db:
        db.execute("INSERT INTO rubric_web_approvals SELECT course_key,rubric_id,version,digest,?,registered_at "
                   "FROM rubric_versions", (WHO,))
    assert live.changes(root, registered, ROOT_KEY) == "changed"
    approved = marker(ledger)
    with ledger._connect() as db:
        db.execute("INSERT INTO rubric_web_assessments SELECT 'id',course_key,'submission',rubric_id,version,"
                   "'key','request-a','{}','{}',actor,approved_at FROM rubric_web_approvals")
    assert live.changes(root, approved, ROOT_KEY) == "changed"
    saved = marker(ledger)
    with ledger._connect() as db:
        db.execute("UPDATE rubric_web_assessments SET request_digest='request-b'")
    assert live.changes(root, saved, ROOT_KEY) == "changed"
    with ledger._connect() as db:
        db.execute("DROP TABLE rubric_web_approvals")
    assert live.changes(root, saved, ROOT_KEY) == "unknown"


def test_bounded_cache_compares_committed_wal_and_does_not_store_rows(ledger, monkeypatch):
    root = ledger.path.parent
    monitor = SimpleNamespace()
    with ledger._connect() as db:
        assert db.execute("PRAGMA journal_mode=WAL").fetchone()[0] == "wal"
        register(ledger)
        saved = marker(ledger)
        assert live.changes(root, saved, ROOT_KEY, monitor) == "same"
        assert all(text not in repr(monitor) for text in (WHO, "come2201", str(root)))
        with monkeypatch.context() as cache:
            cache.setattr(live, "_digest", lambda _: pytest.fail("no ledger change"))
            assert live.changes(root, saved, ROOT_KEY, monitor) == "same"
        db.execute("UPDATE rubric_versions SET approved_by=?, approved_at='today'", (WHO,))
        db.commit()
        assert live.changes(root, saved, ROOT_KEY, monitor) == "changed"
    monkeypatch.setattr(live, "MAX_ROWS", 0)
    assert live.changes(root, saved, ROOT_KEY) == "unknown"


def test_changed_during_read_never_cached(ledger, monkeypatch):
    root = ledger.path.parent
    monitor = SimpleNamespace(rubrics=None)
    saved = marker(ledger)
    original = live._digest

    def new_registration(path):
        fingerprint = original(path)
        register(ledger)
        return fingerprint

    monkeypatch.setattr(live, "_digest", new_registration)
    assert live.changes(root, saved, ROOT_KEY, monitor) == "unknown"
    assert monitor.rubrics is None


@pytest.mark.parametrize("suffix", ["", "-wal", "-journal", "-shm"])
def test_sidecar_or_catalog_alias_never_read(ledger, monkeypatch, suffix):
    path = ledger.path.with_name(ledger.path.name + suffix)
    saved = marker(ledger)
    if not suffix:
        path.rename(path.with_suffix(".old"))
    path.symlink_to("missing")
    monkeypatch.setattr(live, "_digest", lambda _: pytest.fail("unsafe database read"))
    assert live.changes(ledger.path.parent, saved, ROOT_KEY) == "unknown"


def test_real_backup_readiness_dashboard_and_rebackup(campus):
    paths = campus.paths
    deployment_backup.create_snapshot(paths, campus.output)
    assert "rubric_changes" not in observe(campus, "current")[0]
    store = RubricStore(paths.root / "rubric-catalog.sqlite3")
    store.initialize()
    register(store)
    backup, card = observe(campus, "rubric_changed")
    assert backup["rubric_changes"] == "changed"
    assert backup["submission_delta"]["status"] == "same"
    board = operations_live_view.overview(campus.ops.snapshot(force=True), personal=True)
    assert "루브릭" in card["summary"] and "새 백업" in card["actions"][0]
    assert any("루브릭" in alert["label"] for alert in board["alerts"])
    assert "루브릭" in dict(board["health"])["백업 안내"]
    assert len(board["health"]) in (10, 12)
    deployment_backup.create_snapshot(paths, campus.output)
    assert observe(campus, "current")[0]["rubric_changes"] == "same"
    saved = backup_health.read_marker(paths.root)
    assert WHO not in json.dumps(saved) and "come2201" not in json.dumps(saved)
    saved.pop("rubric_stamp")
    campus.marker.write_text(json.dumps(saved))
    backup, card = observe(campus, "rubric_unknown")
    assert backup["rubric_changes"] == "unknown" and "루브릭" in card["summary"]


def test_stamped_from_verified_copy_not_live_ledger(campus, monkeypatch):
    store = RubricStore(campus.paths.root / "rubric-catalog.sqlite3")
    store.initialize()
    original = live._inventory
    seen = []

    def track(data, *args):
        assert (data / "rubric-catalog.sqlite3").is_file()
        seen.append(data)
        return original(data, *args)

    with monkeypatch.context() as check:
        check.setattr(live, "_inventory", track)
        deployment_backup.create_snapshot(campus.paths, campus.output)
    assert len(seen) == 1 and seen[0] != campus.paths.root and seen[0].is_relative_to(campus.output)
    register(store)
    assert observe(campus, "rubric_changed")[0]["rubric_changes"] == "changed"
