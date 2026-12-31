"""Exercise both projections of the same synthetic backup observation, without I/O."""
from datetime import datetime, timezone
import json

import pytest

from autograde import operations_live_view as live, operations_readiness_view as cards
from autograde.backup_health import ISSUES
from autograde.operations_readiness import ClassroomReadiness


NOW = datetime(2026, 10, 31, tzinfo=timezone.utc)
WORK = '백업 이후 IDE 작업 저장본'
ADDONS = '백업 이후 IDE 확장 등록·승인·철회'
SUBMITTED = '백업 이후 정식 제출 기록'
ZERO = '접수 0건 · 채점 0건 · 공개 0건'


def _report(coverage, **changes):
    backup = dict(status='verified', coverage=coverage, age_seconds=0, last_success_at=NOW.isoformat(),
                  submission_delta=dict(status='same', receipts=0, results=0, published=0))
    if changes:
        backup['ide_changes'] = changes
    return dict(backup=backup, alerts=[] if coverage == 'current' else ['backup_attention'],
                observed_at=NOW.isoformat(), workers=dict(registered=2, healthy=2), database='readable',
                grading=dict(queued=0, running=0), runtime='not-configured', storage=None)


def _views(report):
    board = live.overview(report, personal=True)
    result = ClassroomReadiness(now=lambda: NOW).snapshot(report)
    card = next(item for item in result['checks'] if item['id'] == 'backup')
    return board, card


@pytest.mark.parametrize('coverage,work,addons,work_label,addon_label', [
    ('ide_changed', 'changed', 'same', '변경 있음', '변경 없음'),
    ('ide_changed', 'same', 'changed', '변경 없음', '변경 있음'),
    ('ide_changed', 'changed', 'changed', '변경 있음', '변경 있음'),
    ('ide_unknown', 'unknown', 'same', '비교 불가', '변경 없음'),
    ('ide_unknown', 'same', 'unknown', '변경 없음', '비교 불가'),
    ('ide_unknown', 'changed', 'unknown', '변경 있음', '비교 불가'),
])
def test_ide_attention_survives_zero_official_submissions(coverage, work, addons, work_label, addon_label):
    report = _report(coverage, checkpoints=work, extensions=addons)
    board, card = _views(report)
    rows = dict(board['health'])
    assert rows['최근 백업 시도'] == ('검증 성공 · 이후 변경 있음' if coverage == 'ide_changed' else '검증 성공 · 이후 변경 미확인')
    assert card['state'] == 'warning'
    assert rows[SUBMITTED] == ZERO and ZERO in ' '.join(card['details'])
    assert rows['백업 안내'] == ISSUES[coverage][1] == card['actions'][0]
    alert, = board['alerts']
    assert alert['label'] == card['summary'] and alert['guidance'] == rows['백업 안내']
    for title, label in ((WORK, work_label), (ADDONS, addon_label)):
        assert rows[title] == label
        assert f'{title} · {label}' in card['details']
        if label != '변경 없음':
            assert title.removeprefix('백업 이후 ') + ' ' + label in card['summary']

    report['backup']['submission_delta'].update(status='changed', published=2)
    changed, updated = _views(report)
    assert dict(changed['health'])[SUBMITTED] == '접수 0건 · 채점 0건 · 공개 2건'
    assert '공개 2건' in ' '.join(updated['details']) and updated['state'] == 'warning'


def test_backup_rows_stay_in_place_on_refresh_and_old_records_do_not_trigger_ide_warnings():
    legacy = _report('current')
    board, card = _views(legacy)
    assert card['state'] == 'ok' and not board['alerts']
    assert all(dict(board['health'])[key] == '미확인' for key in (WORK, ADDONS))
    assert len(board['health']) == 10
    labels = [label for label, _ in board['health']]
    assert labels[4:8] == [SUBMITTED, WORK, ADDONS, '백업 안내']
    for coverage in ('current', 'ide_changed', 'ide_unknown', 'expired', 'closure_changed', 'missing'):
        report = _report(coverage, checkpoints='same', extensions='same')
        report['grading_slots'] = dict(limit=4, in_use=2, waiting=0)
        refreshed, _ = _views(report)
        assert len(refreshed['health']) == 12
        assert [label for label, _ in refreshed['health']][:10] == labels
        if coverage in ('current', 'expired'):
            assert dict(refreshed['health'])[WORK] == '변경 없음'
            assert dict(refreshed['health'])[SUBMITTED] == ZERO


@pytest.mark.parametrize('coverage', ['closure_changed', 'closure_pending', 'failed'])
def test_failed_or_blocked_backup_takes_precedence_over_stale_ide_details(coverage):
    report = _report(coverage, checkpoints='changed', extensions='unknown')
    if coverage == 'failed':
        report['backup']['status'] = 'failed'
    board, card = _views(report)
    assert card['state'] == 'error' and 'IDE' not in card['summary']
    assert dict(board['health'])[WORK] == dict(board['health'])[ADDONS] == '미확인'
    assert dict(board['health'])[SUBMITTED] == '비교할 수 없음'
    if coverage == 'closure_changed':
        assert board['alerts'][0]['target'] == 'operations-closure-history'


def test_ide_alert_and_details_are_accessible_and_only_use_fixed_labels():
    secret = '/private/990001/<script>secret</script>'
    report = _report('ide_unknown', checkpoints=secret, extensions=[secret], student_key=secret)
    board, card = _views(report)
    html = (live.heading(board, True) + live.health_panel(board)
            + cards.render(dict(state='attention', checks=[card]), None))
    assert 'href="#operations-health" aria-label="' + card['summary'] + ' · 백업 상태 확인"' in html
    assert 'id="operations-health" tabindex="-1" aria-labelledby="operations-health-title"' in html
    assert 'href="#readiness-backup" data-readiness-jump="backup" data-tone="warning"' in html
    assert 'aria-labelledby="readiness-backup-title"' in html
    for title in (WORK, ADDONS):
        assert f'<dt>{title}</dt><dd>비교 불가</dd>' in html
    assert '정식 제출 증가가 0건이어도' in html
    combined = html + json.dumps([board, card], ensure_ascii=False)
    assert all(text not in combined for text in ('/private/', '990001', '<script>', 'secret'))
