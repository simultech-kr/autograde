"""Operator entry point for backups, support diagnostics and lab provisioning."""
from __future__ import annotations

import argparse
from contextlib import contextmanager, closing
import csv
import http.client
import json
import os
from pathlib import Path
import sqlite3
import tempfile
import tarfile

from .backup_integrity import SnapshotCheckError
from .deployment_backup import create_snapshot, verify_snapshot, restore_snapshot, rehearse_restore, prune_snapshots
from .operations import OperationsService, SeatRegistry
from .operations_grading_engine import check_grading_engine, check_instructor_image
from .pilot_config import load_pilot_config
from .settings import AppPaths


@contextmanager
def credential_output(path):
    """Reserve a new file and remove only our own inode after a failed issue."""
    stream = open(path, 'x', opener=lambda name, flags: os.open(name, flags, 0o600))
    owned = os.fstat(stream.fileno())
    try:
        with stream:
            yield stream
    except BaseException:
        try:
            current = os.lstat(path)
            if (current.st_dev, current.st_ino) == (owned.st_dev, owned.st_ino):
                os.unlink(path)
        except FileNotFoundError:
            pass
        raise


def preflight(config):
    values = config.values
    paths = AppPaths.from_value(values['data_root'])
    runtime = values['grading_runtime']
    engine = check_grading_engine(runtime) if runtime in {'docker', 'podman'} else None
    checks = {'https': all(values.get(k, '').startswith('https://') for k in ('public_base_url', 'web_public_base_url')),
              'personal_instructors': values.get('instructor_auth_mode') == 'personal',
              'isolated_grading': engine is not None,
              'runtime_executable': engine is not None and engine['code'] != 'cli_missing',
              'private_storage': paths.root.is_dir() and not paths.root.is_symlink() and not (paths.root.stat().st_mode & 0o077)}
    image = None
    if engine is not None:
        checks['runtime_reachable'] = engine['code'] == 'ok'
        if checks['runtime_reachable'] and values.get('instructor_assignment_web_enabled'):
            image = check_instructor_image(runtime, values.get('instructor_runner_image'))
            checks['instructor_image_available'] = image['code'] == 'ok'
    checks['backup_verified'] = False
    if paths.database.is_file():
        report = OperationsService(paths).snapshot(force=True)
        age = report['backup']['age_seconds']
        checks['backup_verified'] = report['backup']['status'] == 'verified' and age is not None and age < 36 * 3600
        checks['database_readable'] = report['database'] == 'readable'
        checks['storage_reserve'] = bool(report['storage'] and report['storage']['free_bytes'] >= 1024 ** 3)
    else:
        checks.update(database_readable=False, storage_reserve=False)
    return {'grading_engine': engine, 'instructor_image': image, 'checks': checks,
            'blocking_checks': [key for key, passed in checks.items() if not passed],
            'production_ready': False, 'required_external_evidence': ['signed_os_packages', 'restore_drill', 'supported_seat_load', 'institution_acceptance']}


