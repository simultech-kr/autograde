"""Exercise an extracted R10.49.36–39 maintenance kit.

Use the project Python 3.12 acceptance venv with Google dependencies, the
matching web/node_modules cache and Node 26 on PATH. No installation path is
accepted. This tests the offline CLI and dry-run boundary, not service startup
or backup restoration. Real Next builds and extracted wheels populate temporary
fixtures with only the runtime paths inspected during planning. From .38 the
prior and target wheels each create a synthetic classroom before inspection.
For .39 leave ports 18080–18082 free for the rejected upgrade attempts.
"""
import argparse
from contextlib import closing, contextmanager
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import shutil
import sqlite3
import stat
import subprocess
import sys
import tarfile
from tempfile import TemporaryDirectory
import venv
from zipfile import ZipFile


ROOT = Path(__file__).resolve().parents[2]
OUTPUT = ROOT.parent / 'output'
SANDBOX = ROOT / 'build/python-professor-check'
EDITION = ('standard', 'google')
ARCHIVES = {
    32: ('40285f928d02b6c24572b6e6d729290734903171d36cf5c8759a3e4a9326a2ab',
         '563e7ab99547f68d9a57d9320a06da6ade25074a849f60af1298ac585d29d5da'),
    33: ('6751b745b737d85be46f7a982f4589ea7228bcd7571d2dd7007f67e5b58e4d98',
         '00913f22add0948de57e4cd3e84ca3d9a9fe887684aa17c22dee24d186e34e03'),
    34: ('02b8cb9ee6f32a3cd2b2f6141ba3c2f08e9ddcedf97fb3d7ec3738ef852b702c',
         '7a8ad0250ce2dbe311a405d4b018cd8456d114246b80fb03ef1c121b1296b4d1'),
    35: ('12f2be9ab3bf1c73bab688c0d2dd525b95132989f02284f48f11989b2d41578d',
         'bd0b44da68e82333d9cce7ae0f4e30cfdfa4688dcf149941773008c87b99048e'),
    36: ('66ca31be089478b4b0a36db47f71b83ae8431fcd62f36918d2d779edc5a39ebf',
         '7a22c9cc2fa82b675193226d376016119d4cb93ddac70496a270c1cb707ec7ed'),
    37: ('90d2eaee62b5d16bfa2c718f9be7925098ce629c8b743e6ef0668ab7f16e5052',
         '4467c4bfaa496bfadb0a7807e5fc04bc0751131f573bafc4a9f983c06e51475d'),
    38: ('7a59266df7b382fcc8ab3f2aaa212283d19287d41134e0ea68e1e4f7061f2980',
         '738e9b4c1be1a10bdfa66395988d34dc5278823c114b8bd96dd87b9e7bc2ea36'),
    39: ('ceb3989d38660d1c12292c756984441da538c5e4cd1956d88f1d8dd83526e9c2',
         '32603aa7cefae8275073ec8536ec934a440b3205563a7e2ca192518c539e4bba'),
}
OLD_ZIP = '68c14dd6eb7600a9269922c3b268c359da1bb585ed5505e3a643c338c2474c00'
MAINTAIN = {
    'a13e67e87d87353920a66dab61452fecd22f99d979e113e47a9b55136959e2f8': 36,
    '2dfaff259757f5beb34abe9e8323c5fd1535edb3567e298b22598b2b831a3d96': 37,
    '60f181ed7387c84902d36d338af096aa5f790f28e523e457da2c633aaacf0415': 38,
    '965d128c3b490f74297f4453e488b1a42231faa25dff846a1fd949bd3a4061fc': 39,
}
SITE = '.venv/lib/python3.12/site-packages'
IMAGE = ('docker.io/library/autograde-kit-python-312-457e0286fc132c45@sha256:'
         '457e0286fc132c4531ea071629ae6959095aa4074f172cd271aedb6950714ae6')


