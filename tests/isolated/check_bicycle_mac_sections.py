"""Exercise extracted, locally built Mac 1.9–1.13 apps using synthetic classes only.

Requires a prepared local Docker Desktop engine and an already installed grader.
No image installation, sign-in credentials or developer checkout are needed by
the relocated app. The test creates a separate Docker CLI config in a temporary
HOME and never changes the active context of the operator.
"""
from argparse import ArgumentParser
from contextlib import closing
from hashlib import file_digest
import json
import os
from pathlib import Path
import plistlib
import pwd
import re
import select
import sqlite3
import subprocess
from tempfile import TemporaryDirectory
from time import monotonic


DOCKER = Path('/Applications/Docker.app/Contents/Resources/bin/docker')
BASE = ['ENGINE', 'FILES', 'PORTAL', 'BROWSER']
CHECK = BASE + ['CHECKCOPY', 'CHECKPUBLISH', 'CHECKRETRY', 'CHECKRESULTS', 'CLEAN', 'PASSED']
CHECK_RESTORE = BASE + ['CHECKCOPY', 'CHECKPUBLISH', 'CHECKRESTORE', 'CHECKRETRY', 'CHECKRESULTS', 'CLEAN', 'PASSED']
WORKBOOK_CHECK = BASE + ['PREVIEW', 'CHECKDRAFT', 'CHECKGRADE', 'CHECKRESULTS', 'CLEAN', 'PASSED']
WORKBOOK_SHA = 'da9eae00e3848ac32766549f33124277dc299f841d5b18ac5c714badc006352a'


def require(condition, message):
    if not condition:
        raise ValueError(message)


def isolated_home(root):
    home, temp = root / 'home', root / 'temp'
    home.mkdir(mode=0o700)
    temp.mkdir(mode=0o700)
    shell = dict(HOME=str(home), CFFIXED_USER_HOME=str(home), TMPDIR=str(temp) + '/',
                 PATH='/usr/bin:/bin:/usr/sbin:/sbin', LANG='en_US.UTF-8')
    socket = Path(pwd.getpwuid(os.getuid()).pw_dir) / '.docker/run/docker.sock'
    require(socket.is_socket() and socket.stat().st_uid == os.getuid(), 'Local Docker Desktop socket required')
    endpoint = 'unix://' + str(socket)
    config = home / '.docker'
    config.mkdir(mode=0o700)

    def context(*args):
        return subprocess.run([DOCKER, '--config', config, 'context', *args], cwd=home, env=shell,
                              stdin=subprocess.DEVNULL, capture_output=True, text=True,
                              check=True, timeout=15).stdout.strip()

    context('create', 'local-rehearsal', '--docker', 'host=' + endpoint)
    context('use', 'local-rehearsal')
    require(context('inspect', '--format', '{{.Endpoints.docker.Host}}') == endpoint,
            'Test home must use the local engine')
    return shell, temp


def validate_empty_section(folder, *, workbook=False, quiz=False):
    # This is the *new* temporary folder belonging to the direct desk process.
    db = folder / 'data/state.sqlite3'
    require(folder.resolve(strict=True) == folder and not folder.stat().st_mode & 0o077
            and db.resolve(strict=True) == db and (folder / 'users.sqlite3').is_file()
            and len(list(folder.glob('https-*/leaf.pem'))) == 1, 'Missing private HTTPS classroom')
    with closing(sqlite3.connect(db.as_uri() + '?mode=ro', uri=True, timeout=3)) as state:
        if workbook:
            course, = state.execute("SELECT course_key FROM admin_courses WHERE code='py101' "
                                    "AND section='01' AND status='active'")
            students = state.execute("""SELECT s.student_key FROM platform_students s
                JOIN platform_enrollments e ON s.id=e.student_id WHERE e.course_key=? ORDER BY s.student_key""",
                                     course).fetchall()
            roster = [('990001',), ('990002',)] if quiz else [('990001',), ('990002',), ('990003',)]
            require(students == roster, 'Unexpected workbook roster')
            for table in ('instructor_assignment_drafts', 'instructor_assignment_create_requests',
                          'instructor_assignment_uploads', 'instructor_assignment_jobs',
                          'bundle_assignment_releases', 'bundle_submission_receipts', 'bundle_submission_results'):
                require(not state.execute(f'SELECT 1 FROM {table} LIMIT 1').fetchone(),
                        'Workbook preview wrote assignment, publication or grading data')
            return
        course, = state.execute("SELECT course_key FROM admin_courses WHERE section='02' AND status='active'")
        students = state.execute("""SELECT s.student_key FROM platform_students s
            JOIN platform_enrollments e ON s.id=e.student_id WHERE e.course_key=?""", course).fetchall()
        require(students == [('990004',)], 'The target must have only its own new learner')
        for table in ('bundle_assignment_releases', 'instructor_assignment_drafts'):
            require(not state.execute(f'SELECT 1 FROM {table} WHERE course_key=?', course).fetchone(),
                    'Expected no drafts or live assignments in the new section')


