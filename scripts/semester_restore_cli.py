"""분리한 현재 수업 사본과 백업을 대조합니다. 원래 설치의 파일을 덮어쓰지 않습니다."""
from argparse import ArgumentParser
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import sqlite3
import sys
import tarfile
from tempfile import TemporaryDirectory
from zipfile import BadZipFile, ZipFile


# Both server editions include this identical wheel. The standalone tool never
# edits the installed application, the package or the preserved database.
SERVER_SHA = '90d2eaee62b5d16bfa2c718f9be7925098ce629c8b743e6ef0668ab7f16e5052'
WHEEL_SHA = '3f7dfed0ae3b32a9cf3df599a949088289ae1726bb1c681efac3fa151c0f151f'
GUARD_SHA = 'cdaffec6d472043246212b1d742593fb3cb2717a4119e5ca21f8ff785a0fc726'


def checked(path, digest, limit):
    if path.resolve(strict=True) != path or not path.is_file() or path.stat().st_size > limit:
        raise ValueError
    body = path.read_bytes()
    if sha256(body).hexdigest() != digest:
        raise ValueError
    return body


def prepare(kit, stage):
    server = checked(kit / 'server/standard.tar.gz', SERVER_SHA, 16 << 20)
    guard = checked(kit / 'scripts/restore_students.py', GUARD_SHA, 1 << 20)
    with tarfile.open(fileobj=BytesIO(server), mode='r:gz') as archive:
        [entry] = (item for item in archive if item.name.endswith('.whl'))
        data = archive.extractfile(entry).read()
    if sha256(data).hexdigest() != WHEEL_SHA:
        raise ValueError
    # The receipt verifier reads the original grader files by physical path.
    with ZipFile(BytesIO(data)) as wheel:
        for name in wheel.namelist():
            if name.startswith('autograde/'):
                wheel.extract(name, stage)
    (stage / 'autograde/restore_students.py').write_bytes(guard)


def main():
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('action', choices=('rehearse-restore', 'restore'))
    parser.add_argument('archive', type=Path)
    parser.add_argument('--sha256', required=True)
    parser.add_argument('--compare-data-root', required=True, type=Path)
    parser.add_argument('--target', type=Path)
    args = parser.parse_args()
    if ((args.action == 'restore') != (args.target is not None)):
        parser.error('실제 복원에만 원래 데이터 경로를 --target으로 지정하세요.')
    if (sys.version_info[:2] != (3, 12) or not sys.flags.isolated or not sys.dont_write_bytecode
            or not hasattr(os, 'geteuid') or os.geteuid() == 0):
        parser.error('설치 소유자 계정과 설치본의 Python 3.12 -IB를 사용하세요.')
    with TemporaryDirectory(prefix='ag-restore-tool-') as temporary:
        stage = Path(temporary).resolve()
        try:
            prepare(Path(__file__).resolve().parent, stage)
        except (OSError, ValueError, BadZipFile, tarfile.TarError, EOFError):
            print(json.dumps(dict(ok=False, error='restore_tool_mismatch',
                message='복원 도구와 같은 ZIP의 표준판 원본 및 검사 파일을 확인하세요.'), ensure_ascii=False))
            return 1
        sys.path.insert(0, str(stage))
        try:
            return run(args, stage)
        finally:
            sys.path.remove(str(stage))


def run(args, stage):
    from autograde import deployment_backup as snapshots, restore_students
    from autograde.backup_integrity import SnapshotCheckError

    if not all(Path(module.__file__).parent.parent == stage
               for module in (restore_students, snapshots)):
        raise SystemExit('검증된 복원 도구를 사용하세요.')
    try:
        options = dict(sha256=args.sha256, compare_data_root=args.compare_data_root)
        if args.action == 'restore':
            result = snapshots.restore_snapshot(args.archive, args.target, **options)
        else:
            result = snapshots.rehearse_restore(args.archive, **options)
    except SnapshotCheckError as exc:
        response = dict(ok=False, error=exc.code, message=str(exc))
    except (sqlite3.Error, OSError, ValueError, RuntimeError, tarfile.TarError, EOFError):
        response = dict(ok=False, error='restore_not_ready',
                        message='서버를 중지하고 보존한 원본 사본, 백업 파일과 검사값, 복원 위치를 확인하세요.')
    else:
        response = dict(ok=True, result=result)
    print(json.dumps(response, ensure_ascii=False))
    return 0 if response['ok'] else 1


if __name__ == '__main__':
    os.umask(0o077)
    raise SystemExit(main())