def checked(path, digest):
    if path.resolve(strict=True) != path or not path.is_file() or path.stat().st_size > 32 << 20:
        raise ValueError(f'Unexpected fixture path: {path.name}')
    data = path.read_bytes()
    if sha256(data).hexdigest() != digest:
        raise ValueError(f'Unexpected fixture digest: {path.name}')
    return data


def archive(kit, version, edition, destination):
    name = f'server/{edition}.tar.gz'
    pin = ARCHIVES[version][EDITION.index(edition)]
    if version == 32:
        old = OUTPUT / 'Autograde-Python-Classroom-R10.49.32/Autograde-Python-Update-R10.49.32.zip'
        with ZipFile(BytesIO(checked(old, OLD_ZIP))) as files:
            raw = files.read(name)
        assert sha256(raw).hexdigest() == pin
        return raw
    folder = kit if version == destination else OUTPUT / f'Autograde-Python-Institution-R10.49.{version}'
    return checked(folder / name, pin)


def prepare_kit(src, dest):
    # Only a reviewed entrypoint can select the target. Its hardcoded hashes
    # cover all staged tools before it executes them.
    path = src / 'maintain.py'
    if path.resolve(strict=True) != path or not path.is_file() or path.stat().st_size > 1 << 20:
        raise ValueError('Unexpected maintainer path')
    data = path.read_bytes()
    destination = MAINTAIN.get(sha256(data).hexdigest())
    if destination is None:
        raise ValueError('Expected a reviewed .36–39 maintenance CLI')
    if destination >= 38:
        for stale in ('restore-checked.py', 'scripts/restore_students.py'):
            if os.path.lexists(src / stale):
                raise ValueError('Do not mix the .37 recovery wrapper with later maintenance kits')
    (dest / 'scripts/deploy').mkdir(parents=True)
    (dest / 'maintain.py').write_bytes(data)
    tools = ['upgrade_compatibility.py', 'upgrade_web.py', 'upgrade_release.py']
    if destination >= 37:
        tools.append('upgrade_tree.py')
    for filename in tools:
        path = Path('scripts/deploy') / filename
        shutil.copyfile(src / path, dest / path)
    (dest / 'server').mkdir()
    for edition in EDITION:
        (dest / f'server/{edition}.tar.gz').write_bytes(archive(src, destination, edition, destination))
    return destination


def unpack(tmp, raw):
    with tarfile.open(fileobj=BytesIO(raw), mode='r:gz') as files:
        files.extractall(tmp, filter='data')
    source = tmp / 'Autograde-Institution-Python/source'
    manifest = json.loads((source / '.autograde-source-manifest.json').read_bytes())
    for name, pin in manifest.items():
        assert (source / name).is_relative_to(source) and '..' not in Path(name).parts
        checked(source / name, pin)
    return source, manifest


def env(tmp):
    return dict(HOME=str(tmp), TMPDIR=str(tmp), PATH=os.environ['PATH'], CI='1',
                NEXT_TELEMETRY_DISABLED='1', npm_config_offline='true', LC_ALL='en_US.UTF-8')


def build_web(tmp, source, manifest, builds, deploy):
    # Build each distinct UI once, out of tree. Do not run npm or patch the
    # checkout's dependencies. Keep just the files used by web_runtime_digest.
    inputs = tuple(sorted((k, v) for k, v in manifest.items()
                          if k.startswith(('web/', 'scripts/deploy/web_vendor/')) or k.endswith('.css')))
    web = source / 'web'
    if inputs not in builds:
        assert (web / 'package-lock.json').read_bytes() == (ROOT / 'web/package-lock.json').read_bytes()
        dest = tmp / f'next-{len(builds)}'
        with TemporaryDirectory(dir=tmp) as scratch:
            work = Path(scratch)
            target = work / 'web'
            shutil.copytree(source, work, dirs_exist_ok=True)
            shutil.copytree(ROOT / 'web/node_modules', target / 'node_modules', symlinks=True)
            deploy._web_component(work, verify=False)
            subprocess.run(['node', 'node_modules/next/dist/bin/next', 'build', '--webpack'],
                           cwd=target, env=env(tmp), stdout=subprocess.DEVNULL, check=True, timeout=240)
            for name in ('.next/static', 'node_modules/next/dist/compiled/semver'):
                shutil.copytree(target / name, dest / name)
            for name in ('node_modules/next/dist/bin/next', 'node_modules/next/package.json',
                         '.next/BUILD_ID', '.next/server/app/page.js',
                         '.next/server/app/student/page.js', '.next/server/app/healthz/route.js'):
                (dest / name).parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(target / name, dest / name)
        builds[inputs] = dest
    shutil.copytree(builds[inputs], web, dirs_exist_ok=True)


