"""Publication backup guidance must agree across the operator CLI and live board."""
import json

import pytest

from autograde import backup_health, deployment_backup, operations_cli, operations_live_view
from autograde.course_gradebook import CourseGradebook
from autograde.operations import OperationsService
from autograde.operations_readiness import ClassroomReadiness
from test_restore_students_publications import COURSE, STUDENT, _grades, portal  # noqa: F401


PRIVATE = "synthetic-private-operator-value"
PUBLICATIONS = "백업 이후 성적표·개인 자료·시험지·과제 마감"


def _redacted(paths, *payloads):
    text = json.dumps(payloads, ensure_ascii=False)
    for field in (PRIVATE, COURSE, json.dumps(STUDENT), "기말", "synthetic.xlsx", str(paths.root),
                  "snapshot_id", "publication_stamp", "values_json"):
        assert field not in text


def _preflight(paths, capsys, expected):
    # Keep this check independent of any installed container engine. The local
    # pilot profile always fails unrelated production requirements.
    config = paths.root.parent / "pilot.csv"
    config.write_text(
        "key,value\ncourse_key,come2201\ndata_root,data\npublic_base_url,http://127.0.0.1:18080\n"
        "listen,127.0.0.1\nport,18080\ngrading_runtime,pilot-local\n",
        encoding="utf-8",
    )
    code = operations_cli.main(["preflight", "--config", str(config)])
    captured = capsys.readouterr()
    response = json.loads(captured.out)
    assert code == 2 and not response["ok"] and not captured.err
    _redacted(paths, response)
    result = response["result"]
    if expected is None:
        assert "backup_publication_changes" not in result
    else:
        assert result["backup_publication_changes"] == expected
    fresh = expected in (None, "same")
    assert result["checks"]["backup_verified"] is fresh
    assert ("backup_verified" in result["blocking_checks"]) != fresh
    return result


def _panel(paths):
    report = OperationsService(paths, read_only_seats=True).snapshot(force=True)
    card = ClassroomReadiness()._backup(report)
    board = operations_live_view.overview(report, personal=True)
    panel = operations_live_view.health_panel(board)
    _redacted(paths, report["backup"], card, board, panel)
    assert len(board["health"]) in (10, 12)
    return card, board, panel


def test_preflight_withdrawal_missing_proof_and_recovery(portal, capsys):
    paths, state, _, backups = portal
    deployment_backup.create_snapshot(paths, backups)
    _preflight(paths, capsys, None)
    book = CourseGradebook(state)
    publication = _grades(book, 86)
    _preflight(paths, capsys, "changed")
    deployment_backup.create_snapshot(paths, backups)
    _preflight(paths, capsys, "same")
    card, board, panel = _panel(paths)
    assert card["state"] == "ok" and PUBLICATIONS + " · 변경 없음" in panel
    assert not any(item["key"] == "backup_attention" for item in board["alerts"])
    book.hide(COURSE, publication["draft_id"], publication["revision"])
    for comparison, label in (("changed", "변경 있음"), ("unknown", "비교 불가")):
        if comparison == "unknown":
            marker = backup_health.read_marker(paths.root)
            marker["publication_stamp"] = [PRIVATE, PRIVATE]
            (paths.root / ".operations/backup-status.json").write_text(json.dumps(marker))
        _preflight(paths, capsys, comparison)
        card, board, panel = _panel(paths)
        issue = backup_health.ISSUES["publication_" + comparison]
        assert card["state"] == "warning" and card["summary"] == issue[0]
        assert issue[1] in card["actions"] and issue[1] in panel
        assert PUBLICATIONS + " · " + label in card["details"]
        alert, = (item for item in board["alerts"] if item["key"] == "backup_attention")
        assert (alert["label"], alert["guidance"]) == issue
    deployment_backup.create_snapshot(paths, backups)
    _preflight(paths, capsys, "same")


@pytest.mark.parametrize("ide", ["same", "unknown"])
def test_multiple_warnings_keep_priority_without_hiding_publications(portal, monkeypatch, capsys, ide):
    paths, state, _, backups = portal
    deployment_backup.create_snapshot(paths, backups)
    _grades(CourseGradebook(state), 91)
    delta = dict(status="changed", receipts=7, results=5, published=2)
    monkeypatch.setattr(backup_health, "_submission_delta", lambda *_: delta)
    monkeypatch.setattr(backup_health, "rubric_changes", lambda *_: "changed")
    monkeypatch.setattr(backup_health, "ide_changes", lambda *_: dict(extensions="same", checkpoints=ide))
    result = _preflight(paths, capsys, "changed")
    assert result["backup_rubric_changes"] == "changed" and result["backup_ide_changes"]["checkpoints"] == ide
    assert result["backup_submission_delta"] == delta
    card, board, panel = _panel(paths)
    alert, = (item for item in board["alerts"] if item["key"] == "backup_attention")
    assert card["state"] == "warning" and card["summary"] == alert["label"]
    priority = "ide_unknown" if ide == "unknown" else "rubric_changed"
    assert card["actions"][0] == alert["guidance"] == backup_health.ISSUES[priority][1]
    assert PUBLICATIONS + " · 변경 있음" in alert["label"]
    for detail in (PUBLICATIONS + " · 변경 있음", "백업 이후 루브릭 기준·평가 · 변경 있음"):
        assert detail in card["details"] and detail in panel
    events = "접수 7건 · 채점 5건 · 공개 2건"
    assert events == dict(board["health"])["백업 이후 정식 제출 기록"]
    assert "백업 이후 정식 제출 기록 · " + events in card["details"]


@pytest.mark.parametrize("bad", [PRIVATE, {"private": PRIVATE}, [PRIVATE], None])
def test_untrusted_status_cannot_supply_operator_text(portal, bad):
    paths, _, _, backups = portal
    deployment_backup.create_snapshot(paths, backups)
    report = OperationsService(paths, read_only_seats=True).snapshot(force=True)
    report["backup"].update(coverage="publication_unknown", publication_changes=bad)
    report["alerts"].append("backup_attention")
    card = ClassroomReadiness()._backup(report)
    board = operations_live_view.overview(report, personal=True)
    _redacted(paths, card, board)
    assert PUBLICATIONS + " · 비교 불가" in card["details"]
    assert PUBLICATIONS + " · 비교 불가" in dict(board["health"])["백업 안내"]
