"""Offline release changes for an institutional Python installation.

The maintenance journal lives outside both replaceable directories. Neither
transition nor recovery installs a database or regenerates customer settings.
"""
from contextlib import ExitStack, closing, contextmanager
from datetime import datetime, timezone
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import selectors
import shutil
import sqlite3
import stat
import subprocess
import sys
import time
import uuid
import zipfile
import zlib

from supervisor import web_environment
from upgrade_compatibility import _server as _wheel_payload, check_compatibility

PARTS = ('source', '.venv')
RECORD = 'installation.json'
JOURNAL = 'run/upgrade.json'
BACKUP_ERROR = ('backup_mismatch · 현재 설치의 최신 백업과 설정·수업 자료가 일치하는지 확인하세요. '
                '모든 작업을 멈추고 backup을 다시 실행한 뒤 새 파일과 SHA-256을 사용하세요.')
# Exact recipe files understood by the reviewed R9.5 grader. A digest of
# individual components would allow an unreviewed combination of versions.
_R95_RECIPES = frozenset({
    '71aceb03be129fcb69ec44dddaa53347adde7d394c572a5188042e72ea66acdb',
    'bbdc61686d32e90f44446a8bab2f14ce7ecdd40df0f2f630b402518eff9b92b2',
    'c7210cec5ae8a7d45741b6a2a228d6215eba0c6d2e1bd3364943d11a1498bd74',
    '0b775ee41a748605939e07544c29d303e96453678ce62702dbd838149afdbbb8',
    '8ab6cbb477fc6fd9257f1e2411be28d89dc8834b8ddc8405aa310458714b1a14',
})
# R10.47 accepts the exact combined-probe recipe in addition to the five
# older recipes. It cannot grade assignments created by the R10.48 writer.
_RECIPES_BY_TARGET = {
    'R9.5': _R95_RECIPES,
    'R10.47': _R95_RECIPES | {'1b1e694f98b595f6d6423b3dc0fd7d384a21ab74a4c2ad9c4ef467abfca34bc2'},
}
_FIXED_ENTRYPOINT = b'# autograde fixed stdio OCI recipe v1\nraise RuntimeError("fixed_stdio_backend_required")\n'
_RECIPE_ERROR = ('incompatible_grading_recipe · {target}에서 채점할 수 없는 과제 또는 제출 기록이 있습니다. '
                 '현재 버전을 유지하고 이 채점 규칙을 지원하는 배포본으로 전환하세요.')
_STATE_ERROR = ('grading_recipe_unverified · {target} 전환 전 채점 규칙을 확인하지 못했습니다. '
                '서비스와 작업자를 중지하고 수업 DB와 채점 파일의 상태를 확인하세요.')


def _folder(path, *, private=False):
    if (not path.is_dir() or path.resolve(strict=True) != path or
            (private and (path.stat().st_uid != os.getuid() or path.stat().st_mode & 0o077))):
        raise ValueError('서비스 계정의 실제 설치·보관 폴더와 권한을 확인하세요.')
    return path


def _regular(path):
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or path.resolve(strict=True) != path:
        raise ValueError('일반 파일만 사용하세요. 링크된 파일은 처리할 수 없습니다.')
    return path


def _read(path):
    data = json.loads(_regular(path).read_bytes())
    if not isinstance(data, dict):
        raise ValueError('설치 기록이 손상되었습니다.')
    return data


def _slot(root, key):
    if not isinstance(key, str) or not re.fullmatch('[a-f0-9]{32}', key):
        raise ValueError('보관한 프로그램의 위치를 확인할 수 없습니다.')
    return _folder(root / 'releases' / key, private=True)


def _hash(path):
    digest = hashlib.sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(chunk)
    return digest.hexdigest()


def _fingerprint(slot):
    """Cover the actual built artifacts, including the targets of npm shim links."""
    digest = hashlib.sha256()

    def add(path):
        info = path.lstat()
        mode = info.st_mode
        if stat.S_ISLNK(mode):
            content = os.readlink(path)
        elif stat.S_ISREG(mode):
            content = _hash(path)
        elif stat.S_ISDIR(mode):
            content = ''
        else:
            raise ValueError('보관할 수 없는 실행 파일 유형입니다.')
        digest.update(json.dumps([str(path.relative_to(slot)), mode, content]).encode() + b'\n')
        if stat.S_ISDIR(mode):
            for item in sorted(path.iterdir()):
                add(item)
    for name in (*PARTS, RECORD):
        add(slot / name)
    return digest.hexdigest()