def check_running(config, report):
    """Check loopback listeners and the service account's configured grading engine."""
    import ipaddress
    host = config.values['listen']
    if not ipaddress.ip_address(host).is_loopback:
        raise ValueError('health monitoring requires loopback listeners')
    listeners = {}
    for name, key in [('api','port'),('web','web_port')]:
        try:
            # Direct HTTP client never follows a redirect outside loopback.
            with closing(http.client.HTTPConnection(host, config.values[key], timeout=3)) as connection:
                connection.request('GET', '/readyz')
                response = connection.getresponse()
                raw = response.read(4097)
                payload = json.loads(raw) if len(raw) <= 4096 and response.status == 200 else None
                listeners[name] = isinstance(payload, dict) and payload.get('status') == 'ready'
        except (OSError, ValueError, KeyError, http.client.HTTPException):
            listeners[name] = False
    report['listeners'] = listeners
    report['workers'] = {'status': 'observed_by_readiness' if all(listeners.values()) else 'unavailable'}
    report['alerts'] = [a for a in report['alerts'] if a != 'workers_unavailable']
    if not all(listeners.values()):
        report['alerts'].append('listeners_unavailable')
    if listeners['api']:
        from .operations_probe import probe_health
        authority = f'[{host}]' if ':' in host else host
        route = probe_health(f"http://{authority}:{config.values['port']}/v1/healthz", 'ide_api', timeout=3)
        report['api_route'] = route
        if route['state'] != 'ok':
            report['alerts'].append('ide_api_route_unavailable')
    runtime = config.values.get('grading_runtime')
    if runtime in {'docker', 'podman'}:
        report['grading_engine'] = check_grading_engine(runtime)
        if report['grading_engine']['code'] != 'ok':
            report['alerts'].append('grading_engine_unavailable')
        elif config.values.get('instructor_assignment_web_enabled'):
            report['instructor_image'] = check_instructor_image(runtime, config.values.get('instructor_runner_image'))
            if report['instructor_image']['code'] != 'ok':
                report['alerts'].append('instructor_image_unavailable')
    report['status'] = 'attention' if report['alerts'] else 'ok'
    return report


def configure(directory, *, api_url, web_url, runner_image, runtime='docker'):
    """Create a new institution CSV only; no secrets or live services are changed."""
    directory = Path(directory).absolute()
    if directory.exists() or directory.is_symlink():
        raise ValueError('installation directory must be new')
    if not api_url.startswith('https://') or not web_url.startswith('https://'):
        raise ValueError('institution origins require HTTPS')
    if runtime not in {'docker', 'podman'}:
        raise ValueError('institution requires an isolated runtime')
    if '@sha256:' not in runner_image:
        raise ValueError('a pinned instructor runner image is required')
    directory.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='.configure-', dir=directory.parent) as temporary:
        stage = Path(temporary)
        config = stage / 'pilot.csv'
        with config.open('w', newline='') as stream:
            writer = csv.writer(stream)
            writer.writerows([('key','value'), ('course_key','institution'), ('data_root', 'data'),
                ('public_base_url',api_url), ('web_public_base_url',web_url), ('listen','127.0.0.1'),
                ('port','18080'), ('web_port','18081'), ('external_access_mode','disabled'),
                ('grading_runtime',runtime), ('instructor_runner_image',runner_image), ('bundle_worker_count','4'),
                ('instructor_auth_mode','personal'), ('instructor_assignment_web_enabled','true'),
                ('roster_bootstrap_mode','web'), ('seed_pilot_courses','false')])
        config.chmod(0o600)
        load_pilot_config(config)
        directory.mkdir(mode=0o700)
        os.rename(config, directory / 'pilot.csv')
    return {'config': str(directory / 'pilot.csv'), 'next_steps': ['initialize instructor administrator', 'load pinned runtime image', 'configure HTTPS proxy', 'start with --isolated', 'backup and preflight'], 'started': False}


