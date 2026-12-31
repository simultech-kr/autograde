"""Operator responses for the schema 29 maintenance tool."""


def check_route(version, target, action, has_backup):
    if (type(version) is not int or version not in (1, 2) or type(target) is not int or target != 2
            or action not in ('upgrade-plan', 'upgrade', 'recover-upgrade')):
        raise ValueError('학생별 마감판은 같은 판의 갱신과 중단 복구만 지원합니다.')
    if action == 'upgrade' and version == 1 and not has_backup:
        raise ValueError('현재 버전에서 중지 후 받은 최신 --backup과 --backup-sha256이 필요합니다.')


def verify_result(action, result, version, actual):
    error = '전환 결과와 현재 설치가 다릅니다. upgrade-plan으로 다시 확인하세요.'
    status = result.get('status')
    transitions = {
        'upgrade-plan': {'upgrade-available': (1, 1), 'up-to-date': (2, 2)},
        'upgrade': {'upgraded': (1, 2), 'up-to-date': (2, 2)},
        'recover-upgrade': {'no-pending-upgrade': (version, version),
                            'previous-restored': (1, 1), 'switch-completed': (1, 2)},
    }
    if (transitions.get(action, {}).get(status) != (version, actual)
            or result.get('started') is not False or result.get('rollback_supported', False) is not False):
        raise ValueError(error)
    if status == 'upgraded':
        check = result.get('migration_rehearsal')
        if (check != dict(verified=True, from_schema=28, to_schema=29, data_changed=False)
                or check['verified'] is not True or check['data_changed'] is not False
                or result.get('migration_required') is not True or result.get('migration_time') != 'first-start'
                or result.get('backup_checks') != 2 or result.get('rollback_supported') is not False
                or result.get('data_restored') is not False or result.get('portal_assets_verified') is not True):
            raise ValueError(error)
    if status in ('upgrade-available', 'up-to-date'):
        info = result.get('compatibility', {})
        if (info.get('platform_schema') != 29 or info.get('source_platform_schema') != (28 if version == 1 else 29)
                or info.get('migration_required') is not (version == 1)
                or info.get('rollback_supported') is not False):
            raise ValueError(error)
    result.update(installed_version=COMMITS[actual][:12],
                  requested_version=COMMITS[actual if status == 'no-pending-upgrade' else 2][:12],
                  rollback_supported=False, proxy_changed=False)
    if status == 'upgrade-available':
        steps = ['제출과 채점을 마치고 서버를 중지한 뒤 현재 판에서 외부 백업과 복원 연습을 완료하세요.',
                 '기존 백업을 보관하세요. 최초 기동으로 스키마 29를 적용한 뒤에는 구판을 실행할 수 없습니다.']
    elif status == 'previous-restored':
        steps = ['이전 프로그램을 복구했습니다. 중지 상태에서 백업과 기존 설치본을 확인한 뒤 다시 계획하세요.']
    elif status == 'no-pending-upgrade':
        steps = ['처리할 전환 기록이 없습니다. upgrade-plan으로 현재 설치판을 확인하세요.']
    else:
        steps = ['프로그램만 확인했습니다. 최초 기동 전이라면 DB는 아직 스키마 28입니다.' if status == 'up-to-date'
                 else '프로그램 교체를 마쳤습니다. 실제 DB는 새 서버를 처음 시작할 때 스키마 29로 이전됩니다.',
                 '기존 백업을 보관하고 학생 접속을 열기 전에 새 서버에서 제출 이력, 성적과 개인 마감을 대조하세요.',
                 '이전 후 서버를 중지하고 새 백업과 복원 연습을 완료하세요. 구판으로 DB를 열지 마세요.']
    result['next_steps'] = steps
