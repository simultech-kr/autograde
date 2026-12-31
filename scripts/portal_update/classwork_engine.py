"""Switch the program only. The existing database must already be on schema 29."""
from upgrade_web import TRANSITION, REVERSE, PAYLOADS, RELEASES, check_compatibility

_SCHEMA = dict(verified=True, from_schema=29, to_schema=29, data_changed=False)
# Table, unique index and immutable-history trigger, as stored by migration 29.
_DEADLINES_DDL = 'bc5834f5f002aa100a02b31edc14456136d1a22b7087278a157f6a2c5bf9b12a'


def _check_migration_source(root, *, schema=29):
    """Do not bridge an unstarted prior migration or a partially initialized DB."""
    try:
        with _offline_state(root) as (db, _):
            versions = [v for v, in db.execute(
                'SELECT version FROM platform_schema_migrations ORDER BY version LIMIT 30')]
            if (schema != 29 or not all(type(v) is int for v in versions)
                    or versions != list(range(1, 30))):
                raise ValueError()
            if db.execute("""SELECT 1 FROM platform_schema_migrations
                              WHERE typeof(applied_at)<>'text' OR trim(applied_at)='' LIMIT 1""").fetchone():
                raise ValueError()
            _verify_guidance_ddl(db)
            ddl = db.execute("""SELECT type,name,sql FROM sqlite_schema
                                WHERE tbl_name='bundle_student_deadline_changes'
                                ORDER BY type,name LIMIT 4""").fetchall()
            if hashlib.sha256(json.dumps(ddl, separators=(',', ':')).encode()).hexdigest() != _DEADLINES_DDL:
                raise ValueError()
            marker = """SELECT 1 FROM platform_roster_bootstrap WHERE singleton=1
                        AND typeof(enrollment_count)='integer' AND enrollment_count>=0
                        AND typeof(initialized_at)='text' AND trim(initialized_at)<>'' LIMIT 1"""
            uninitialized = (db.execute('SELECT 1 FROM platform_enrollments LIMIT 1').fetchone()
                             and not db.execute(marker).fetchone())
    except (sqlite3.Error, OSError, ValueError):
        raise ValueError('schema_source_unverified · 서비스가 중지됐는지와 기존 수업 DB의 '
                         f'스키마 {schema} 이전 이력을 확인하세요.') from None
    if uninitialized:
        raise ValueError('roster_initialization_missing · 수강생이 있지만 명단 초기화 기록이 없습니다. '
                         '기존 설치에서 수업을 정상적으로 열 수 있는지 확인하고 백업과 대조하세요. '
                         '등록한 학생을 삭제하거나 명단을 다시 가져오지 마세요.')


def _check_receipt(state, transition):
    proof = state.get('schema_verification')
    if (state.get('reviewed_transition') != transition
            or state.get('rollback_supported') is not (transition == TRANSITION)
            or state.get('migration_required') is not False or proof != _SCHEMA
            or any(type(proof[key]) is not type(value) for key, value in _SCHEMA.items())):
        raise ValueError('설치 기록에서 이번 전환과 스키마 29 확인 결과를 찾을 수 없습니다.')


def _previous(state):
    # A school may have arrived via the deadline migration. Its earlier
    # schema-28 runtime is not a valid target for this tool.
    _check_receipt(state, TRANSITION)
    saved = state.get('previous')
    if not isinstance(saved, dict) or state.get('last_switch') != saved.get('slot'):
        raise ValueError('이 도구로 갱신한 직전 3d1ca87cd4ba 설치본이 필요합니다.')
    return saved