@contextmanager
def _lock(path, *, create=False):
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
    with os.fdopen(os.open(path, flags | (os.O_CREAT if create else 0), 0o600), 'rb') as handle:
        info = os.fstat(handle.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_uid != os.getuid():
            raise ValueError('서비스 계정 소유의 잠금 파일을 확인하세요.')
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise ValueError('서버·채점 작업·설정 편집을 중지하고 다시 시도하세요.') from None
        if not os.path.samestat(info, path.lstat()):
            raise ValueError('작업 도중 잠금 파일이 변경되었습니다.')
        yield handle.fileno()


@contextmanager
def _maintenance(tool, root, profile, *, create_lock=True):
    with ExitStack() as locks:
        # This lock spans metadata replacement, unlike a lock on installation.json.
        guard = locks.enter_context(_lock(root / 'run/supervisor.lock', create=create_lock))
        for name in (RECORD, 'deployment.json', 'pilot.csv'):
            locks.enter_context(_lock(root / name))
        if _read(root / 'deployment.json') != profile:
            raise ValueError('운영 중인 설치의 deployment.json을 사용하세요.')
        for path in sorted((root / 'data').glob('.autograde-platform-*.lock')):
            locks.enter_context(_lock(path))
        tool._check_listener_ports((18080, 18081, 18082))
        # If the installer is killed, allow a pip/npm process already writing
        # the runtime to finish before a new process can recover that path.
        token = tool.MAINTENANCE_FD.set(guard)
        try:
            yield
        finally:
            tool.MAINTENANCE_FD.reset(token)


class _UnsupportedRecipe(ValueError):
    """This course needs a later fixed-stdio grader to remain executable."""


def _legacy_assessment(data, value, expected, *, bundle, target):
    path = Path(value)
    if (str(path) != value or not path.is_relative_to(data) or path == data or '..' in path.parts
            or not re.fullmatch('sha256:[a-f0-9]{64}', expected)):
        raise ValueError
    if bundle and (path.parent != data / 'instructor-inputs/assessment'
                   or not re.fullmatch('[a-f0-9]{64}', path.name)):
        raise ValueError
    entry = _regular(_folder(path) / 'grade.py')
    with entry.open('rb') as stream:
        fixed = stream.read(len(_FIXED_ENTRYPOINT) + 1) == _FIXED_ENTRYPOINT
    recipe = path / 'fixed-stdio.json'
    if not fixed and not os.path.lexists(recipe):
        # Custom OCI graders have no fixed recipe. The existing backup check
        # verifies the complete registered tree before a switch can commit.
        return
    if (not fixed or {p.name for p in path.iterdir()} != {entry.name, recipe.name}
            or _regular(recipe).stat().st_size > 1024):
        raise ValueError
    if _hash(recipe) not in _RECIPES_BY_TARGET[target]:
        raise _UnsupportedRecipe(_RECIPE_ERROR.format(target=target))
    # Match WorkspaceBuilder's tree binding for this exact two-file format.
    # A valid old recipe swapped in at a newer receipt's path must not pass.
    digest = hashlib.sha256(b'autograde-instructor-tree-v1\0')
    for item in (recipe, entry):
        info = item.stat()
        digest.update(b'F\0' + item.name.encode('ascii'))
        digest.update(b'\0X\0' if info.st_mode & 0o111 else b'\0-\0')
        digest.update(str(info.st_size).encode('ascii') + b'\0' + item.read_bytes() + b'\0')
    if expected != 'sha256:' + digest.hexdigest():
        raise ValueError


@contextmanager
def _offline_state(root):
    """Read committed state only, under the maintenance locks, without creating sidecars."""
    data = _folder(root / 'data', private=True)
    database = _regular(data / 'state.sqlite3')
    for suffix in ('-wal', '-journal', '-shm'):
        path = database.with_name(database.name + suffix)
        if os.path.lexists(path) and _regular(path).stat().st_size and suffix != '-shm':
            raise ValueError
    with closing(sqlite3.connect(database.as_uri() + '?mode=ro&immutable=1', uri=True)) as db:
        db.execute('PRAGMA trusted_schema=OFF')
        db.execute('PRAGMA query_only=ON')
        yield db, data


def _verify_legacy_recipes(root, *, target='R9.5'):
    """Only under the offline maintenance locks. Never scan student files."""
    try:
        with _offline_state(root) as (db, data):
            # Validation registers the draft as a ready=0 release before
            # grading. Include these, archived assignments and immutable
            # receipts independently of current visibility/grades.
            # Purged courses and orphaned materializations have no references.
            for releases, receipts in (('bundle_assignment_releases', 'bundle_submission_receipts'),
                                       ('platform_assignments', 'submission_receipts')):
                tables = db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name IN (?,?)",
                                    (releases, receipts)).fetchall()
                if len(tables) != 2:
                    raise ValueError
                for value, expected in db.execute(
                        f'SELECT assessment_path,assessment_digest FROM {releases} UNION '
                        f'SELECT assessment_path,assessment_digest FROM {receipts}'):
                    _legacy_assessment(data, value, expected, bundle=releases.startswith('bundle_'), target=target)
    except _UnsupportedRecipe:
        raise
    except (OSError, TypeError, ValueError, RuntimeError, sqlite3.Error):
        raise ValueError(_STATE_ERROR.format(target=target)) from None


