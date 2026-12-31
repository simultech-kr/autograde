"""One-way v28 → v29 transaction. Embedded with the pinned institution service helpers."""
# The builder supplies the shared lock, manifest, backup, build and journal functions.
# Never run an installed server or a DB migration from the switcher.

from upgrade_web import TRANSITION, RELEASES, PAYLOADS, check_compatibility

REHEARSAL = dict(verified=True, from_schema=28, to_schema=29, data_changed=False)


def verify_plan(args, state, manifest, info, same):
    current = _manifest_digest(state['source_manifest'])
    target = _manifest_digest(manifest)
    edition = info.get('edition')
    first, last = (edition, 2 if same else 1), (edition, 2)
    if (args.command not in ('upgrade', 'upgrade-plan') or edition not in ('standard', 'google')
            or RELEASES.get(current) != first or RELEASES.get(target) != last
            or info.get('storage_sha256') != PAYLOADS[first] or info.get('target_sha256') != PAYLOADS[last]
            or info.get('source_manifest_sha256') != current or info.get('target_manifest_sha256') != target
            or info.get('source_platform_schema') != (29 if same else 28) or info.get('platform_schema') != 29
            or info.get('rollback_supported') is not False or info.get('migration_required') is not (not same)
            or info.get('reviewed_transition') != (None if same else TRANSITION)
            or info.get('migration_time') != (None if same else 'first-start')):
        raise ValueError('갱신 계획이 검증된 설치판 또는 스키마와 일치하지 않습니다.')


def verify_pending(tool, profile, log, prior, staged, incoming):
    current = prior.get('source_manifest')
    before = RELEASES.get(_manifest_digest(current)) if isinstance(current, dict) else None
    if (not before or before[1] != 1 or RELEASES.get(_manifest_digest(staged)) != (before[0], 2)
            or log.get('current_release') != tool.release_id(profile, current)
            or log.get('target_release') != tool.release_id(profile, staged)):
        raise ValueError('같은 판의 학생별 마감 갱신 도구와 설치 ZIP으로 복구하세요.')


def _plan(tool, root, profile, args):
    if args.command not in ('upgrade-plan', 'upgrade'):
        raise ValueError('스키마 29에서는 구판 프로그램으로 복귀할 수 없습니다.')
    tool.installed(profile)
    state = _release(tool, profile, root)
    source = _folder(args.source_root.absolute())
    if source == root or source in root.parents or root in source.parents:
        raise ValueError('기존 설치 폴더 밖의 새 기관용 배포본을 사용하세요.')
    _regular(source / tool.EXPORT_MANIFEST)
    manifest = tool.source_files(source)
    if not tool.UPGRADE_FILES.issubset(manifest) or not tool._server_wheel(manifest):
        raise ValueError('갱신 기능과 서버 패키지를 포함한 기관용 설치본을 사용하세요.')
    if profile.get('google_client_enabled'):
        tool.require_google_runtime(profile, source, manifest)
        tool.check_google_client(root, profile)
    target = tool.release_id(profile, manifest)
    current = state['release_id']
    same = current == target
    info = check_compatibility(root / 'source', source, args.command)
    verify_plan(args, state, manifest, info, same)
    return (dict(status='up-to-date' if same else 'upgrade-available', current_release=current,
                 target_release=target, compatibility=info, free_bytes=shutil.disk_usage(root).free,
                 will_change=False, backup_required=not same, started=False, rollback_supported=False),
            state, source, manifest)


