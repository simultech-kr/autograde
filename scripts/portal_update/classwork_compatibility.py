"""Review the exact installed/source pair using the sealed archive inspector."""


def check_compatibility(current_source, candidate_source, operation="upgrade"):
    reverse = operation in ("rollback", "rollback-plan")
    if not reverse and operation not in ("upgrade", "upgrade-plan"):
        raise ValueError("허용되지 않은 전환 작업입니다.")
    try:
        (before, start), original, old = _review(current_source, installed=True)
        (edition, end), target, new = _review(candidate_source, installed=reverse)
    except (OSError, RuntimeError, zipfile.BadZipFile, EOFError, zlib.error, json.JSONDecodeError,
            UnicodeError) as exc:
        raise ValueError("설치 원본과 서버 패키지를 확인하세요.") from exc
    allowed = {(2, 1)} if reverse else {(1, 2), (2, 2)}
    if before != edition or (start, end) not in allowed:
        raise ValueError("같은 판에서 3d1ca87cd4ba을 7e38d1d20d87로 갱신하거나 직전 3d1ca87cd4ba으로 복귀할 수 있습니다.")
    info = dict(core._FORMATS, platform_schema=29, source_platform_schema=29, edition=edition,
                storage_sha256=old, migration_required=False, rollback_supported=False)
    if start != end:
        info.update(reviewed_transition=REVERSE if reverse else TRANSITION, target_sha256=new,
                    source_manifest_sha256=original, target_manifest_sha256=target,
                    rollback_supported=not reverse, proxy_policy="manual-review-required")
    return info