_FEEDBACK_ERROR = ('student_feedback_unverified · R10.23에서 학생에게 공개되는 결과의 범위를 확인할 수 없습니다. '
                   '현재 버전을 유지하고 서버·채점 작업자의 종료 여부, 백업, 공개 시각과 제출 기록을 확인하세요.')


def _feedback_object(pairs):
    values = dict(pairs)
    if len(values) != len(pairs):
        raise ValueError
    return values


def _verify_legacy_feedback(root):
    """R10.23 must never reveal a grade suppressed by the R10.27 reader.

    Check retained public receipts, not the most recent hundred visible in
    the UI. The two pinned backends have identical writers and schema.
    Do not read source files, unpublished grades or score-only documents.
    """
    try:
        with _offline_state(root) as (db, _):
            tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if not {'bundle_submission_requests', 'bundle_submission_results', 'bundle_submission_receipts',
                    'bundle_assignment_releases'}.issubset(tables):
                raise ValueError
            deleted = ("AND NOT EXISTS (SELECT 1 FROM instructor_assignment_deletions d "
                       "WHERE d.assignment_id=a.assignment_id)") if 'instructor_assignment_deletions' in tables else ''
            visible = ("AND a.assignment_id NOT IN (SELECT published_assignment_id FROM instructor_assignment_drafts "
                       "WHERE published_assignment_id IS NOT NULL AND deleted_at IS NOT NULL)"
                       if 'instructor_assignment_drafts' in tables else '')
            fmt = '%Y-%m-%dT%H:%M:%S.%fZ'
            now = datetime.now(timezone.utc).strftime(fmt)
            rows = db.execute(f"""
                SELECT g.submission_id, t.result_policy, g.published_at,
                       (g.created_at<=g.published_at AND g.published_at<=? AND r.updated_at=g.published_at
                        AND t.accepted_at<=g.created_at AND r.source_digest=t.source_digest
                        AND r.source_size_bytes=t.source_size_bytes AND g.source_digest=t.source_digest
                        AND g.max_score=t.max_score AND a.max_score=t.max_score AND a.release_id=t.release_id
                        AND a.assignment_key=t.assignment_key AND a.result_policy=t.result_policy
                        AND typeof(g.score) IN ('real','integer') AND typeof(g.max_score) IN ('real','integer')
                        AND g.max_score>0 AND g.max_score<1e999 AND g.score BETWEEN 0 AND g.max_score
                        AND (t.result_policy IN ('immediate','manual','score_only') OR
                             (t.result_policy='after_deadline' AND t.due_at<=a.due_at AND a.due_at<=g.published_at))
                        {visible})
                FROM bundle_submission_results g
                JOIN bundle_submission_requests r ON r.submission_id=g.submission_id AND r.student_id=g.student_id
                JOIN bundle_submission_receipts t ON t.submission_id=r.submission_id
                    AND t.student_id=r.student_id AND t.assignment_id=r.assignment_id
                JOIN bundle_assignment_releases a ON a.assignment_id=r.assignment_id AND a.course_key=t.course_key
                WHERE r.state='published' AND g.published_at IS NOT NULL AND a.active=1 AND a.ready=1 {deleted}
                """, (now,))
            for sid, policy, published, allowed in rows:
                if not allowed or datetime.strptime(published, fmt).strftime(fmt) != published:
                    raise ValueError
                if policy == 'score_only':
                    continue
                data = db.execute("""
                    SELECT CAST(rubric_json AS BLOB), CAST(diagnostics_json AS BLOB)
                    FROM bundle_submission_results WHERE submission_id=?
                      AND typeof(rubric_json)='text' AND typeof(diagnostics_json)='text'
                      AND length(CAST(rubric_json AS BLOB))+length(CAST(diagnostics_json AS BLOB))<=524288
                      AND json_valid(rubric_json) AND json_valid(diagnostics_json)
                    """, (sid,)).fetchone()
                if data is None:
                    raise ValueError
                for raw, expected in zip(data, (dict, list)):
                    if not isinstance(json.loads(raw.decode('utf-8'), object_pairs_hook=_feedback_object), expected):
                        raise ValueError
    except (OSError, TypeError, ValueError, RuntimeError, OverflowError, sqlite3.Error):
        raise ValueError(_FEEDBACK_ERROR) from None


