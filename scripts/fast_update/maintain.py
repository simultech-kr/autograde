"""Offline Python classroom maintenance. Run as python3.12 -ISB maintain.py."""
import argparse
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import re
import sqlite3
import stat
import subprocess
import sys
import tarfile
import tempfile

# Filled once by the packager, never read from an operator-supplied manifest.
TARGET = {}
MANIFESTS = {}
TOOLS = {}


def read_file(path, limit=1 << 20):
    info = path.lstat()
    if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
            or not 0 < info.st_size <= limit or path.resolve(strict=True) != path):
        raise ValueError('설치 원본과 검증 파일은 링크가 아닌 실제 파일이어야 합니다.')
    return path.read_bytes()


def identify(data):
    digest = sha256(json.dumps(data, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
    if digest not in MANIFESTS:
        raise ValueError('지원하는 R10.49.45 또는 R10.49.46 기관 설치본을 확인하세요.')
    return MANIFESTS[digest]


def installed(root, action):
    if root.resolve(strict=True) != root or not root.is_dir():
        raise ValueError('기관 설치 폴더의 실제 절대 경로를 지정하세요.')
    config = json.loads(read_file(root / 'deployment.json'))
    if not isinstance(config, dict) or config.get('install_dir') != str(root):
        raise ValueError('설치 기록과 실제 경로가 다릅니다.')
    journal = root / 'run/upgrade.json'
    if os.path.lexists(journal):
        if action != 'recover-upgrade':
            raise ValueError('전환 기록이 남아 있습니다. 서버를 중지하고 recover-upgrade를 실행하세요.')
        # A crash between the two renames can leave root/source absent.
        saved = json.loads(read_file(journal))
        slot = saved['outgoing']
        if not isinstance(slot, str) or not re.fullmatch('[0-9a-f]{32}', slot):
            raise ValueError('중단된 전환 기록을 확인하세요.')
        previous = read_file(root / 'releases' / slot / 'installation.json')
        if sha256(previous).hexdigest() != saved['record_sha256']:
            raise ValueError('보관된 설치 기록이 변경됐습니다.')
        edition, version = identify(json.loads(previous)['source_manifest'])
        if version != 45:
            raise ValueError('이 도구는 R10.49.45에서 시작한 갱신만 복구할 수 있습니다.')
        return edition, version
    return identify(json.loads(read_file(root / 'source/.autograde-source-manifest.json')))


def checked(path, pin, limit=1 << 20):
    data = read_file(path, limit)
    if sha256(data).hexdigest() != pin:
        raise ValueError('파일이 변경됐거나 다른 설치판입니다. 갱신 도구와 서버 압축 파일을 대조하세요.')
    return data


def target_version(data, edition):
    if sha256(data).hexdigest() != TARGET.get(edition):
        raise ValueError('같은 갱신 ZIP 안에 있는 동일한 판의 서버 압축 파일을 확인하세요.')
    return 46


def check_route(version, target, action, has_backup):
    if action == 'rollback-plan':
        raise ValueError('이전 버전 복귀 불가 · 중단 기록이 남은 경우에만 recover-upgrade를 사용하세요.')
    if type(version) is not int or type(target) is not int or version not in (45, 46) or target != 46:
        raise ValueError('먼저 같은 판의 R10.49.45을 설치하고 수업과 백업을 확인하세요.')
    if action == 'upgrade' and version != target and not has_backup:
        raise ValueError('중지 후 받은 최신 백업의 --backup과 --backup-sha256이 필요합니다.')


def stage(bundle, edition, tmp):
    # Only unpack the exact reviewed bytes. Never modify the two release trees.
    data = read_file(bundle / 'server' / (edition + '.tar.gz'), 16 << 20)
    target = target_version(data, edition)
    if target != 46:
        raise ValueError('R10.49.46용 도구와 같은 ZIP에 포함된 서버 압축 파일을 사용하세요.')
    with tarfile.open(fileobj=BytesIO(data), mode='r:gz') as archive:
        archive.extractall(tmp, filter='data')
    source = tmp / 'Autograde-Institution-Python/source'
    if identify(json.loads(read_file(source / '.autograde-source-manifest.json'))) != (edition, target):
        raise ValueError('대상 서버와 설치판이 다릅니다.')
    support = tmp / 'maintenance/scripts'
    deploy = support / 'deploy'
    deploy.mkdir(parents=True)
    for name in ('deploy.py', 'supervisor.py', 'deployment_config.py', 'upgrade_schema.py'):
        (deploy / name).write_bytes(read_file(source / 'scripts/deploy' / name))
    for name, digest in TOOLS.items():
        (deploy / name).write_bytes(checked(bundle / 'scripts/deploy' / name, digest))
    vendor = 'next_semver_rebuild.py'
    (support / vendor).write_bytes(read_file(source / 'scripts' / vendor))
    return deploy / 'deploy.py', source, target


def result_line(run):
    # npm and the Python installer share stdout with the deployment CLI.
    # Only its final line is the response. A missing receipt after a possible
    # commit requires a new plan, never an automatic retry.
    lines = (run.stderr if run.returncode else run.stdout).splitlines()
    try:
        reply = json.loads(lines[-1])
        if (isinstance(reply, dict) and reply.get('ok') is (run.returncode == 0)
                and (isinstance(reply.get('message'), str) if run.returncode
                     else isinstance(reply.get('result'), dict))):
            return reply
    except (ValueError, IndexError):
        pass
    raise ValueError('전환 결과를 읽지 못했습니다. 다시 적용하기 전에 upgrade-plan으로 현재 설치를 확인하세요.')


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('--root', required=True, type=Path)
    parser.add_argument('action', choices=['upgrade-plan', 'upgrade', 'rollback-plan', 'recover-upgrade'],
                        nargs='?', default='upgrade-plan')
    parser.add_argument('--backup', type=Path)
    parser.add_argument('--backup-sha256')
    args = parser.parse_args(argv)
    try:
        if sys.version_info[:2] != (3, 12) or sqlite3.sqlite_version_info < (3, 37):
            raise ValueError('Python 3.12와 SQLite 3.37 이상이 필요합니다.')
        if os.geteuid() == 0:
            raise ValueError('설치 소유자 계정으로 실행하세요.')
        if not args.root.is_absolute():
            raise ValueError('기관 설치 폴더의 실제 절대 경로를 지정하세요.')
        root = args.root.absolute()
        edition, version = installed(root, args.action)
        extra = []
        if args.backup is not None or args.backup_sha256 is not None:
            if args.action != 'upgrade' or not args.backup or not args.backup_sha256:
                raise ValueError('upgrade에 --backup과 --backup-sha256을 함께 지정하세요.')
            backup = args.backup.absolute()
            if backup.is_relative_to(root) or backup.resolve(strict=True) != backup or not backup.is_file():
                raise ValueError('설치 폴더 밖에 저장한 백업 파일의 실제 경로를 확인하세요.')
            extra = ['--backup', backup, '--backup-sha256', args.backup_sha256]
        bundle = Path(__file__).resolve().parent
        # Keep the private staging tree outside the installation and its backups.
        parent = Path(tempfile.gettempdir()).resolve(strict=True)
        if any(p.samefile(root) for p in (parent, *parent.parents, bundle, *bundle.parents)):
            raise ValueError('갱신 도구와 임시 폴더를 기존 설치 폴더 밖에 두세요.')
        with tempfile.TemporaryDirectory(dir=parent) as work:
            tool, source, target = stage(bundle, edition, Path(work))
            check_route(version, target, args.action, bool(extra))
            cmd = [sys.executable, '-ESB', tool, args.action, '--profile', root / 'deployment.json',
                   '--source-root', source, *extra]
            run = subprocess.run(cmd, cwd=work, capture_output=True)
            reply = result_line(run)
            if run.returncode:
                print(json.dumps(reply, ensure_ascii=False), file=sys.stderr)
                return 1
            reply['result'].update(edition=edition, inspected_version=f'R10.49.{version}')
            result = reply['result']
            actual_edition, actual = installed(root, 'upgrade-plan')
            expected = {'upgraded': 46, 'up-to-date': 46, 'upgrade-available': 45,
                        'previous-restored': 45, 'switch-completed': 46, 'no-pending-upgrade': version}
            if actual_edition != edition or actual != expected.get(result.get('status')):
                raise ValueError('전환 결과와 현재 설치가 다릅니다. upgrade-plan을 다시 실행하세요.')
            result.update(installed_version=f'R10.49.{actual}', requested_version=f'R10.49.{target}')
            if result.get('status') in ('upgrade-available', 'upgraded', 'up-to-date'):
                result.setdefault('next_steps', []).append('기존 Nginx와 수업 설정은 그대로 유지됩니다. 기관 시험망에서 기동과 접속을 확인하세요.')
            if result.get('status') == 'upgraded':
                result['next_steps'].append('기존 과제에서 임시본·제출·성적표를 확인하고 모의 학생으로 재제출한 뒤 새 버전으로 백업하세요.')
            print(json.dumps(reply, ensure_ascii=False))
            return 0
    except (OSError, ValueError, TypeError, KeyError, RecursionError, tarfile.TarError) as exc:
        message = str(exc) if type(exc) is ValueError else '설치 경로, 권한, 압축 파일과 전환 기록을 확인하세요.'
        print(json.dumps({'ok': False, 'message': message}, ensure_ascii=False), file=sys.stderr)
        return 1


if __name__ == '__main__':
    os.umask(0o077)
    raise SystemExit(main())