def fixture(site, source, manifest, edition, deploy, config):
    platform = 'macos' if sys.platform == 'darwin' else 'ubuntu'
    profile = json.loads((source / f'config/deployment/institution-{platform}.example.json').read_bytes())
    profile.update(install_dir=str(site), runner_image=IMAGE, http_server='uvicorn-asgi',
                   instructor_assignment_languages='python', google_client_enabled=edition == 'google')
    profile = config.validate_profile(profile)
    (site / 'run').mkdir()
    (site / 'run/supervisor.lock').touch()
    (site / 'data').mkdir()
    (site / 'data/synthetic-submission').write_bytes(b'print(4200)\n')
    (site / 'deployment.json').write_text(json.dumps(profile))
    (site / 'pilot.csv').write_text(config.render_installation(profile, source, site)['pilot.csv'])
    if edition == 'google':
        client = dict(client_id='offline', client_secret='offline-synthetic-client-never-used',
                      redirect_uris=[profile['web_url'] + '/auth/google/callback'])
        (site / 'google-oauth.local.json').write_text(json.dumps({'web': client}))
    venv.EnvBuilder(with_pip=False, symlinks=True).create(site / '.venv')
    with ZipFile(source / deploy._server_wheel(manifest)) as wheel:
        wheel.extractall(site / SITE)
    deps = Path(sys.prefix) / 'lib/python3.12/site-packages'
    (site / SITE / 'test-deps.pth').write_text(str(deps) + '\n')
    state = dict(status='installed', source_manifest=manifest, release_id=deploy.release_id(profile, manifest),
                 web_runtime_sha256=deploy.web_runtime_digest(site))
    (site / 'installation.json').write_text(json.dumps(state))
    return state['release_id']


def _classroom(release=None):
    """Run only in the fixture venv with the corresponding archived wheel."""
    import autograde
    from openpyxl import Workbook
    from autograde.course_admin import CourseAdminService, EnrollmentAdminService
    from autograde.course_gradebook import CourseGradebook
    from autograde.platform_auth import create_or_load_auth_secret
    from autograde.platform_state import PlatformStateStore
    from autograde.settings import AppPaths

    root = Path.cwd()
    assert Path(sys.prefix) == root / '.venv'
    assert Path(autograde.__file__).resolve().is_relative_to(root / SITE)
    paths = AppPaths(root / 'data').ensure()
    snapshots = []

    def backup():
        if release is not None:
            from autograde.deployment_backup import create_snapshot
            folder = root.parent / 'backups'
            folder.mkdir(mode=0o700, exist_ok=True)
            snapshots.append(create_snapshot(paths, folder, config=root / 'pilot.csv', release_id=release))

    assert not paths.database.exists()
    state = PlatformStateStore(paths.database)
    CourseAdminService(state)
    if release is not None:
        from autograde.pilot_roster import initialize_web_roster
        initialize_web_roster(state)
    roster = EnrollmentAdminService(state, create_or_load_auth_secret(paths.platform_auth_secret))
    book = CourseGradebook(state)
    course = 'come2201'
    marks = {'0007': (87, None), '0008': (0, 9.5)}
    xlsx = Workbook()
    data = BytesIO()
    try:
        xlsx.active.append(['학번', '시험', '출석', '교수자 메모'])
        for key, values in marks.items():
            roster.add_student(course, student_key=key, password='63' + key)
            xlsx.active.append([key, *values, 'synthetic-note-' + key])
        xlsx.save(data)
    finally:
        xlsx.close()
    draft = book.import_workbook(course, data.getvalue(), 'sample.xlsx')
    selected = ['column_2', 'column_3']
    backup()
    published = book.publish(course, draft['draft_id'], draft['revision'], selected_columns=selected)
    assert published['matched_count'] == published['student_count'] == len(marks)
    for key, values in marks.items():
        credential = state.get_student_password_credential(student_key=key, course_key=course)
        view = book.student_view(course, credential)
        assert view['publication_id'] == published['draft_id']
        assert [(item['key'], item['value']) for item in view['items']] == list(zip(selected, values))
        assert 'synthetic-note-' not in json.dumps(view)
    backup()
    backup()
    return {'database': paths.database.relative_to(root).as_posix(), 'snapshots': snapshots}