def _apply(tool, root, profile, args):
    plan, prior, source, manifest = _plan(tool, root, profile, args)
    if plan['status'] == 'up-to-date':
        return plan
    current, target = plan['current_release'], plan['target_release']
    _check_migration_source(root, schema=28)
    snapshot = _verify_backup(root, args, current)
    binaries = tool.prerequisites(profile)
    store = root / 'releases'
    store.mkdir(mode=0o700, exist_ok=True)
    _folder(store, private=True)
    outgoing, incoming = store / uuid.uuid4().hex, store / uuid.uuid4().hex
    outgoing.mkdir(mode=0o700)
    _publish(tool, outgoing / RECORD, prior)
    incoming.mkdir(mode=0o700)
    tool._copy_snapshot(source, incoming / 'source', manifest)
    _sync(store)
    log = dict(schema='autograde.release-switch.v1', root=str(root),
               original={name: _id(root / name) for name in PARTS},
               record_sha256=_hash(outgoing / RECORD), current_release=current, target_release=target,
               outgoing=outgoing.name, incoming=incoming.name)
    _publish(tool, root / JOURNAL, log)
    evidence = dict(reviewed_transition=TRANSITION, migration_required=True, rollback_supported=False,
                    migration_time='first-start')
    try:
        _publish(tool, root / RECORD, {'status': 'switching', 'transaction': outgoing.name})
        for name in PARTS:
            _move(root / name, outgoing / name)
        _move(incoming / 'source', root / 'source')
        tool.build_runtime(root, profile, tool._server_wheel(manifest), binaries)
        _verify_installed_package(root)
        _runtime_check(tool, root, profile, binaries)
        if tool.source_files(root / 'source') != manifest:
            raise ValueError('빌드 과정에서 설치 원본이 변경되었습니다.')
        _verify_installed_package(root)
        _verify_installed_package(outgoing)
        tool.verify_installed_web(outgoing, prior)
        result = _rehearse_migration(tool, root, manifest)
        if result != REHEARSAL or result['verified'] is not True or result['data_changed'] is not False:
            raise ValueError('schema_rehearsal_failed · DB 복제본의 이전 결과를 확인하세요.')
        evidence['migration_rehearsal'] = result
        previous = dict(slot=outgoing.name, release=current, sha256=_fingerprint(outgoing))
        if _verify_backup(root, args, current) != snapshot:
            raise ValueError(BACKUP_ERROR)
        _check_migration_source(root, schema=28)
        # Commit the program only. The old DB is still usable until first start.
        _publish(tool, root / RECORD, dict(status='installed', release_id=target, **evidence,
                 web_runtime_sha256=tool.web_runtime_digest(root), source_manifest=manifest,
                 binaries=binaries, previous=previous, last_switch=outgoing.name))
        (root / JOURNAL).unlink()
        _sync(root / 'run')
    except BaseException as exc:
        try:
            recovered = _recover(tool, root, profile, expected_source=source)
        except Exception as error:
            raise RuntimeError('전환 복구가 필요합니다. 서버를 중지한 상태로 새 설치본의 recover-upgrade를 실행하세요.') from error
        if recovered['status'] == 'previous-restored':
            raise RuntimeError(f'전환 실패로 기존 버전을 복구했습니다. 서비스는 중지 상태입니다. {exc}') from exc
        if recovered['status'] != 'switch-completed':
            raise
    return dict(status='upgraded', current_release=current, target_release=target, **evidence,
                snapshot_id=snapshot[0], preservation=snapshot[1], backup_checks=2,
                started=False, data_restored=False, portal_assets_verified=True)


def switch(profile, args, tool):
    root = _folder(Path(profile['install_dir']), private=True)
    for name in ('run', 'data'):
        _folder(root / name, private=True)
    if os.path.lexists(root / 'releases'):
        _folder(root / 'releases', private=True)
    if (profile['deployment'] != 'institution' or profile.get('http_server') != 'uvicorn-asgi'
            or profile.get('instructor_assignment_languages') != 'python'):
        raise ValueError('Python 기관용 설치에만 지원하는 작업입니다.')
    if args.command == 'upgrade-plan':
        return _plan(tool, root, profile, args)[0]
    if args.command not in ('upgrade', 'recover-upgrade'):
        raise ValueError('학생별 마감판은 역방향 전환을 지원하지 않습니다.')
    tool.check_platform(profile)
    if Path(__file__).resolve().is_relative_to(root) or Path(sys.executable).absolute().is_relative_to(root):
        raise ValueError('교체할 프로그램 밖의 새 배포본과 시스템 Python으로 실행하세요.')
    with _maintenance(tool, root, profile, recovering=args.command == 'recover-upgrade') as locked:
        if not locked:
            return dict(status='no-pending-upgrade', started=False)
        if args.command == 'recover-upgrade':
            return _recover(tool, root, profile, expected_source=args.source_root)
        return _apply(tool, root, profile, args)