def _verify_backup(root, args, release):
    archive = args.backup
    if (not archive or not re.fullmatch('[0-9a-fA-F]{64}', args.backup_sha256 or '')
            or any(archive.absolute().is_relative_to(root / name) for name in (*PARTS, 'data', 'releases'))):
        raise ValueError(BACKUP_ERROR)
    try:
        result = subprocess.run([root / '.venv/bin/python', '-IB', Path(__file__).with_name('upgrade_backup.py'),
            '--root', root, '--backup', _regular(archive.absolute()), '--backup-sha256', args.backup_sha256,
            '--release-id', release], capture_output=True, timeout=7200)
        report = json.loads(result.stdout)
        if not result.returncode and report.get('verified') is True:
            return report['snapshot_id']
        if (re.fullmatch('[a-z_]{1,64}', report.get('code', '')) and
                isinstance(report.get('message'), str) and report['message']):
            # The backup checker only emits fixed, operator-facing messages.
            raise RuntimeError(f"backup_mismatch · {report['code']} · {report['message']}")
        raise ValueError(BACKUP_ERROR)
    except (ValueError, OSError, KeyError, TypeError, AttributeError, subprocess.SubprocessError):
        raise ValueError(BACKUP_ERROR) from None


def _verify_installed_package(directory):
    """Compare actual package files to the release wheel without running that Python.

    An archived venv has launchers pointing at the original installation. Reading
    it in place also works during recovery, when no service can safely start.
    """
    try:
        wheel = _wheel_payload(_folder(directory / 'source'))
        expected = {name: digest for name, digest in wheel.items() if name.startswith('autograde/')}
        if 'autograde/__init__.py' not in expected:
            raise ValueError()
        lib = _folder(directory / '.venv/lib')
        python, = [entry for entry in lib.iterdir() if re.fullmatch(r'python3\.\d+t?', entry.name)]
        site = _folder(python / 'site-packages')
        package = _folder(site / 'autograde')
        directories = {parent.as_posix() for name in expected for parent in Path(name).parents}
        directories.update((Path(name).parent / '__pycache__').as_posix()
                           for name in expected if name.endswith('.py'))
        # pip and the interpreter can add bytecode for a packaged Python file.
        # Do not skip the cache tree wholesale: reject links, nested directories,
        # orphaned bytecode, executable sources and other untracked files.
        tag = python.name.removeprefix('python').replace('.', '').removesuffix('t')
        bytecode = re.compile(r'(.+)\.cpython-' + tag + r'(?:\.opt-[12])?\.pyc')
        seen = set()

        def visit(folder):
            for path in folder.iterdir():
                name = path.relative_to(site).as_posix()
                info = path.lstat()
                if stat.S_ISDIR(info.st_mode):
                    if name not in directories:
                        raise ValueError()
                    visit(path)
                elif not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                    raise ValueError()
                elif folder.name == '__pycache__':
                    match = bytecode.fullmatch(path.name)
                    if not match or (folder.parent / (match[1] + '.py')).relative_to(site).as_posix() not in expected:
                        raise ValueError()
                else:
                    if name not in expected or info.st_size > 32 * 1024 * 1024 or _hash(path) != expected[name]:
                        raise ValueError()
                    seen.add(name)

        visit(package)
        if seen != expected.keys():
            raise ValueError()
    except (OSError, RuntimeError, ValueError, EOFError, zipfile.BadZipFile, zlib.error):
        raise ValueError('설치된 .venv의 Autograde 파일과 배포본의 서버 wheel이 일치하지 않습니다. '
                         '운영 담당자에게 프로그램 파일과 수업 예제의 복구를 요청하세요.') from None