def main(argv=None):
    parser = argparse.ArgumentParser(description='Autograde 기관 운영·백업·복원')
    commands = parser.add_subparsers(dest='command', required=True)
    backup = commands.add_parser('backup')
    backup.add_argument('--config', required=True)
    backup.add_argument('--destination', required=True)
    backup.add_argument('--release-id', required=True)
    verify = commands.add_parser('verify-backup')
    verify.add_argument('archive')
    verify.add_argument('--sha256')
    rehearsal = commands.add_parser('rehearse-restore', help='임시 복원 후 과제·제출물·강의자료와 수업 파기 이력을 검사합니다.')
    rehearsal.add_argument('archive')
    rehearsal.add_argument('--sha256', required=True, help='백업 시 별도로 보관한 파일 SHA-256')
    export = commands.add_parser('export-closure-history', help='보관·삭제 완료 이력을 학생 정보가 없는 별도 파일에 저장합니다.')
    export.add_argument('--config', required=True)
    export.add_argument('--output', required=True, help='데이터 경로 밖의 새 JSON 파일')
    restore = commands.add_parser('restore')
    restore.add_argument('archive')
    restore.add_argument('--target', required=True)
    restore.add_argument('--sha256', required=True, help='백업 시 별도로 보관한 파일 SHA-256')
    history = restore.add_mutually_exclusive_group(required=True)
    history.add_argument('--confirm-external-closure-review', action='store_true',
                         help='기존 DB가 소실되어 기관의 별도 수업 파기 대장과 대조를 마친 경우에만 사용')
    restore.add_argument('--confirm-access-review', metavar='SNAPSHOT_ID',
                         help='최신 데이터 사본이 없을 때 별도 기록과 권한을 직접 대조한 뒤 복원 시험의 snapshot_id를 지정')
    for command in (rehearsal.add_mutually_exclusive_group(), history):
        command.add_argument('--compare-data-root', help='보관·삭제 이력을 대조할 중지된 기존 설치의 데이터 사본')
        command.add_argument('--closure-history', help='별도 보관한 최신 파기 이력 파일')
    for command in (rehearsal, restore):
        command.add_argument('--closure-sha256', help='파기 이력 발급 시 외부 대장에 별도 기록한 SHA-256')
    retain = commands.add_parser('prune-backups')
    retain.add_argument('--directory', required=True)
    retain.add_argument('--keep', type=int, default=7)
    retain.add_argument('--apply', action='store_true')
    for name in ('diagnostics', 'preflight', 'check', 'python-check', 'public-check'):
        sub = commands.add_parser(name)
        sub.add_argument('--config', required=True)
    register = commands.add_parser('register-seat')
    register.add_argument('--config', required=True)
    register.add_argument('--seat-id', required=True)
    register.add_argument('--label', required=True)
    register.add_argument('--output', required=True, help='new private device JSON; token is never printed')
    rotate = commands.add_parser('rotate-seat')
    rotate.add_argument('--config', required=True)
    rotate.add_argument('--seat-id', required=True)
    rotate.add_argument('--output', required=True)
    revoke = commands.add_parser('revoke-seat')
    revoke.add_argument('--config', required=True)
    revoke.add_argument('--seat-id', required=True)
    policy = commands.add_parser('set-seat-policy')
    policy.add_argument('--config', required=True)
    policy.add_argument('--seat-id', required=True)
    policy.add_argument('--cleanup-mode', required=True, choices=('next_start', 'on_exit'))
    setup = commands.add_parser('configure')
    setup.add_argument('--directory', required=True)
    setup.add_argument('--api-url', required=True)
    setup.add_argument('--web-url', required=True)
    setup.add_argument('--runner-image', required=True)
    setup.add_argument('--runtime', choices=('docker','podman'), default='docker')
    args = parser.parse_args(argv)
    if args.command in ('rehearse-restore', 'restore'):
        if (args.closure_history is None) != (args.closure_sha256 is None):
            parser.error('--closure-history와 --closure-sha256은 함께 지정하세요.')
        comparison = dict(sha256=args.sha256, compare_data_root=args.compare_data_root,
                          closure_history=args.closure_history, closure_sha256=args.closure_sha256)
    try:
        config = load_pilot_config(args.config) if hasattr(args, 'config') else None
        if args.command == 'public-check':
            from .operations_public import check_public
            if not all(config.values.get(k, '').startswith('https://') for k in ('web_public_base_url', 'public_base_url')):
                print(json.dumps({'ok': False, 'error': 'https_required',
                                  'message': '운영 CSV에 학생 포털과 채점 API의 HTTPS 주소를 모두 설정하세요.'}, ensure_ascii=False))
                return 1
            result = check_public(config.values)
            ok = result['state'] == 'ok'
            print(json.dumps({'ok': ok, 'result': result}, ensure_ascii=False))
            return 0 if ok else 2
        paths = AppPaths.from_value(config.values['data_root']) if config else None
        if args.command == 'backup':
            result = create_snapshot(paths, args.destination, config=config.source, release_id=args.release_id)
        elif args.command == 'verify-backup':
            result = verify_snapshot(args.archive, sha256=args.sha256)
        elif args.command == 'export-closure-history':
            from .closure_history import issue_history

            output = Path(args.output).absolute()
            if output.resolve().is_relative_to(paths.root.resolve()) or any(p.is_symlink() for p in output.parents):
                raise SnapshotCheckError('closure_history_destination', '데이터 저장소 외부의 전용 폴더에 새 파일명을 지정하세요.')
            data, result = issue_history(paths)
            with credential_output(output) as stream:
                stream.buffer.write(data)
                stream.buffer.flush()
                os.fsync(stream.fileno())
        elif args.command == 'rehearse-restore':
            result = rehearse_restore(args.archive, **comparison)
        elif args.command == 'restore':
            result = restore_snapshot(args.archive, args.target, **comparison,
                                      confirm_external_closure_review=args.confirm_external_closure_review,
                                      confirm_access_review=args.confirm_access_review)
            result['external_closure_review_confirmed'] = args.confirm_external_closure_review
        elif args.command == 'prune-backups':
            result = prune_snapshots(args.directory, keep=args.keep, apply=args.apply)
        elif args.command == 'python-check':
            from .operations_python import check_configured_python
            result = check_configured_python(config.values)
            print(json.dumps({'ok': result['code'] == 'ok', 'result': result}, ensure_ascii=False))
            return 0 if result['code'] == 'ok' else 2
        elif args.command == 'preflight':
            result = preflight(config)
        elif args.command in {'diagnostics', 'check'}:
            result = OperationsService(paths).diagnostics()
            if args.command == 'check':
                result = check_running(config, result)
        elif args.command in {'register-seat','rotate-seat'}:
            # Reserve the output before issuing a credential to avoid losing it.
            with credential_output(args.output) as stream:
                registry = SeatRegistry(paths.root)
                def deliver(issued):
                    json.dump({'apiUrl': config.values['public_base_url'], 'seatId': issued['seat_id'],
                               'reportToken': issued['report_token']}, stream)
                    stream.flush()
                    os.fsync(stream.fileno())
                if args.command == 'register-seat':
                    registry.register(args.seat_id, args.label, deliver=deliver)
                else:
                    registry.rotate(args.seat_id, deliver=deliver)
            result = {'seat_id': args.seat_id, 'credential_written': True}
        elif args.command == 'revoke-seat':
            result = SeatRegistry(paths.root).revoke(args.seat_id)
        elif args.command == 'set-seat-policy':
            result = SeatRegistry(paths.root).set_policy(args.seat_id, args.cleanup_mode)
        else:
            result = configure(args.directory, api_url=args.api_url, web_url=args.web_url, runner_image=args.runner_image, runtime=args.runtime)
        print(json.dumps({'ok': True, 'result': result}, ensure_ascii=False))
        if args.command == 'preflight' and result['blocking_checks']:
            return 2
        if args.command == 'check' and result['status'] != 'ok':
            return 2
        return 0
    except SnapshotCheckError as exc:
        print(json.dumps({'ok': False, 'error': exc.code, 'message': str(exc)}, ensure_ascii=False))
        return 1
    except (ValueError, OSError, RuntimeError, sqlite3.Error, tarfile.TarError, KeyError, TypeError, EOFError) as exc:
        # Exceptions may embed private data or SQL. Use stable support codes.
        print(json.dumps({'ok': False, 'error': type(exc).__name__, 'message': '운영 명령 실패. 서버 중지·경로·백업 파일·설정 조건을 확인하세요.'}, ensure_ascii=False))
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