def seed(site, release=None):
    script = 'import json,sys,runpy; print(json.dumps(runpy.run_path(sys.argv[1])["_classroom"](sys.argv[2] or None)))'
    run = subprocess.run([site / '.venv/bin/python', '-IB', '-c', script, Path(__file__).resolve(), release or ''],
                         cwd=site, env=env(site.parent), capture_output=True, text=True, timeout=45)
    assert run.returncode == 0, run.stderr[-1000:]
    response = json.loads(run.stdout)
    database = site / response['database']
    assert database.resolve(strict=True).is_relative_to(site / 'data') and database.stat().st_size > 0
    return snapshot(site / 'data'), response['snapshots']


def snapshot(root):
    def entry(path):
        info = path.lstat()
        data = (os.readlink(path) if path.is_symlink() else
                None if path.is_dir() else sha256(path.read_bytes()).digest())
        return info.st_mode, info.st_ino, info.st_mtime_ns, data

    return {p.relative_to(root): entry(p) for p in [root, *root.rglob('*')]}


def _google_read_effect(site, before, after):
    """Compare against the same SQLite library opening a private read-only copy.

    Google client preflight checks the institution ID using mode=ro. SQLite
    may create an empty WAL and a fresh shared memory index even for this
    read. A subsequent read can refresh the SHM mtime, but the inode, file
    mode, content and all other metadata checked by snapshot must still match.
    """
    data = Path('data')
    database = data / 'state.sqlite3'
    wal, shm = (data / ('state.sqlite3' + ext) for ext in ('-wal', '-shm'))
    assert before[database] == after[database]
    if shm in before:
        assert wal in before and set(before) == set(after)
        assert before[shm][:2] == after[shm][:2] and before[shm][3] == after[shm][3]
        assert all(before[key] == after[key] for key in before if key != shm)
    else:
        assert wal not in before
        assert set(after) == before.keys() | {wal, shm}
        assert before[data][:2] == after[data][:2]  # Adding two files changes directory mtime.
        assert all(before[key] == after[key] for key in before if key != data)
    with TemporaryDirectory(dir=site.parent) as work:
        copy = Path(work) / database.name
        shutil.copyfile(site / database, copy)
        with closing(sqlite3.connect(copy.as_uri() + '?mode=ro', uri=True)) as db:
            db.execute('SELECT 1 FROM sqlite_master LIMIT 1').fetchall()
        assert (site / wal).stat().st_size == 0
        for name in (wal, shm):
            info = (site / name).lstat()
            assert stat.S_ISREG(info.st_mode) and stat.S_IMODE(info.st_mode) == 0o600
            assert info.st_nlink == 1 and info.st_uid == os.geteuid()
            assert (site / name).read_bytes() == (copy.parent / name.name).read_bytes()