def _recovery_record(root, outgoing, log, prior, expected_source):
    """Bind the journal to the reviewed direction even after the commit point."""
    pair = RELEASES.get(_manifest_digest(prior.get('source_manifest')))
    if not pair or expected_source is None:
        raise ValueError('중단된 전환에 사용한 갱신 도구와 설치 ZIP을 확인하세요.')
    transition = TRANSITION if pair[1] == 1 else REVERSE
    if log.get('reviewed_transition') != transition:
        raise ValueError('다른 전환 기록입니다. 해당 전환에 사용한 도구로 복구하세요.')
    if transition == REVERSE:
        _previous(prior)
    _check_migration_source(root, schema=29)
    active = _read(root / RECORD)
    if active.get('last_switch') == outgoing.name and active.get('status') == 'installed':
        _check_receipt(active, transition)
        if active.get('previous') != dict(slot=outgoing.name, release=prior['release_id'],
                                          sha256=_fingerprint(outgoing)):
            raise ValueError('중단된 전환의 보관 프로그램을 확인할 수 없습니다.')
    return active


def verify_plan(args, state, manifest, info, same):
    reverse = args.command in ("rollback", "rollback-plan")
    if reverse:
        _previous(state)
    edition = info.get("edition")
    if edition not in ("standard", "google") or args.command not in (
            "upgrade", "upgrade-plan", "rollback", "rollback-plan"):
        raise ValueError("확인된 설치판과 전환 명령이 필요합니다.")
    before, after = (2, 1) if reverse else (1, 2)
    source_pair, target_pair = (edition, before), (edition, after)
    source_pin = _manifest_digest(state["source_manifest"])
    target_pin = _manifest_digest(manifest)
    if (same or source_pin == target_pin
            or RELEASES.get(source_pin) != source_pair or RELEASES.get(target_pin) != target_pair
            or info.get("storage_sha256") != PAYLOADS[source_pair]
            or info.get("target_sha256") != PAYLOADS[target_pair]
            or info.get("reviewed_transition") != (REVERSE if reverse else TRANSITION)
            or info.get("source_platform_schema") != 29 or info.get("platform_schema") != 29
            or info.get("migration_required") is not False
            or info.get("rollback_supported") is not (args.command in ("upgrade", "upgrade-plan"))
            or info.get("source_manifest_sha256") != source_pin
            or info.get("target_manifest_sha256") != target_pin
            or not all(isinstance(info.get(k), str) and re.fullmatch("[0-9a-f]{64}", info[k])
                       for k in ("storage_sha256", "target_sha256"))):
        raise ValueError("검증 결과와 설치본이 일치하지 않습니다.")


def _plan(tool, root, profile, args):
    tool.installed(profile)
    state = _release(tool, profile, root)
    if args.command in ('rollback', 'rollback-plan'):
        saved = _previous(state)
        slot = _slot(_folder(root, private=True), saved.get('slot'))
        target = _release(tool, profile, slot)
        if target['release_id'] != saved.get('release') or _fingerprint(slot) != saved.get('sha256'):
            raise ValueError('보관한 이전 버전의 실행 파일이 변경되었습니다. 전환을 중지했습니다.')
        source = slot / 'source'
        manifest = target['source_manifest']
    else:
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
    target_id = tool.release_id(profile, manifest)
    current = state['release_id']
    report = dict(status='up-to-date' if target_id == current else 'upgrade-available',
                  current_release=current, target_release=target_id,
                  compatibility=check_compatibility(root / 'source', source, args.command),
                  free_bytes=shutil.disk_usage(root).free, will_change=False,
                  backup_required=target_id != current, started=False)
    compatibility = report['compatibility']
    if compatibility.get('rollback_supported') is False:
        report['rollback_supported'] = False
    transition = compatibility.get('reviewed_transition')
    if transition in (TRANSITION, REVERSE):
        verify_plan(args, state, manifest, compatibility, target_id == current)
        if transition == REVERSE:
            verify_backup_names(root / 'data')
        report['rollback_supported'] = transition == TRANSITION
        report['next_steps'] = ['서버 중지', '현재 판으로 백업', 'rollback' if transition == REVERSE else 'upgrade']
    elif target_id != current:
        raise ValueError('확인되지 않은 기관용 전환입니다.')

    if args.command == 'rollback-plan':
        _check_migration_source(root, schema=29)
        report.update(backup_verified=False, status='rollback-available')
    return report, state, source, manifest


