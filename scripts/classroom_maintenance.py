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

PRIOR = {
    25: {'standard': 'f1a8a2fcab94e18daf55cf9b9b25db468907e8970827cd90272c015518642bc3',
         'google': 'd20582e14cb0ff77e2e642dbdfd90e549f47d9b26a327bec9ba661a6fa96f8a4'},
    26: {'standard': '8d670ead4ef095ba1c9944f1c6bd9c2ac3dfd1df0f47e04e433b44519c2adc5a',
         'google': '864a52573de06cdad1c4535cdaef91b1b7bc67e13612aab450ca0409e5bc44a3'},
}
CURRENT = {'standard': '4812eaeec1f5195704a4d8b8b3b47476b5b155c59c0eea5418905d6a8e8a84e6',
           'google': '04182ab4a538a50b748d08c401d08a86515659a687b99d2609a8d6f5f520efe6'}
RECEIPT = {'standard': 'fb3d7d3f53462c78cb2cab72d34cff9493a8f7af412bd05fe94ed05d4df38763',
           'google': 'e1aecb054d071dc45ef344c5506639f81be2413f174c1f05bac3a310336265c7'}
PORTAL = {'standard': '467b8163acfc99372c5ae9152f207d501d84715d876ea26a1720b924582fec65',
          'google': 'a983b76d961416e4647e16f1badb9e175dcd552a2d2020bd65503b35fa566f7d'}
FEEDBACK = {'standard': 'b5e593c91d5c6841294f98f8623cdc800d91b03b9deb4845ee97246ed63e124a',
            'google': 'fc0d82aa61c91c53bd19684c5607975667d5ba76c040ef118b2a7dc105d911ae'}
MANIFESTS = {
    '3191d4629883f3206341924f1837fc8110e45ee9771daea4ea83127b0baf1f04': ('standard', 25),
    '2c44358e2632b62a44f3ce36ef345ca3be02ecdcbfd6f42e6fb77e7cd0619d11': ('google', 25),
    'be189d78e360172b8eb25f039ffb39173cc53a078062af262279c6f5f3d71100': ('standard', 26),
    '6958e88b8d5b6734eca0bfee5ec258ee04e55b4e4656b2f81c26a152764a9949': ('google', 26),
    '273ec31f364a875c21c16a8f7bed535ef259c6c70a158fb451125a0405258f92': ('standard', 27),
    'bd4718bd42316d26ba6b042d76d7ff16e6eb99670d895836445bfa2169f047ea': ('google', 27),
    'fcb8dadeb474ecb85d392d9b7c3daa1b79a34abdc051318aedbae619ded20db7': ('standard', 28),
    'e2a1d0d5f0bd712a7e9a3291bd82a98bb044c44ae6fa7187c25b3273c09927bd': ('google', 28),
    '6b7547719f10dce26aaa53983ab31aaa2c6a544b715365f957131ea0f482d821': ('standard', 29),
    'd6bb85d745188294d7e5bdfb4567aceede64a45fdf45f5a3e3ef043d28c9731d': ('google', 29),
    '268d265aa122676db5a17f5d149c421ee24698cc48ef75145df5d4bdc8c4dd90': ('standard', 30),
    '4a4d071a4075c959c2c886514b1891b817d3c93213e738ffd331292efcc0a661': ('google', 30),
}
TOOLS = {
    'upgrade_release.py': '5cfdf36cea86de4412c2795166ebabac0fd3e9eef58ea33a850f430fd6efcb4d',
    'upgrade_compatibility.py': 'f4b1298ec568fc084ca83e695bd240cfa6ead55a241f522762d9200b46e13938',
}


def read_file(path, limit=1 << 20):
    info = path.lstat()
    if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
            or not 0 < info.st_size <= limit or path.resolve(strict=True) != path):
        raise ValueError('설치 원본과 검증 파일은 링크가 아닌 실제 파일이어야 합니다.')
    return path.read_bytes()