def _release(tool, profile, directory):
    state = _read(directory / RECORD)
    source = _folder(directory / 'source')
    _folder(directory / '.venv/bin')
    _regular(source / tool.EXPORT_MANIFEST)
    manifest = tool.source_files(source, installed_snapshot=True)
    if (state.get('status') != 'installed' or manifest != state.get('source_manifest')
            or state.get('release_id') != tool.release_id(profile, manifest) or not tool._server_wheel(manifest)):
        raise ValueError('기존 기관 설치 기록과 프로그램 파일이 일치하지 않습니다.')
    _verify_installed_package(directory)
    return state


def _recipe_target(compatibility):
    if compatibility.get('requires_legacy_recipe_check'):
        return 'R9.5'
    if compatibility.get('requires_r1047_recipe_check'):
        return 'R10.47'
    return None


def _verify_downgrade(root, compatibility):
    if compatibility.get('requires_feedback_check'):
        _verify_legacy_feedback(root)
    if target := _recipe_target(compatibility):
        _verify_legacy_recipes(root, target=target)


def _plan(tool, root, profile, args):
    tool.installed(profile)
    state = _release(tool, profile, root)
    if args.command in ('rollback', 'rollback-plan'):
        saved = state.get('previous')
        if not isinstance(saved, dict):
            raise ValueError('되돌릴 이전 버전이 없습니다.')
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
    target_id = tool.release_id(profile, manifest)
    current = state['release_id']
    report = dict(status='up-to-date' if target_id == current else 'upgrade-available',
                  current_release=current, target_release=target_id,
                  compatibility=check_compatibility(root / 'source', source),
                  free_bytes=shutil.disk_usage(root).free, will_change=False,
                  backup_required=target_id != current, started=False)
    compatibility = report['compatibility']
    if args.command == 'rollback-plan':
        report['backup_verified'] = False
        if target_id != current:
            report['status'] = 'rollback-available'
            report['next_steps'] = ['현재 버전의 백업 생성', '백업 SHA-256 별도 기록', 'rollback']
    # A normal upgrade plan is allowed online. Read-only downgrade checks and
    # rollback plans never create locks. Actual switches already hold them.
    recipe_target = _recipe_target(compatibility)
    if args.command == 'upgrade-plan' and (compatibility.get('requires_feedback_check') or recipe_target):
        if not os.path.lexists(root / 'run/supervisor.lock'):
            raise ValueError(_FEEDBACK_ERROR if compatibility.get('requires_feedback_check') else
                             _STATE_ERROR.format(target=recipe_target))
        with _maintenance(tool, root, profile, create_lock=False):
            _verify_downgrade(root, compatibility)
    else:
        _verify_downgrade(root, compatibility)
    return report, state, source, manifest


def _sync(path):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _publish(tool, path, content):
    tool.write_json(path, content)
    _sync(path)
    _sync(path.parent)


def _move(source, destination):
    _folder(source)
    if os.path.lexists(destination):
        raise ValueError('이미 있는 실행 경로는 덮어쓸 수 없습니다.')
    source.rename(destination)
    _sync(destination.parent)
    _sync(source.parent)


def _id(path):
    info = _folder(path).stat()
    return [info.st_dev, info.st_ino]