def _apply(tool, root, profile, args):
    plan, prior, source, manifest = _plan(tool, root, profile, args)
    if plan['status'] == 'up-to-date':
        return plan
    current = plan['current_release']
    target = plan['target_release']
    undo = args.command == 'rollback'
    transition = plan['compatibility'].get('reviewed_transition')
    _check_migration_source(root, schema=29)
    snapshot = _verify_backup(root, args, current)
    # Restoring a previously installed runtime must not need npm, network
    # access or a running Docker daemon. Test its original Node path below.
    binaries = _read(source.parent / RECORD)['binaries'] if undo else tool.prerequisites(profile)
    store = root / 'releases'
    store.mkdir(mode=0o700, exist_ok=True)
    _folder(store, private=True)
    outgoing = store / uuid.uuid4().hex
    outgoing.mkdir(mode=0o700)
    _publish(tool, outgoing / RECORD, prior)
    if undo:
        incoming = source.parent
    else:
        incoming = store / uuid.uuid4().hex
        incoming.mkdir(mode=0o700)
        tool._copy_snapshot(source, incoming / 'source', manifest)
    _sync(store)
    original = {name: _id(root / name) for name in PARTS}
    log = dict(schema='autograde.release-switch.v1', root=str(root), original=original,
               reviewed_transition=transition,
               record_sha256=_hash(outgoing / RECORD), current_release=current, target_release=target,
               outgoing=outgoing.name, incoming=incoming.name)
    _publish(tool, root / JOURNAL, log)
    try:
        # Leave no 'binaries' field during a switch: even older supervisors
        # cannot interpret a mixed pair of web and Python runtimes as installed.
        _publish(tool, root / RECORD, {'status': 'switching', 'transaction': outgoing.name})
        for name in PARTS:
            _move(root / name, outgoing / name)
        _move(incoming / 'source', root / 'source')
        if undo:
            _move(incoming / '.venv', root / '.venv')
        else:
            tool.build_runtime(root, profile, tool._server_wheel(manifest), binaries)
        _verify_installed_package(root)
        _runtime_check(tool, root, profile, binaries)
        if tool.source_files(root / 'source', installed_snapshot=undo) != manifest:
            raise ValueError('빌드 과정에서 설치 원본이 변경되었습니다.')
        _verify_installed_package(root)
        _verify_installed_package(outgoing)
        tool.verify_installed_web(outgoing, prior)
        # Verify against the new runtime too, immediately before committing.
        if undo:
            verify_backup_names(root / 'data')
        previous = dict(slot=outgoing.name, release=current, sha256=_fingerprint(outgoing))
        if _verify_backup(root, args, current) != snapshot:
            raise ValueError(BACKUP_ERROR)
        _check_migration_source(root, schema=29)
        evidence = dict(reviewed_transition=transition, migration_required=False,
                        rollback_supported=not undo, schema_verification=_SCHEMA.copy())
        _publish(tool, root / RECORD, dict(status='installed', release_id=target, **evidence,
                 web_runtime_sha256=tool.web_runtime_digest(root),
                 source_manifest=manifest, binaries=binaries, previous=previous, last_switch=outgoing.name))
        (root / JOURNAL).unlink()
        _sync(root / 'run')
    except BaseException as exc:
        try:
            recovered = _recover(tool, root, profile, expected_source=args.source_root)
        except Exception as error:
            raise RuntimeError('전환 복구가 필요합니다. 서버를 중지한 상태로 새 설치본의 recover-upgrade를 실행하세요.') from error
        if recovered['status'] == 'previous-restored':
            raise RuntimeError(f'전환 실패로 기존 버전을 복구했습니다. 서비스는 중지 상태입니다. {exc}') from exc
        if recovered['status'] != 'switch-completed':
            raise
    return dict(status='rolled-back' if undo else 'upgraded', current_release=current, target_release=target,
                snapshot_id=snapshot[0], preservation=snapshot[1], backup_checks=2, started=False,
                data_restored=False, portal_assets_verified=True, **evidence)