def invoke(kit, site, action='upgrade-plan', error=None, *, google_read=False, args=(), verify_backup=False):
    before = snapshot(site)
    run = subprocess.run([sys.executable, '-ISB', kit / 'maintain.py', action, '--root', site, *args],
                         cwd=kit.parent, env=env(kit.parent), capture_output=True, timeout=90)
    after = snapshot(site)
    if verify_backup:
        # Verification extracts the backup into a temporary child of the installation.
        # Only the root directory mtime may change, never file or data directory metadata.
        assert action == 'upgrade' and error
        assert before[Path('.')][:2] == after[Path('.')][:2]
        after[Path('.')] = before[Path('.')]
    if google_read and after != before:
        assert ((action == 'upgrade-plan' and error is None and run.returncode == 0)
                or (action == 'upgrade' and error and run.returncode == 1 and args))
        _google_read_effect(site, before, after)
    else:
        assert after == before, [str(p) for p in before.keys() | after.keys() if before.get(p) != after.get(p)]
    reply = json.loads(run.stderr if run.returncode else run.stdout)
    assert run.returncode == int(bool(error)) and reply['ok'] is (error is None), (action, reply.get('message'))
    if error is not None:
        assert error in reply['message'], (error, reply['message'])
        assert not any(s in reply['message'] for s in ('synthetic-note-', 'offline-synthetic-client', 'come2201'))
        return
    return reply['result']


def plan(kit, site, version, edition, release, target, destination, fingerprint, target_fingerprint):
    response = invoke(kit, site, google_read=destination >= 38 and edition == 'google')
    pending = version != destination
    assert response['edition'] == edition
    assert response['status'] == ('upgrade-available' if pending else 'up-to-date')
    assert response['inspected_version'] == response['installed_version'] == f'R10.49.{version}'
    assert response['requested_version'] == f'R10.49.{destination}'
    assert response['current_release'] == release and response['target_release'] == target
    assert response['will_change'] is response['started'] is response['rollback_supported'] is False
    assert response['backup_required'] is pending
    check = response['compatibility']
    assert check['edition'] == edition
    assert check['source_platform_schema'] == check['platform_schema'] == 28
    assert check['migration_required'] is check['rollback_supported'] is False
    family = {36: 'bicycle', 37: 'semester', 38: 'publication', 39: 'performance'}[destination]
    transition = f'{family}-r10.49.{version}-r10.49.{destination}' if pending else None
    assert check.get('reviewed_transition') == transition
    assert check.get('practice_draft_initialization') == ('first-start' if version == 32 else None)
    review = pending and (destination >= 37 or version in (32, 33))
    assert check.get('proxy_policy') == ('manual-review-required' if review else None)
    messages = '\n'.join(response.get('next_steps', []))
    assert ('portal_faculty' in messages) == (version in (32, 33))
    assert ('임시 저장소 생성' in messages) == (version == 32)
    if destination == 37:
        assert 'proxy-review.py' in messages and '성적표 엑셀' in messages
    elif destination >= 38:
        assert 'proxy-review.py' in messages
        if destination == 38:
            assert '성적표' in messages
        if pending:
            assert check['source_manifest_sha256'] == fingerprint
            assert check['target_manifest_sha256'] == target_fingerprint
            assert check['storage_sha256'] != check['target_sha256']
    return dict(edition=edition, source=version, destination=destination, status=response['status'],
                transition=transition, proxy_policy=check.get('proxy_policy'),
                backup_required=response['backup_required'])


@contextmanager
def replace(path, content):
    original = path.read_bytes() if path.exists() else None
    try:
        path.write_bytes(content)
        yield
    finally:
        if original is None:
            path.unlink()
        else:
            path.write_bytes(original)


