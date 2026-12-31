"""Own only this installation's children; never terminate a PID read from a file."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import select
import signal
import socket
import stat
import subprocess
import sys
import time

from deployment_config import ASGI_PORTAL_GRACE, ASGI_SUPERVISOR_GRACE

if Path(__file__).with_name('installation_profile.py').is_file():
    from installation_profile import load_profile
else:  # Historical maintenance tools carry only the original v1 renderer.
    from deployment_config import load_profile


def web_environment(node, *, stage='runtime'):
    """Keep the operator's and grader's environment out of the web process.

    Only dependency acquisition needs the institution's npm mirror or CA.
    This limits inherited variables. Processes still share an OS account.
    """
    if stage not in {'runtime', 'install', 'build'}:
        raise ValueError('Unknown web environment stage')
    env = {key: os.environ[key] for key in ('LANG', 'LC_ALL', 'LC_CTYPE', 'TZ', 'TMPDIR', 'TEMP', 'TMP')
           if key in os.environ}
    # npm uses /usr/bin/env node. Pin the selected installation, including
    # Homebrew and versioned Node paths, and keep standard POSIX utilities.
    directory = Path(node).parent
    env['PATH'] = (str(directory) + os.pathsep if directory.is_absolute() else '') + os.defpath
    env.update(NODE_ENV='production', NEXT_TELEMETRY_DISABLED='1')
    if stage == 'runtime':
        return env

    # Preserve offline caches prepared by prepare_python_install_cache.py.
    # npm accepts either spelling. Never pass through an npm_config_* wildcard:
    # it includes script-shell, node-options and credentials.
    if 'HOME' in os.environ:
        env['HOME'] = os.environ['HOME']
    env.update(npm_config_fund='false', npm_config_audit='false', npm_config_update_notifier='false')
    options = ['cache', 'offline', 'prefer_offline']
    if stage == 'install':
        options += ['registry', 'cafile', 'userconfig', 'proxy', 'https_proxy', 'noproxy']
        for name in ('NODE_EXTRA_CA_CERTS', 'SSL_CERT_FILE', 'SSL_CERT_DIR',
                     'HTTP_PROXY', 'HTTPS_PROXY', 'NO_PROXY', 'http_proxy', 'https_proxy', 'no_proxy'):
            if name in os.environ:
                env[name] = os.environ[name]
    else:
        # Do not re-read the user's registry credentials for npm run build.
        env['npm_config_userconfig'] = os.devnull
    for option in options:
        key = 'npm_config_' + option
        value = os.environ.get(key, os.environ.get(key.upper()))
        if value is not None:
            env[key] = value
    return env


def supervisor_busy(root: Path) -> bool:
    """The lock spans startup and worker drain, unlike the control listener."""
    import fcntl
    try:
        fd = os.open(root / 'run/supervisor.lock', os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except FileNotFoundError:
        return False
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise ValueError('unexpected supervisor lock type')
        try:
            fcntl.flock(fd, fcntl.LOCK_SH | fcntl.LOCK_NB)
        except BlockingIOError:
            return True
        return False
    finally:
        os.close(fd)


def installed_http_server(root: Path) -> str:
    """Also verify starts through systemd or launchd, which bypass deploy.py."""
    from autograde.pilot_config import load_pilot_config
    profile = load_profile(root / 'deployment.json')
    selected = profile.get('http_server', 'builtin-pilot')
    values = load_pilot_config(root / 'pilot.csv').values
    if values['http_server'] != selected:
        raise ValueError('http_server mismatch between deployment.json and pilot.csv')
    if values.get('instructor_rubric_web_enabled', False) != profile.get('instructor_rubric_web_enabled', False):
        raise ValueError('instructor_rubric_web_enabled mismatch between deployment.json and pilot.csv')
    return selected


def control(root: Path, command: str, timeout: float = 3) -> dict:
    address = root / 'run' / 'control.sock'
    with socket.socket(socket.AF_UNIX) as client:
        client.settimeout(timeout)
        client.connect(str(address))
        client.sendall((command + '\n').encode('ascii'))
        reply = client.recv(8192)
    return json.loads(reply)


def terminate(children: list[subprocess.Popen], grace: float = 15, *, portal_guard=None) -> None:
    # Popen retains ownership of unreaped child PIDs. No unrelated PID file is used.
    for child in children:
        if child.poll() is None:
            try:
                if child is portal_guard:
                    # Let the application close its own active grading helpers.
                    child.terminate()
                else:
                    os.killpg(child.pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
    deadline = time.monotonic() + grace
    for child in children:
        try:
            child.wait(timeout=max(0.01, deadline - time.monotonic()))
        except subprocess.TimeoutExpired:
            try:
                os.killpg(child.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            child.wait(timeout=5)


def guard(argv: list[str], *, asgi=False, report_fd=None, watch_owner=False) -> None:
    """Keep the session leader alive until its whole process group is stopped.

    A web server may exit while one of its workers survives. The guard remains
    the live owner of the group, so cleanup never depends on a recycled PID.
    """
    if not argv or os.getsid(0) != os.getpid():
        raise ValueError('process guard requires its own new session')
    stopping = False

    def stop(*_):
        nonlocal stopping
        stopping = True

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)

    # In supervised mode stdin is a private, never-written pipe. EOF means
    # our owner has gone away, even after SIGKILL. Each guard holds a copy
    # of the supervisor lock until its entire process group is shut down.
    def owner_lost(timeout):
        if not select.select([0], [], [], timeout)[0]:
            return False
        try:
            print('{"event":"supervisor_lost"}', file=sys.stderr, flush=True)
        except OSError:
            pass  # A log write must not prevent the normal application drain.
        return True

    try:
        if watch_owner and owner_lost(0):
            return
        # Never give the application the owner pipe, lock or report writer.
        process = subprocess.Popen(argv, stdin=subprocess.DEVNULL, close_fds=True)
        while process.poll() is None and not stopping:
            if not watch_owner:
                time.sleep(0.1)
            elif owner_lost(0.1):
                stopping = True
        started = time.monotonic()
        requested = stopping and process.poll() is None
        expired = False
        if asgi and process.poll() is None:
            process.terminate()
        else:
            # This signal also reaches the guard, whose handler remains installed.
            os.killpg(os.getpgrp(), signal.SIGTERM)
        if process.poll() is None:
            try:
                process.wait(timeout=ASGI_PORTAL_GRACE if asgi else 10)
            except subprocess.TimeoutExpired:
                expired = True
        if asgi:
            # The guard itself is always reaped with its process group. Report
            # the actual application result first, through a private pipe the
            # portal and its helpers never inherit. No process IDs or arguments.
            outcome = 'timeout' if expired else 'clean' if requested and process.returncode == 0 else 'failed'
            if report_fd is not None:
                try:
                    os.write(report_fd, outcome.encode('ascii'))
                except OSError:
                    pass
                finally:
                    os.close(report_fd)
            print(json.dumps({'event': 'portal_stopped', 'outcome': outcome,
                              'elapsed_ms': round((time.monotonic() - started) * 1000)}),
                  file=sys.stderr, flush=True)
            os.killpg(os.getpgrp(), signal.SIGTERM)
        # Allow ordinary workers to flush; then kill this still-owned group,
        # including the guard itself and any surviving descendant.
        time.sleep(0.2)
    finally:
        os.killpg(os.getpgrp(), signal.SIGKILL)


def check_first_start(root: Path, setup: dict) -> None:
    # An early start writes logs and makes an interrupted account setup indistinguishable
    # from a previously used server. Do not inspect live SQLite files on a normal restart.
    if ('scripts/deploy/first_admin.py' in setup.get('source_manifest', {})
            and not os.path.lexists(root / 'run/supervisor.lock')):
        from first_admin import check_admin
        if check_admin(root) != 'ready':
            raise ValueError('첫 관리자 준비를 확인할 수 없습니다. 시작 전에 setup-status를 실행하세요.')


def serve(root: Path, commands: dict[str, list[str]] | None = None) -> int:
    import fcntl
    root = root.resolve(strict=True)
    if os.getuid() == 0:
        raise ValueError('Run application processes as the installation owner, not root.')
    run = root / 'run'
    if run.is_symlink() or run.stat().st_uid != os.getuid() or run.stat().st_mode & 0o077:
        raise ValueError('run directory must belong to this user with mode 0700')
    address = run / 'control.sock'
    if len(os.fsencode(address)) > 100:
        raise ValueError('installation path is too long for a private control socket')
    # Creating even an idle lock file makes a pristine restore target ineligible.
    # Check first, then recheck the authoritative installation under the lock.
    setup = json.loads((root / 'installation.json').read_text())
    if setup.get('status') == 'restore-pending' or setup.get('for_restore'):
        raise ValueError('restore_pending · 복원이 끝나기 전에는 서비스를 시작할 수 없습니다.')
    if commands is None:
        check_first_start(root, setup)
    with open(run / 'supervisor.lock', 'a', opener=lambda p, f: os.open(p, f, 0o600)) as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        installation = json.loads((root / 'installation.json').read_text())
        if (installation.get('status') != 'installed'
                or os.path.lexists(run / 'upgrade.json')):
            raise ValueError('complete installation or run recover-upgrade before starting the supervisor')
        binaries = installation['binaries']
        asgi = False
        if commands is None:
            # A service manager may start this executable directly.
            from deploy import verify_installed_web
            verify_installed_web(root, installation)
            asgi = installed_http_server(root) == 'uvicorn-asgi'
            commands = {
                'portal': [str(root / '.venv/bin/python'), '-m', 'autograde.pilot_portal_cli',
                           '--config', str(root / 'pilot.csv'), '--isolated'],
                'web': [binaries['node'], str(root / 'source/web/node_modules/next/dist/bin/next'),
                        'start', '--hostname', '127.0.0.1', '--port', '18082'],
            }
        if address.exists():
            if not stat.S_ISSOCK(address.lstat().st_mode):
                raise ValueError('unexpected control socket path')
            address.unlink()
        children, streams = {}, []
        stopping = False
        report_fd = None

        def finish():
            nonlocal report_fd
            try:
                terminate(list(children.values()), grace=ASGI_SUPERVISOR_GRACE if asgi else 15,
                          portal_guard=children.get('portal') if asgi else None)
                for child in children.values():
                    child.stdin.close()
                children.clear()
                if report_fd is not None:
                    try:
                        value = os.read(report_fd, 32)
                    except OSError:
                        value = b''
                    return {b'clean': 'clean', b'timeout': 'timeout', b'failed': 'failed'}.get(value, 'unknown')
            finally:
                if report_fd is not None:
                    os.close(report_fd)
                    report_fd = None

        def shutdown(*_):
            nonlocal stopping
            stopping = True

        previous = {sig: signal.signal(sig, shutdown) for sig in (signal.SIGTERM, signal.SIGINT)}
        try:
            with socket.socket(socket.AF_UNIX) as listener:
                listener.bind(str(address))
                address.chmod(0o600)
                listener.listen(4)
                listener.settimeout(0.5)
                environment = dict(os.environ, NODE_ENV='production', PYTHONUNBUFFERED='1')
                environment.pop('PYTHONPATH', None)
                environment.pop('NODE_OPTIONS', None)
                directories = list(dict.fromkeys(str(Path(path).parent) for path in binaries.values()))
                environment['PATH'] = os.pathsep.join(directories) + os.pathsep + environment.get('PATH', '')
                for name, argv in commands.items():
                    stream = open(root / 'logs' / (name + '.log'), 'ab',
                                  opener=lambda p, f: os.open(p, f, 0o600))
                    streams.append(stream)
                    mode, inherited = ['--guard'], ()
                    if asgi and name == 'portal':
                        report_fd, writer = os.pipe()
                        mode, inherited = ['--guard-asgi-report', str(writer)], (writer,)
                    try:
                        if inherited:
                            os.set_blocking(report_fd, False)
                        children[name] = subprocess.Popen([sys.executable, str(Path(__file__).resolve()),
                            '--watch-owner', *mode, *argv],
                            cwd=root / 'source/web' if name == 'web' else root,
                            env=web_environment(argv[0]) if name == 'web' else environment,
                            stdin=subprocess.PIPE, stdout=stream, stderr=stream,
                            start_new_session=True, pass_fds=(lock.fileno(), *inherited))
                    finally:
                        for descriptor in inherited:
                            os.close(descriptor)
                while not stopping:
                    if any(child.poll() is not None for child in children.values()):
                        return 1
                    try:
                        connection, _ = listener.accept()
                    except socket.timeout:
                        continue
                    with connection:
                        connection.settimeout(2)
                        try:
                            command = connection.recv(64).decode('ascii').strip()
                            result = {'running': True, 'http_server': 'uvicorn-asgi' if asgi else 'builtin-pilot',
                                      'processes': {name: p.pid for name, p in children.items()}}
                            if asgi:
                                result['supports_stop_report'] = True
                            if command == 'stop-report' and asgi:
                                stopping = True
                                result = {'running': False, 'portal_shutdown': finish()}
                            elif command == 'stop':
                                result['stopping'] = True
                                stopping = True
                            elif command != 'status':
                                result = {'error': 'unknown_command'}
                            connection.sendall(json.dumps(result).encode())
                        except (OSError, UnicodeError):
                            continue
                return 0
        finally:
            finish()
            if address.exists() and stat.S_ISSOCK(address.lstat().st_mode):
                address.unlink()
            for stream in streams:
                stream.close()
            for sig, handler in previous.items():
                signal.signal(sig, handler)


if __name__ == '__main__':
    args = sys.argv[1:]
    watch_owner = args[:1] == ['--watch-owner']
    if watch_owner:
        args = args[1:]
    if len(args) > 2 and args[0] == '--guard-asgi-report':
        guard(args[2:], asgi=True, report_fd=int(args[1]), watch_owner=watch_owner)
        raise SystemExit(1)
    if args and args[0] in ('--guard', '--guard-asgi'):
        guard(args[1:], asgi=args[0] == '--guard-asgi', watch_owner=watch_owner)
        raise SystemExit(1)
    parser = argparse.ArgumentParser()
    parser.add_argument('--root', type=Path, required=True)
    args = parser.parse_args()
    raise SystemExit(serve(args.root))
