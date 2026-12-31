"""Embedded in the external switcher. The caller holds the supervisor lock."""


def verify_pending(tool, profile, log, prior, staged, incoming):
    """The .51 kit must match either the target or the start of a reverse operation."""
    from upgrade_web import RELEASES

    def identify(files):
        return RELEASES.get(_manifest_digest(files)) if isinstance(files, dict) else None

    current = prior.get("source_manifest")
    before = identify(current)
    if not before or identify(staged) != (before[0], 51):
        raise ValueError("현재 설치와 같은 판의 갱신 도구로 중단된 전환을 복구하세요.")
    if before[1] == 50:
        target = staged
    else:
        # Recovery can run between any two renames. The slot's RECORD
        # remains in place even if both program folders have already moved.
        saved = prior.get("previous")
        record = _read(incoming / RECORD)
        target = record.get("source_manifest")
        if (not isinstance(saved, dict) or saved.get("slot") != incoming.name
                or saved.get("release") != log.get("target_release")
                or prior.get("last_switch") != incoming.name
                or prior.get("reviewed_transition") != TRANSITION
                or prior.get("rollback_supported") is not True
                or record.get("status") != "installed"
                or record.get("release_id") != saved.get("release")
                or identify(target) != (before[0], 50)):
            raise ValueError("중단된 복귀 기록과 직전 설치본이 일치하지 않습니다.")
    if (log.get("current_release") != tool.release_id(profile, current)
            or log.get("target_release") != tool.release_id(profile, target)):
        raise ValueError("다른 전환 기록입니다. 해당 전환에 사용한 도구로 복구하세요.")


def verify_backup_names(data):
    """Do not return a course to a release that would omit part of its next backup."""
    def fail(exc):
        raise ValueError("복귀 전 수업 폴더의 읽기 권한을 확인하세요.") from exc

    for folder, children, files in os.walk(data, onerror=fail, followlinks=False):
        base = Path(folder)
        if any((base / child).is_symlink() for child in children):
            raise ValueError("복귀 전 수업 폴더에 있는 링크를 확인하세요.")
        for name in files:
            if not (name.startswith(".autograde-platform-") and name.endswith(".lock")):
                continue
            if (base != data or not re.fullmatch(r"\.autograde-platform-service-[a-f0-9]{32}\.lock", name)
                    or _regular(base / name).stat().st_size):
                raise ValueError("이전 판에서 백업이 누락될 수 있어 복귀를 중단했습니다. 학생 파일을 보존하고 현재 판을 유지하세요.")


def verify_plan(args, state, manifest, info, same):
    """Do not let a same-schema claim, or an unrelated saved slot, select a transition."""
    reverse = args.command in ("rollback", "rollback-plan")
    if reverse:
        saved = state.get("previous")
        if (state.get("reviewed_transition") != TRANSITION or state.get("rollback_supported") is not True
                or not isinstance(saved, dict) or state.get("last_switch") != saved.get("slot")):
            raise ValueError("이 도구로 갱신한 직전 R10.49.50 설치본이 필요합니다.")
    if (same or info.get("reviewed_transition") != (REVERSE if reverse else TRANSITION)
            or info.get("source_platform_schema") != 28 or info.get("platform_schema") != 28
            or info.get("migration_required") is not False
            or info.get("rollback_supported") is not (args.command in ("upgrade", "upgrade-plan"))
            or info.get("source_manifest_sha256") != _manifest_digest(state["source_manifest"])
            or info.get("target_manifest_sha256") != _manifest_digest(manifest)
            or info.get("storage_sha256") == info.get("target_sha256")
            or not all(isinstance(info.get(k), str) and re.fullmatch("[0-9a-f]{64}", info[k])
                       for k in ("storage_sha256", "target_sha256"))):
        raise ValueError("검증 결과와 설치본이 일치하지 않습니다.")