def rejections(kit, site, edition, raw, destination):
    invoke(kit, site, 'rollback-plan', '이전 버전 복귀 불가')
    invoke(kit, site, 'upgrade', '--backup-sha256')
    other = 'standard' if edition == 'google' else 'google'
    target = kit / f'server/{edition}.tar.gz'
    for data in (archive(kit, destination, other, destination), raw):
        with replace(target, data):
            invoke(kit, site, error='동일한 판의 서버 압축 파일')
    with replace(kit / 'scripts/deploy/upgrade_web.py', b'# changed\n'):
        invoke(kit, site, error='파일이 변경됐거나')
    if destination >= 37:
        with replace(kit / 'scripts/deploy/upgrade_tree.py', b'# changed\n'):
            invoke(kit, site, error='파일이 변경됐거나')
    with replace(site / 'run/upgrade.json', b'{}'):
        invoke(kit, site, error='recover-upgrade')
        invoke(kit, site, 'recover-upgrade', '전환 기록')
    with replace(site / 'source/web/.next/BUILD_ID', b'wrong-version'):
        invoke(kit, site, error='빌드 결과가 다릅니다')
    with replace(site / SITE / 'autograde/__init__.py', b'# changed\n'):
        invoke(kit, site, error='서버 wheel이 일치하지 않습니다')
    with replace(site / 'installation.json', b'{}'):
        invoke(kit, site, error='complete installation first')
    if destination >= 38:
        # Protect the two paths used by the combined student score workflow.
        student = site / 'source/web/.next/server/app/student/page.js'
        gradebook = site / SITE / 'autograde/course_gradebook.py'
        assert student.is_file() and gradebook.is_file()
        with replace(student, b'// changed\n'):
            invoke(kit, site, error='빌드 결과가 다릅니다')
        with replace(gradebook, b'# changed\n'):
            invoke(kit, site, error='서버 wheel이 일치하지 않습니다')
    return {36: 10, 37: 11, 38: 13, 39: 13}[destination]


def check_snapshots(kit, site, release, backups, verifier, *, google_read=False):
    """Exercise the real backup gate without applying any upgrade."""
    unpublished, superseded, current = backups
    directory = site.parent / 'backups'
    assert len({b['snapshot_id'] for b in backups}) == 3
    for b in backups:
        path = Path(b['archive'])
        assert path.parent == directory and sha256(path.read_bytes()).hexdigest() == b['sha256']
    baseline = snapshot(directory)

    def options(b):
        return ['--backup', b['archive'], '--backup-sha256', b['sha256']]

    # Positive control uses the staged target's verifier and installed source's wheel.
    # Never pass a good snapshot to the applying CLI in this preflight test.
    run = subprocess.run([site / '.venv/bin/python', '-IB', verifier, '--root', site,
                          '--release-id', release, *options(current)],
                         cwd=site.parent, env=env(site.parent), capture_output=True, timeout=45)
    report = json.loads(run.stdout)
    assert run.returncode == 0 and report['verified'] is True, report.get('code')
    assert report['snapshot_id'] == current['snapshot_id'] and report['databases'] == 1

    rejected = []

    def deny(reason, args, error, *, verifying=False):
        invoke(kit, site, 'upgrade', error, args=args, verify_backup=verifying, google_read=google_read)
        rejected.append(reason)

    deny('no_digest', options(current)[:2], '--backup-sha256')
    deny('no_archive', options(current)[2:], '--backup-sha256')
    deny('backup_inside_installation', options(dict(current, archive=site / 'pilot.csv')), '설치 폴더 밖')
    alias = site.parent / 'linked-backup'
    alias.symlink_to(current['archive'])
    deny('symlink', options(dict(current, archive=alias)), '설치 폴더 밖')
    deny('bad_digest_format', options(dict(current, sha256='123')), 'backup_mismatch')
    for backup, code in ((dict(current, sha256='0' * 64), 'backup_digest_mismatch'),
                         (unpublished, 'student_publication_mismatch'),
                         (superseded, 'backup_not_latest')):
        deny(code, options(backup), code, verifying=True)
    # Exercise the known-good snapshot again with one later student edit.
    answer = site / 'data/synthetic-submission'
    info = answer.stat()
    with replace(answer, b'print(4300)\n'):
        deny('backup_not_current', options(current), 'backup_not_current', verifying=True)
    os.utime(answer, ns=(info.st_atime_ns, info.st_mtime_ns))
    assert snapshot(directory) == baseline
    return rejected


