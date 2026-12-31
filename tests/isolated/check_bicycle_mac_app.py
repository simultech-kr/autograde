"""Mac-only integration exercise of an own, locally built app. Run on empty test data."""
from argparse import ArgumentParser
from hashlib import file_digest
import json
import os
from pathlib import Path
import select
import signal
import subprocess
from tempfile import TemporaryDirectory
from time import monotonic


def expect_line(process, expected, timeout=70):
    # Use unbuffered pipes so a following token isn't prefetched by readline.
    if not select.select([process.stdout], [], [], timeout)[0]:
        raise TimeoutError("Expected stage " + expected)
    if process.stdout.readline().strip() != expected.encode():
        raise RuntimeError("Unexpected stage, expected " + expected)


def leftovers(root):
    return set(root.glob('ag-faculty-*')) | set(root.glob('playwright*'))


def test_desk(binary, root, env, *, disconnect):
    """Wait for the actual Chrome control desk before closing its command pipe."""
    base = ['ENGINE', 'FILES', 'PORTAL', 'BROWSER', 'READY']
    before = leftovers(root)
    with subprocess.Popen([binary, '--desk-check'], cwd=root, env=env, stdin=subprocess.PIPE, bufsize=0,
                          stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as desk:
        try:
            for step in base:
                expect_line(desk, step)
            (folder,) = set(root.glob('ag-faculty-*')) - before
            assert (folder / 'data/state.sqlite3').is_file()
            assert (folder / 'users.sqlite3').is_file()
            assert len(list(folder.glob('https-*/leaf.pem'))) == 1
            assert not folder.stat().st_mode & 0o077
            # A second run in this copy must not replace the class.
            busy = subprocess.run([binary, '--check'], cwd=root, env=env, capture_output=True, timeout=20)
            assert busy.returncode and busy.stdout.strip() == b'FAIL-BUSY'
            assert folder.is_dir()
            desk.stdin.write(b'show-guide\n')
            if disconnect:
                desk.stdin.close()
            else:
                desk.stdin.write(b'finish\n')
            expect_line(desk, 'CLEAN')
            expect_line(desk, 'CLOSED')
            assert desk.wait(timeout=45) == 0
            assert not folder.exists()
        finally:
            if not desk.stdin.closed:
                desk.stdin.close()
    assert not leftovers(root) - before


def cancelled(binary, root, env):
    """Signal the isolated Python test process only after its browser has started."""
    before = leftovers(root)
    with subprocess.Popen([binary, '--check'], cwd=root, env=env, stdin=subprocess.DEVNULL, bufsize=0,
                          stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as test:
        for step in ['ENGINE', 'FILES', 'PORTAL', 'BROWSER', 'AUTHOR']:
            expect_line(test, step)
        (folder,) = set(root.glob('ag-faculty-*')) - before
        (child,) = subprocess.check_output(['/usr/bin/pgrep', '-P', str(test.pid)], text=True).splitlines()
        # The child belongs to this application and is running the synthetic class.
        command = subprocess.check_output(['/bin/ps', '-p', child, '-o', 'command='], text=True)
        # Foundation may spell /private/var as /var and decompose Korean paths.
        # Compare both files by identity before sending a signal to our child.
        interpreter, flags, arguments = command.rstrip().partition(' -IBS ')
        assert flags and arguments.endswith(' --check')
        resources = binary.parents[1] / 'Resources'
        assert Path(interpreter).samefile(resources / 'Engine/Python/bin/python3')
        assert Path(arguments.removesuffix(' --check')).samefile(resources / 'entry.py')
        os.kill(int(child), signal.SIGTERM)
        expect_line(test, 'FAIL-CANCEL', timeout=160)
        assert test.wait(timeout=30) != 0 and not folder.exists()
    assert not leftovers(root) - before


def verify(archive, expected):
    if not __debug__ or not sys_is_mac() or not archive.is_file() or archive.is_symlink():
        raise ValueError("Supply a locally built Apple Silicon demo archive")
    with archive.open('rb') as stream:
        if file_digest(stream, 'sha256').hexdigest() != expected:
            raise ValueError('Unrecognized archive')
    start = monotonic()
    with TemporaryDirectory(prefix='bicycle-check-') as d:
        root = Path(d).resolve()
        moved = root / '이동한 수업'
        moved.mkdir()
        subprocess.run(['/usr/bin/ditto', '-x', '-k', archive, moved], check=True, timeout=120)
        app = moved / 'Autograde Python.app'
        binary = app / 'Contents/MacOS/AutogradePython'
        # Foundation's NSTemporaryDirectory uses the Darwin per-user directory,
        # even when a test shell supplies a custom TMPDIR. Only inspect deltas.
        temp = Path(subprocess.check_output(['/usr/bin/getconf', 'DARWIN_USER_TEMP_DIR'],
                                            text=True).strip()).resolve(strict=True)
        assert temp.is_dir() and temp.stat().st_uid == os.geteuid()
        before = leftovers(temp)
        env = dict(HOME=str(Path.home()), TMPDIR=str(temp)+'/', PATH='/usr/bin:/bin:/usr/sbin:/sbin',
                   LANG='en_US.UTF-8', NODE_OPTIONS='--no-such-switch', PYTHONHOME='/no/python',
                   PYTHONPATH='/no/site', PLAYWRIGHT_NODEJS_PATH='/no/node', DOCKER_HOST='tcp://invalid.invalid:12345')
        subprocess.run([binary, '--verify'], cwd=root, env=env, check=True, timeout=30)
        for disconnect in (False, True):
            test_desk(binary, temp, env, disconnect=disconnect)
            print('PASS · ' + ('parent EOF' if disconnect else 'finish'), flush=True)
        cancelled(binary, temp, env)
        print('PASS · cancelled check', flush=True)
        early = subprocess.run([binary, '--desk-check'], env=env, cwd=root, stdin=subprocess.DEVNULL,
                               capture_output=True, timeout=90)
        assert early.returncode and b'READY' not in early.stdout and b'CLOSED' not in early.stdout
        assert not leftovers(temp) - before
        subprocess.run([binary, '--verify'], cwd=root, env=env, check=True, timeout=30)
        # Modify a disposable copy only. Validation must fail before app code runs.
        guide = app / 'Contents/Resources/Guide.html'
        with guide.open('ab') as stream:
            stream.write(b' ')
        invalid = subprocess.run([binary, '--check'], cwd=root, env=env, capture_output=True, timeout=30)
        assert invalid.returncode and invalid.stdout.strip() == b'FAIL-VERIFY'
        assert not leftovers(temp) - before
        return dict(elapsed_seconds=round(monotonic()-start, 2), sha256=expected, tested_synthetic=True,
                    two_chrome_desks_ready=True, duplicate_refused=True, early_eof_rejected=True,
                    cancelled_at_author=True, finish_cleanup=True, command_pipe_eof_cleanup=True,
                    resource_change_rejected=True, isolated_from_injected_environment=True)


def sys_is_mac():
    return os.uname().sysname == 'Darwin' and os.uname().machine == 'arm64' and os.geteuid() != 0


if __name__ == '__main__':
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('archive', type=Path)
    parser.add_argument('sha256')
    args = parser.parse_args()
    print(json.dumps(verify(args.archive, args.sha256), sort_keys=True))