def receive(process, stage, timeout=120):
    if not select.select([process.stdout], [], [], timeout)[0]:
        raise TimeoutError('Missing ' + stage)
    line = process.stdout.readline(64)
    if line != stage.encode() + b'\n':
        label = line.decode().strip() if re.fullmatch(rb'[A-Z-]{1,32}\n', line) else 'UNKNOWN'
        raise RuntimeError(f'Expected {stage}, received {label}')


def classroom_files(root):
    return {p for pattern in ('ag-faculty-*', 'playwright*', 'autograde-python-demo-*', 'python-sections-*',
                              'ag-input-probe-*')
            for p in root.glob(pattern)}


def verify_desk(resources, shell, temp, *, eof, workbook=False, quiz=False):
    command = [resources / 'Engine/Python/bin/python3', '-IBS', resources / 'entry.py']
    require(not classroom_files(temp), 'A previous lesson left files in the test directory')
    mode = '--workbook-desk-check' if workbook else '--sections-desk-check'
    with subprocess.Popen([*command, mode], cwd=resources, env=shell, bufsize=0,
                          stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as desk:
        try:
            for stage in BASE + (['PREVIEW', 'READY'] if workbook else ['READY']):
                receive(desk, stage)
            folder, = temp.glob('ag-faculty-*')
            validate_empty_section(folder, workbook=workbook, quiz=quiz)
            # Cross-mode and repeated launches must leave the first room untouched.
            for duplicate in (('--check', '--workbook-check') if workbook else ('--check',)):
                busy = subprocess.run([*command, duplicate], cwd=resources, env=shell, capture_output=True,
                                      stdin=subprocess.DEVNULL, timeout=20)
                require(busy.returncode == 1 and busy.stdout.splitlines() == [b'FAIL-BUSY']
                        and not busy.stderr, 'Duplicate session was not refused cleanly')
            desk.stdin.write(b'show-guide\n')
            receive(desk, 'GUIDE', 15)
            validate_empty_section(folder, workbook=workbook, quiz=quiz)
            if eof:
                desk.stdin.close()
            else:
                desk.stdin.write(b'finish\n')
            receive(desk, 'CLEAN')
            receive(desk, 'CLOSED')
            require(desk.wait(timeout=45) == 0 and not desk.stdout.read(), 'Desk did not exit cleanly')
        finally:
            if not desk.stdin.closed:
                desk.stdin.close()
            if desk.poll() is None:
                try:
                    desk.wait(timeout=45)
                except subprocess.TimeoutExpired:
                    desk.terminate()
                    desk.wait(timeout=45)
    require(not classroom_files(temp), 'Temporary classroom or Chrome profiles remain')


def verify(archive, expected):
    require(__debug__ and os.uname().sysname == 'Darwin' and os.uname().machine == 'arm64'
            and os.getuid() == os.geteuid() != 0, 'Use a nonprivileged Apple Silicon test Mac')
    require(archive.is_file() and not archive.is_symlink(), 'Expected a locally built Mac ZIP')
    with archive.open('rb') as stream:
        require(file_digest(stream, 'sha256').hexdigest() == expected, 'Unexpected archive digest')
    start = monotonic()
    with TemporaryDirectory(prefix='ag-sections-', dir='/private/tmp') as scratch:
        root = Path(scratch)
        shell, temp = isolated_home(root)
        # Foundation can choose the per-user temp instead of an environment override.
        native = Path(subprocess.check_output(['/usr/bin/getconf', 'DARWIN_USER_TEMP_DIR'],
                                              text=True, env=shell).strip()).resolve(strict=True)
        require(native.is_dir() and native.stat().st_uid == os.getuid(), 'Unexpected Darwin temporary directory')
        baseline = classroom_files(native)
        moved = root / '이동한 모의 수업'
        moved.mkdir()
        subprocess.run(['/usr/bin/ditto', '-x', '-k', archive.absolute(), moved], env=shell,
                       stdin=subprocess.DEVNULL, check=True, timeout=120)
        app = moved / 'Autograde Python.app'
        contents = app / 'Contents'
        binary = contents / 'MacOS/AutogradePython'
        resources = contents / 'Resources'
        subprocess.run(['/usr/bin/codesign', '--verify', '--strict', app], env=shell, check=True, timeout=45)
        info = plistlib.loads((contents / 'Info.plist').read_bytes())
        version = info['CFBundleShortVersionString']
        build = info['CFBundleVersion']
        metadata = json.loads((resources / 'Build.json').read_bytes())
        release = metadata['server']
        stages = {('1.9.0', '10', 'R10.49.40'): CHECK,
                  ('1.10.0', '11', 'R10.49.41'): CHECK_RESTORE,
                  ('1.11.0', '12', 'R10.49.43'): CHECK_RESTORE,
                  ('1.12.0', '13', 'R10.49.44'): CHECK_RESTORE,
                  ('1.13.0', '14', 'R10.49.44'): CHECK_RESTORE}.get((version, build, release))
        require(stages, 'Wrong trial release')
        quiz = version in ('1.12.0', '1.13.0')
        workbook = version == '1.11.0' or quiz
        if workbook:
            private = resources / 'Faculty/Workbook-instructor.zip'
            require(private.is_file() and private.resolve(strict=True) == private and private.stat().st_nlink == 1
                    and private.stat().st_size <= 32768, 'Expected a private, standalone workbook')
            with private.open('rb') as stream:
                require(file_digest(stream, 'sha256').hexdigest() == metadata.get('workbook_sha256') == WORKBOOK_SHA,
                        'Unexpected workbook in the signed app')

        def launch(mode, stages, *, success=True):
            env = dict(shell, PYTHONHOME='/no/python', PYTHONPATH='/no/site', NODE_OPTIONS='--no-such-switch',
                       PLAYWRIGHT_NODEJS_PATH='/no/node', DOCKER_HOST='tcp://invalid.invalid:12345')
            result = subprocess.run([binary, mode], cwd=root, env=env, capture_output=True,
                                    stdin=subprocess.DEVNULL, timeout=540 if success else 45)
            lines = result.stdout.splitlines()
            last = next((x.decode() for x in reversed(lines) if re.fullmatch(rb'[A-Z-]{1,32}', x)), 'UNKNOWN')
            require(result.returncode == (0 if success else 1) and lines == [x.encode() for x in stages],
                    f'Launcher {mode} failed stage sequence at {last}')
            require(not classroom_files(temp) and not classroom_files(native) - baseline,
                    'Temporary class or Playwright files remain')

        launch('--verify', ['VERIFIED'])
        launch('--sections-check', stages)
        print('PASS · copied, published, retried and compared both submissions', flush=True)
        for eof in (False, True):
            verify_desk(resources, shell, temp, eof=eof)
            print('PASS · guide, duplicate refusal and ' + ('EOF' if eof else 'finish'), flush=True)
        extra = {}
        if workbook:
            launch('--workbook-check', WORKBOOK_CHECK)
            print('PASS · workbook preview, private drafts, grading and three resubmissions', flush=True)
            for eof in (False, True):
                verify_desk(resources, shell, temp, eof=eof, workbook=True, quiz=quiz)
                print('PASS · workbook privacy, focus, duplicate refusal and ' + ('EOF' if eof else 'finish'),
                      flush=True)
        launch('--verify', ['VERIFIED'])
        # Only modify the temporary extraction after all signed workflows have ended.
        if workbook:
            # Restore the bytes before the guide tamper case to prove each change
            # independently prevents the native launcher from reaching the engine.
            with private.open('ab') as stream:
                size = stream.tell()
                stream.write(b' ')
            launch('--workbook-check', ['FAIL-VERIFY'], success=False)
            with private.open('r+b') as stream:
                stream.truncate(size)
            launch('--verify', ['VERIFIED'])
            extra = dict(workbook_sha256=WORKBOOK_SHA, workbook_stages=WORKBOOK_CHECK,
                         workbook_preview_no_writes=True, workbook_guide_acknowledged=True,
                         workbook_duplicate_refusals=4, workbook_finish_cleanup=True, workbook_eof_cleanup=True,
                         workbook_change_rejected=True, workbook_private_drafts=3, workbook_scores=[[60, 100]] * 3)
        if quiz:
            desk_path = resources / 'Room/quiz-desk.html'
            with desk_path.open('ab') as stream:
                size = stream.tell()
                stream.write(b' ')
            launch('--workbook-check', ['FAIL-VERIFY'], success=False)
            with desk_path.open('r+b') as stream:
                stream.truncate(size)
            launch('--verify', ['VERIFIED'])
            extra.update(quiz_change_rejected=True, quiz_seats=2)
        if version == '1.13.0':
            for target in ('QuizBrief.html', 'Notices.html', 'ClassroomRuntime.json'):
                path = resources / target
                require(path.is_file() and not path.is_symlink(), "Missing offline reference")
                with path.open('ab') as stream:
                    size = stream.tell()
                    stream.write(b' ')
                launch('--workbook-check', ['FAIL-VERIFY'], success=False)
                with path.open('r+b') as stream:
                    stream.truncate(size)
                launch('--verify', ['VERIFIED'])
            extra.update(compact_reference_changes_rejected=3)
        guide_path = resources / 'Room/section_rehearsal.html'
        require(guide_path.is_file() and not guide_path.is_symlink(), 'Missing packaged desk template')
        with guide_path.open('ab') as guide:
            guide.write(b' ')
        launch('--sections-check', ['FAIL-VERIFY'], success=False)
    require(not root.exists(), 'The temporary QA home was not removed')
    return dict(archive_sha256=expected, version=version, build=build, server=release, stages=stages,
                synthetic=True, headless=True, production_approved=False, private_cli_home_removed=True,
                new_student_only=True, no_existing_assignments=True, duplicate_refused=True, guide_acknowledged=True,
                finish_cleanup=True, parent_eof_cleanup=True, resource_change_rejected=True,
                elapsed_seconds=round(monotonic()-start, 2), **extra)


if __name__ == '__main__':
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('archive', type=Path)
    parser.add_argument('sha256')
    args = parser.parse_args()
    os.umask(0o077)
    print(json.dumps(verify(args.archive, args.sha256), sort_keys=True))
