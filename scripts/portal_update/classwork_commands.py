"""Check both install identities and server receipts before reporting success."""


def check_route(version, target, action, has_backup):
    if (type(version) is not int or version not in (1, 2) or type(target) is not int or target != 2
            or action not in ("upgrade-plan", "upgrade", "rollback-plan", "rollback", "recover-upgrade")
            or (action.startswith("rollback") and version != 2)):
        raise ValueError("같은 판의 3d1ca87cd4ba → 7e38d1d20d87 갱신 또는 직전 3d1ca87cd4ba 복귀만 지원합니다.")
    if (action == "rollback" or action == "upgrade" and version == 1) and not has_backup:
        raise ValueError("현재 버전에서 중지 후 받은 최신 --backup과 --backup-sha256이 필요합니다.")


def verify_result(action, result, version, actual):
    error = '전환 결과와 현재 설치가 다릅니다. upgrade-plan으로 다시 확인하세요.'
    status = result.get('status')
    other = {1: 2, 2: 1}[version]
    transitions = {
        'upgrade-plan': {'upgrade-available': (1, 1), 'up-to-date': (2, 2)},
        'upgrade': {'upgraded': (1, 2), 'up-to-date': (2, 2)},
        'rollback-plan': {'rollback-available': (2, 2)},
        'rollback': {'rolled-back': (2, 1)},
        'recover-upgrade': {'no-pending-upgrade': (version, version),
                            'previous-restored': (version, version), 'switch-completed': (version, other)},
    }
    if transitions.get(action, {}).get(status) != (version, actual) or result.get('started') is not False:
        raise ValueError(error)
    direction = f'classwork-{COMMITS[version][:12]}-{COMMITS[other][:12]}'
    if status in ('upgraded', 'rolled-back'):
        check = result.get('schema_verification')
        if (check != dict(verified=True, from_schema=29, to_schema=29, data_changed=False)
                or check['verified'] is not True or check['data_changed'] is not False
                or result.get('migration_required') is not False or result.get('reviewed_transition') != direction
                or result.get('backup_checks') != 2 or result.get('rollback_supported') is not (version == 1)
                or result.get('data_restored') is not False or result.get('portal_assets_verified') is not True):
            raise ValueError(error)
    if status in ('upgrade-available', 'rollback-available', 'up-to-date'):
        info = result.get('compatibility', {})
        if (info.get('platform_schema') != 29 or info.get('source_platform_schema') != 29
                or info.get('migration_required') is not False
                or status != 'up-to-date' and info.get('reviewed_transition') != direction
                or info.get('rollback_supported') is not (version == 1)):
            raise ValueError(error)
    target = actual if status in ('no-pending-upgrade', 'up-to-date') else other
    result.update(installed_version=COMMITS[actual][:12], requested_version=COMMITS[target][:12], proxy_changed=False)
    if status in ('upgrade-available', 'rollback-available'):
        steps = ['제출과 채점을 마치고 서버를 중지한 뒤 현재 판에서 외부 백업과 복원 연습을 완료하세요.',
                 '프로그램만 교체합니다. 기존 백업과 학교 설정은 보관하세요.']
    elif status in ('previous-restored', 'no-pending-upgrade', 'up-to-date'):
        steps = ['현재 설치판을 확인하고 수업 재개 전에 학생별 보고서와 점수를 대조하세요.']
    else:
        steps = ['서버를 중지한 채 현재 설치판에서 새 백업과 복원 연습을 완료하세요.',
                 '수업 재개 전 시험 분반에서 제출 이력, 보고서, 점수와 개인별 마감을 대조하세요.']
    steps.append('Nginx 설정은 유지됩니다. 학생 포털과 IDE 접속을 실제 사용 주소에서 점검하세요.')
    result['next_steps'] = steps