def check(kit):
    if not __debug__ or sys.version_info[:2] != (3, 12):
        raise ValueError('Use Python 3.12 with assertions enabled')
    sys.path.insert(0, str(ROOT / 'scripts/deploy'))
    try:
        import deploy
        import deployment_config
    finally:
        sys.path.pop(0)
    SANDBOX.mkdir(mode=0o700, parents=True, exist_ok=True)
    if SANDBOX.resolve(strict=True) != SANDBOX:
        raise ValueError('Use a local, non-linked scratch directory')
    counts = dict(transition=0, unchanged=0, rejected=0)
    with TemporaryDirectory(dir=SANDBOX, prefix='check-update-') as work:
        tmp = Path(work)
        copy = tmp / 'kit'
        destination = prepare_kit(kit.resolve(strict=True), copy)
        cases = []
        builds = {}
        for edition in EDITION:
            target = None
            target_fingerprint = None
            for version in (destination, *range(38 if destination == 39 else 32, destination)):
                raw = archive(copy, version, edition, destination)
                with TemporaryDirectory(dir=tmp) as folder:
                    source, manifest = unpack(Path(folder), raw)
                    build_web(tmp, source, manifest, builds, deploy)
                    site = source.parent
                    release = fixture(site, source, manifest, edition, deploy, deployment_config)
                    fingerprint = sha256(json.dumps(manifest, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
                    if version == destination:
                        target = release
                        target_fingerprint = fingerprint
                    if destination >= 38:
                        before, backups = seed(site, release if destination == 39 and version == 38 else None)
                    case = plan(copy, site, version, edition, release, target, destination,
                                fingerprint, target_fingerprint)
                    if destination >= 38:
                        planned = snapshot(site / 'data')
                        case['sqlite_read_sidecars'] = sorted(str(p) for p in planned.keys() - before.keys())
                    counts['unchanged' if version == destination else 'transition'] += 1
                    case['rejected'] = (0 if version == destination else
                                        rejections(copy, site, edition, raw, destination))
                    if destination == 39:
                        if version == 39:
                            verifier = tmp / f'{edition}-verify.py'
                            shutil.copyfile(source / 'scripts/deploy/upgrade_backup.py', verifier)
                        else:
                            prior = archive(copy, 37, edition, destination)
                            with tarfile.open(fileobj=BytesIO(prior), mode='r:gz') as old:
                                name = '.autograde-source-manifest.json'
                                old_manifest = old.extractfile('Autograde-Institution-Python/source/' + name).read()
                            with replace(source / name, old_manifest):
                                invoke(copy, site, error='R10.49.38')
                            case['unsupported_37_manifest_rejected'] = True
                            case['snapshot_rejections'] = check_snapshots(
                                copy, site, release, backups, verifier, google_read=edition == 'google')
                            case['latest_backup_verified_offline'] = True
                            case['rejected'] += 1 + len(case['snapshot_rejections'])
                    counts['rejected'] += case['rejected']
                    if destination >= 38:
                        final = snapshot(site / 'data')
                        if edition == 'google' and backups and final != planned:
                            _google_read_effect(site, {Path('data') / k: v for k, v in planned.items()},
                                                {Path('data') / k: v for k, v in final.items()})
                            case['sqlite_shm_mtime_refreshed'] = True
                        else:
                            assert final == planned
                        case.update(enrolled=2, gradebook_preserved=True, source_manifest=fingerprint,
                                    target_manifest=target_fingerprint)
                    cases.append(case)
        counts['web_builds'] = len(builds)
        if destination >= 37:
            counts['cases'] = cases
    return counts


if __name__ == '__main__':
    os.umask(0o077)
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument('--kit', type=Path, required=True, help='extracted .36–39 update ZIP')
    print(json.dumps(check(cli.parse_args().kit), sort_keys=True))
