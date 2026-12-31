"""Select the reviewed same-edition 28 → 29 transition or a no-op."""


def check_compatibility(current_source, candidate_source, operation='upgrade'):
    if operation not in ('upgrade', 'upgrade-plan'):
        raise ValueError('역방향 전환을 지원하지 않습니다.')
    try:
        (before, start), original, old = _review(current_source, installed=True)
        (edition, end), target, new = _review(candidate_source, installed=False)
    except (OSError, RuntimeError, zipfile.BadZipFile, EOFError, zlib.error, json.JSONDecodeError,
            UnicodeError) as exc:
        raise ValueError('설치 원본과 서버 패키지를 확인하세요.') from exc
    if before != edition or (start, end) not in ((1, 2), (2, 2)):
        raise ValueError('같은 판의 운영 이력 설치본에서 학생별 마감판으로만 갱신할 수 있습니다.')
    info = dict(core._FORMATS, platform_schema=29, source_platform_schema=28 if start == 1 else 29,
                edition=edition, storage_sha256=old, target_sha256=new, source_manifest_sha256=original,
                target_manifest_sha256=target, migration_required=start == 1, rollback_supported=False)
    if start == 1:
        info.update(reviewed_transition=TRANSITION, migration_time='first-start',
                    migration_notice='첫 기동에서 DB를 28에서 29로 이전합니다. 이후 구판을 실행하지 마세요.',
                    proxy_policy='manual-review-required')
    return info