def identify(data):
    digest = sha256(json.dumps(data, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
    if digest not in MANIFESTS:
        raise ValueError('지원하는 R10.49.25, .26, .27, .28, .29, .30 기관 설치본을 확인하세요.')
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
        return identify(json.loads(previous)['source_manifest'])
    return identify(json.loads(read_file(root / 'source/.autograde-source-manifest.json')))


def checked(path, pin, limit=1 << 20):
    data = read_file(path, limit)
    if sha256(data).hexdigest() != pin:
        raise ValueError('파일이 변경됐거나 다른 설치판입니다. 갱신 도구와 서버 압축 파일을 대조하세요.')
    return data


def target_version(data, edition):
    pin = sha256(data).hexdigest()
    for version, pins in ((30, FEEDBACK), (29, PORTAL), (28, RECEIPT), (27, CURRENT)):
        if pin == pins[edition]:
            return version
    raise ValueError('파일이 변경됐거나 다른 설치판입니다. 같은 판의 서버 압축 파일을 대조하세요.')


def check_route(version, target, action, has_backup):
    if target == 30 and version not in (29, 30):
        raise ValueError('먼저 같은 판의 R10.49.29로 갱신하고 기동 상태를 확인하세요.')
    if target == 29 and version not in (28, 29):
        raise ValueError('먼저 같은 판의 R10.49.28로 갱신하고 기동 상태를 확인하세요.')
    if target == 28 and version not in (27, 28):
        raise ValueError('먼저 같은 판의 R10.49.27로 갱신하고 기동 상태를 확인하세요.')
    if target < version:
        raise ValueError('이 도구는 이전 버전으로 내릴 수 없습니다. 현재 버전용 갱신 도구를 확인하세요.')
    if action == 'upgrade' and version != target and not has_backup:
        raise ValueError('중지 후 받은 최신 백업의 --backup과 --backup-sha256이 필요합니다.')


def stage(bundle, edition, tmp):
    # Only unpack the exact reviewed bytes. Never modify the two release trees.
    data = read_file(bundle / 'server' / (edition + '.tar.gz'), 16 << 20)
    target = target_version(data, edition)
    if target != 30:
        raise ValueError('R10.49.30용 도구와 같은 ZIP에 포함된 서버 압축 파일을 사용하세요.')
    with tarfile.open(fileobj=BytesIO(data), mode='r:gz') as archive:
        archive.extractall(tmp, filter='data')
    source = tmp / 'Autograde-Institution-Python/source'
    if identify(json.loads(read_file(source / '.autograde-source-manifest.json'))) != (edition, target):
        raise ValueError('대상 서버와 설치판이 다릅니다.')
    support = tmp / 'maintenance/scripts'
    deploy = support / 'deploy'
    deploy.mkdir(parents=True)
    for name in ('deploy.py', 'supervisor.py', 'deployment_config.py', 'upgrade_backup.py', 'upgrade_schema.py'):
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
        root = args.root.absolute()
        edition, version = installed(root, args.action)
        extra = []
        if args.backup is not None or args.backup_sha256 is not None:
            if args.action != 'upgrade' or not args.backup or not args.backup_sha256:
                raise ValueError('upgrade에 --backup과 --backup-sha256을 함께 지정하세요.')
            extra = ['--backup', args.backup.absolute(), '--backup-sha256', args.backup_sha256]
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
            print(json.dumps(reply, ensure_ascii=False))
            return 0
    except (OSError, ValueError, TypeError, KeyError, RecursionError, tarfile.TarError) as exc:
        message = str(exc) if type(exc) is ValueError else '설치 경로, 권한, 압축 파일과 전환 기록을 확인하세요.'
        print(json.dumps({'ok': False, 'message': message}, ensure_ascii=False), file=sys.stderr)
        return 1


if __name__ == '__main__':
    os.umask(0o077)
    raise SystemExit(main())
