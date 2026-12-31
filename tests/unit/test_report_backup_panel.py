"""Cover one real portal save, a blocked recovery, re-backup and the operator's view."""
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from autograde import backup_health, deployment_backup as vault, operations_cli, operations_live_view
from autograde.operations_readiness import ClassroomReadiness
from autograde.backup_integrity import SnapshotCheckError
from autograde.operations import OperationsService
from autograde.platform_state import PlatformStateStore
from test_restore_lab_reports import (  # noqa: F401
    COURSE, RELEASE, _publish, classroom, configure, draft, lab, lab_reports, publish, room,
)

PRIVATE = 'student private draft 2097'
LABEL = '백업 이후 실습 보고서 양식·저장 이력'


def check(lab, service, expected):
    paths = lab.admin.paths
    result = service.snapshot(force=True)
    summary = result['backup']
    board = operations_live_view.overview(result, personal=True)
    card, = [card for card in result['readiness']['checks'] if card['id'] == 'backup']
    cfg = SimpleNamespace(values={'data_root':str(paths.root), 'grading_runtime':'pilot-local'})
    cli = operations_cli.preflight(cfg)
    assert cli['backup_report_changes'] == summary['report_changes'] == expected
    assert summary['submission_delta'] == dict(status='same', receipts=0, results=0, published=0)
    valid = expected == 'same'
    assert summary['coverage'] == ('current' if valid else 'report_' + expected)
    assert ('backup_attention' in result['alerts']) != valid
    assert ('backup_verified' in cli['blocking_checks']) != valid
    assert cli['checks']['backup_verified'] is valid
    assert card['state'] == ('ok' if valid else 'warning')
    if not valid:
        # Support reason codes are omitted until the first full operations check.
        assert service.readiness._backup(result)['reasons'] == ['report_' + expected]
        issue = backup_health.ISSUES['report_' + expected]
        assert card['summary'] == issue[0] and issue[1] in card['actions']
        alert, = [a for a in board['alerts'] if a['key'] == 'backup_attention']
        assert (alert['label'], alert['guidance']) == issue
    text = LABEL + ' · ' + {'same':'변경 없음','changed':'변경 있음','unknown':'비교 불가'}[expected]
    assert text in card['details'] and text in dict(board['health'])['백업 안내']
    public = json.dumps([summary,card,board,cli,service.diagnostics()],ensure_ascii=False)
    marker = backup_health.read_marker(paths.root)
    for secret in (PRIVATE, '990001', RELEASE, 'report_stamp', marker['snapshot_id'],
                   str(paths.root), 'private marker', 'content_id', 'commit_id'):
        assert secret not in public
    with lab.admin.state._connection() as db:
        for saved in db.execute('SELECT scope,commit_id,content_id FROM lab_report_revisions'):
            assert all(value not in public and value not in json.dumps(marker) for value in saved)


@pytest.mark.parametrize("operation", ["draft","revision","disable","change"])
def test_backup_first_change_and_restore_gate(lab,operation):
    paths = lab.admin.paths
    if operation == 'revision':
        draft(lab, 'prior note')
    first = lab.backup()
    service = OperationsService(paths, read_only_seats=True)
    check(lab, service, 'same')
    if operation in ('draft','revision'):
        latest = draft(lab, PRIVATE)
    else:
        configure(lab, enabled=operation!='disable',title='new template')
    check(lab, service, 'changed')
    # A repeated read or idempotent save must not reset the warning.
    if operation in ('draft','revision'):
        assert draft(lab, PRIVATE)['commit'] == latest['commit']
        check(lab, service, 'changed')
    current = lab.backup()
    check(lab, service, 'same')
    reference = paths.root.rename(paths.root.with_name("reference"))
    with pytest.raises(SnapshotCheckError) as error:
        vault.rehearse_restore(first["archive"],sha256=first["sha256"],compare_data_root=reference)
    assert error.value.code == "report_history_mismatch"
    opts = dict(sha256=current['sha256'],compare_data_root=reference)
    proof = vault.rehearse_restore(current['archive'],**opts)
    restored = vault.restore_snapshot(current['archive'],paths.root,**opts)
    for record in (proof,restored):
        assert record['checks']['report_history_compared'] is True
        assert record['checks']['report_revisions'] == dict(draft=1,revision=2).get(operation,0)
    state = PlatformStateStore(paths.database)
    assert lab_reports.setting(state,COURSE,RELEASE)['enabled'] == (operation!='disable')
    if operation in ('draft','revision'):
        with state._connection() as db:
            student = db.execute("SELECT student_id FROM lab_report_revisions LIMIT 1").fetchone()[0]
        document = lab_reports.inspect_report(state,COURSE,RELEASE,student,latest['commit'])
        assert document['blocks'] == latest['blocks']
    assert service.snapshot(force=True)['backup']['coverage'] == 'restored'
    lab.backup()
    check(lab, service, 'same')


def test_lost_legacy_or_changed_marker_is_not_green(lab):
    paths = lab.admin.paths
    draft(lab,PRIVATE)
    lab.backup()
    service = OperationsService(paths)
    marker = backup_health.read_marker(paths.root)
    check(lab,service,'same')
    for bad in (None,[PRIVATE, PRIVATE],'unavailable'):
        if bad is not None:
            marker['report_stamp'] = bad
        else:
            del marker['report_stamp']
        (paths.root / '.operations/backup-status.json').write_text(json.dumps(marker))
        check(lab,service,'unknown')


def test_only_stage_is_used_and_no_receipt_needed(lab,monkeypatch):
    paths = lab.admin.paths
    captured = []
    original = vault.report_stamp

    def observe(db,*args):
        path = Path(db.execute("PRAGMA database_list").fetchone()[2])
        assert path != paths.database and path.is_relative_to(paths.root.parent / 'vault')
        assert db.execute("SELECT count(*) FROM lab_report_revisions").fetchone()[0] == 0
        captured.append(path)
        return original(db,*args)

    monkeypatch.setattr(vault,'report_stamp',observe)
    lab.backup()
    assert len(captured) == 1 and not captured[0].exists()
    draft(lab,PRIVATE)
    check(lab,OperationsService(paths),'changed')


@pytest.mark.parametrize('other',['ide_unknown','publication_changed','rubric_changed'])
def test_combined_problems_keep_the_primary_alert_and_explain_reports(lab,monkeypatch,other):
    paths = lab.admin.paths
    lab.backup()
    draft(lab,PRIVATE)
    name, code = other.split('_')
    monkeypatch.setattr(backup_health,name+'_changes',
                        lambda *a,**kw: {'checkpoints':code,'extensions':'same'} if name=='ide' else code)
    result = OperationsService(paths).snapshot(force=True)
    assert result['backup']['coverage'] == other
    card, = [card for card in result['readiness']['checks'] if card['id']=='backup']
    detail = LABEL+' · 변경 있음'
    assert detail in card['details'] and detail in card['summary']
    assert ClassroomReadiness()._backup(result)['reasons'] == [other]
    board = operations_live_view.overview(result,personal=True)
    assert detail in dict(board['health'])['백업 안내']
    alert, = [a for a in board['alerts'] if a['key']=='backup_attention']
    assert detail in alert['label']