def _recover(tool, root, profile):
    """Idempotent across interruption of any individual rename, even during recovery."""
    pending = root / JOURNAL
    if not os.path.lexists(pending):
        return dict(status='no-pending-upgrade', started=False)
    log = _read(pending)
    if log.get('schema') != 'autograde.release-switch.v1' or log.get('root') != str(root):
        raise ValueError('전환 기록이 현재 설치와 다릅니다. 서비스 시작을 중단하세요.')
    outgoing = _slot(root, log.get('outgoing'))
    incoming = _slot(root, log.get('incoming'))
    prior = _read(outgoing / RECORD)
    if (incoming == outgoing or _hash(outgoing / RECORD) != log.get('record_sha256')
            or prior.get('status') != 'installed' or prior.get('release_id') != log.get('current_release')):
        raise ValueError('이전 버전의 설치 기록을 확인할 수 없습니다.')
    active = _read(root / RECORD)
    if active.get('last_switch') == outgoing.name and active.get('status') == 'installed':
        # installation.json is the commit point. A crash after its atomic
        # replacement must not undo a successful switch or touch newer work.
        if _release(tool, profile, root)['release_id'] != log.get('target_release'):
            raise ValueError('전환한 버전을 확인할 수 없습니다.')
        status = 'switch-completed'
    else:
        if active != prior and active != {'status': 'switching', 'transaction': outgoing.name}:
            raise ValueError('전환 도중 설치 기록이 변경됐습니다. 수동 확인이 필요합니다.')
        for name in PARTS:
            parked = outgoing / name
            original = parked if os.path.lexists(parked) else root / name
            if _id(original) != log.get('original', {}).get(name):
                raise ValueError('원래 프로그램 위치를 확인할 수 없습니다.')
        for name in PARTS:
            parked = outgoing / name
            if parked.exists():
                if os.path.lexists(root / name):
                    _move(root / name, incoming / name)
                _move(parked, root / name)
        if tool.source_files(root / 'source', installed_snapshot=True) != prior.get('source_manifest'):
            raise ValueError('복구할 프로그램의 원본 파일과 해시가 일치하지 않습니다.')
        _verify_installed_package(root)
        _publish(tool, root / RECORD, prior)
        status = 'previous-restored'
    pending.unlink()
    _sync(pending.parent)
    return dict(status=status, started=False, release=_read(root / RECORD)['release_id'])


# Only a local, anonymous web frontend runs here. Never start the portal,
# graders, or any database writers before the operator has checked the result.
_CHECK_NEXT = r"""
process.stdin.on("end", () => process.exit(0));
process.stdin.resume();
const app = require("next")({ dev: false, hostname: "127.0.0.1", port: 0 });
const handle = app.getRequestHandler();
app.prepare().then(() => {
  const web = require("node:http").createServer((request, response) => handle(request, response));
  web.listen(0, "127.0.0.1", () => process.stdout.write("PORT " + web.address().port + "\n"));
}).catch(() => process.exit(1));
"""


def _check_next(tool, web, node):
    # Use an OS-assigned port, never the institution's live proxy target.
    child = subprocess.Popen([node, '-e', _CHECK_NEXT], cwd=web, env=web_environment(node), stdin=subprocess.PIPE,
                             stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, bufsize=0)
    try:
        deadline = time.monotonic() + 30
        output = b''
        with selectors.DefaultSelector() as events:
            events.register(child.stdout, selectors.EVENT_READ)
            while len(output) < 65536 and events.select(max(0, deadline - time.monotonic())):
                chunk = child.stdout.read(4096)
                if not chunk:
                    break
                output += chunk
                match = re.search(rb'(?m)^PORT ([0-9]{1,5})\n', output)
                if not match:
                    continue
                origin = 'http://127.0.0.1:' + match[1].decode()
                cache, errors = {}, {}
                for name, url in (('next', '/app/healthz'), ('instructor_portal', '/app'),
                                  ('student_portal', '/app/student')):
                    if not tool._check_endpoint(name, origin + url, asset_cache=cache, asset_errors=errors):
                        raise ValueError(f'Next.js 시험 실패 · {url} · {errors.get(name, "페이지 응답 오류")}')
                return
        raise ValueError('설치된 Next.js 포털을 시험용 로컬 포트에서 열지 못했습니다.')
    finally:
        child.stdin.close()
        child.stdout.close()
        try:
            child.wait(timeout=5)
        except subprocess.TimeoutExpired:
            child.kill()
            child.wait()


def _runtime_check(tool, root, profile, binaries):
    # Check the actual generated launchers after the final paths are in place.
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE='1', NEXT_TELEMETRY_DISABLED='1')
    env.pop('PYTHONPATH', None)
    env.pop('NODE_OPTIONS', None)
    tool.execute([root / '.venv/bin/autograde-ops', '--help'], cwd=root, env=env, capture=True, timeout=30)
    web = root / 'source/web'
    if not _regular(web / '.next/BUILD_ID').read_text().strip():
        raise ValueError('Next.js 빌드 ID가 없습니다.')
    _regular(web / 'node_modules/next/dist/bin/next')
    _check_next(tool, web, binaries['node'])
    tool.execute([root / '.venv/bin/python', '-IB', '-c', tool.PORTAL_CHECK, root / 'pilot.csv',
                  profile['http_server']], capture=True)


def _apply(tool, root, profile, args):
    plan, prior, source, manifest = _plan(tool, root, profile, args)
    if plan['status'] == 'up-to-date':
        return plan
    current = plan['current_release']
    target = plan['target_release']
    undo = args.command == 'rollback'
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
        previous = dict(slot=outgoing.name, release=current, sha256=_fingerprint(outgoing))
        if _verify_backup(root, args, current) != snapshot:
            raise ValueError(BACKUP_ERROR)
        _verify_downgrade(root, plan['compatibility'])
        _publish(tool, root / RECORD, dict(status='installed', release_id=target,
                 web_runtime_sha256=tool.web_runtime_digest(root),
                 source_manifest=manifest, binaries=binaries, previous=previous, last_switch=outgoing.name))
        (root / JOURNAL).unlink()
        _sync(root / 'run')
    except BaseException as exc:
        try:
            recovered = _recover(tool, root, profile)
        except Exception as error:
            raise RuntimeError('전환 복구가 필요합니다. 서버를 중지한 상태로 새 설치본의 recover-upgrade를 실행하세요.') from error
        if recovered['status'] == 'previous-restored':
            raise RuntimeError(f'전환 실패로 기존 버전을 복구했습니다. 서비스는 중지 상태입니다. {exc}') from exc
        if recovered['status'] != 'switch-completed':
            raise
    steps = ['start', 'check', 'Python 예제 채점과 기존 성적 확인', '새 버전 백업']
    if plan['compatibility'].get('proxy_policy') == 'manual-review-required':
        if plan['compatibility'].get('reviewed_transition') == 'python-term-import-r10.42-r10.43':
            steps.insert(0, '기존 Nginx 설정은 그대로입니다. 교수자 웹의 assignments/import-term 전용 '
                         '업로드 경로(65m)를 검토하세요. 복귀 시에는 해당 경로가 필요 없습니다.')
        elif plan['compatibility'].get('reviewed_transition') == 'semester-check-r10.38-r10.39':
            steps.insert(0, '기존 Nginx 설정은 그대로입니다. 학기 과제 정산의 check.html 다운로드 경로와 응답 제한 시간을 검토하세요.')
        else:
            steps.insert(0, '기존 Nginx 설정은 그대로입니다. 실습실 요청 제한 설정을 별도로 검토하고 적용하세요.')
    if notice := plan['compatibility'].get('student_rollback_notice'):
        steps.insert(0, notice)
    if notice := plan['compatibility'].get('semester_rollback_notice'):
        steps.insert(0, notice)
    return dict(status='rolled-back' if undo else 'upgraded', current_release=current, target_release=target,
                snapshot_id=snapshot, started=False, data_restored=False, portal_assets_verified=True,
                next_steps=steps)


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
    if args.command == 'rollback-plan':
        # The slot could change under a concurrent switch. Hold the existing
        # supervisor lock for the whole preview, including both fingerprints.
        if not os.path.lexists(root / 'run/supervisor.lock'):
            raise ValueError('이전 버전과 설치 시 생성된 실행 잠금을 확인할 수 없습니다.')
        with _maintenance(tool, root, profile, create_lock=False):
            return _plan(tool, root, profile, args)[0]
    tool.check_platform(profile)
    if Path(__file__).resolve().is_relative_to(root) or Path(sys.executable).absolute().is_relative_to(root):
        raise ValueError('교체할 프로그램 밖의 새 배포본과 시스템 Python으로 실행하세요.')
    with _maintenance(tool, root, profile):
        if args.command == 'recover-upgrade':
            return _recover(tool, root, profile)
        return _apply(tool, root, profile, args)
