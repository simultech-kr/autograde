"""Exercise argument boundaries at deployment OS entry points."""
from pathlib import Path
import json
import os
import shutil
import subprocess
import sys

import pytest


ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / 'scripts' / 'deploy'


def _executable(path, content):
    path.write_text(content)
    path.chmod(0o755)


@pytest.mark.skipif(os.name == 'nt', reason='Bash wrappers run on POSIX hosts')
@pytest.mark.parametrize('filename', ['ubuntu.sh', 'macos.sh'])
def test_shell_syntax(filename):
    subprocess.run(['bash', '-n', str(SCRIPTS / filename)], check=True)


@pytest.mark.skipif(os.name == 'nt', reason='Bash wrapper runs on POSIX hosts')
@pytest.mark.parametrize('command', ['plan', 'rollback-plan'])
def test_macos_launcher_preserves_spaces_and_shell_metacharacters_as_arguments(tmp_path, command):
    scripts = tmp_path / 'source with spaces'
    scripts.mkdir()
    shutil.copy2(SCRIPTS / 'macos.sh', scripts / 'macos.sh')
    (scripts / 'deploy.py').write_text('import json,sys\nprint(json.dumps(sys.argv[1:]))\n')
    tools = tmp_path / 'tools'
    tools.mkdir()
    _executable(tools / 'uname', '#!/bin/sh\nprintf "%s\\n" Darwin\n')
    # The launcher must use its adjacent Python entry and forward an argv list.
    # A profile name resembling shell code must never execute that code.
    (tools / 'python3').symlink_to(sys.executable)
    profile = str(tmp_path / 'profile $(touch UNEXPECTED) with spaces.local')
    args = [command, '--profile', profile, '--name', '교수자 이름; echo not-a-command']
    result = subprocess.run(['bash', str(scripts / 'macos.sh'), *args],
                            cwd=tmp_path, capture_output=True, text=True,
                            env={**os.environ, 'PATH': str(tools) + os.pathsep + os.environ['PATH']})
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout) == args
    assert not (tmp_path / 'UNEXPECTED').exists()


@pytest.mark.skipif(os.name == 'nt', reason='Bash wrappers run on POSIX hosts')
@pytest.mark.parametrize(('filename', 'reported_platform'), [('ubuntu.sh', 'Darwin'), ('macos.sh', 'Linux')])
def test_launcher_refuses_wrong_host_before_running_python(tmp_path, filename, reported_platform):
    tools = tmp_path / 'tools'
    tools.mkdir()
    _executable(tools / 'uname', '#!/bin/sh\nprintf "%s\\n" "' + reported_platform + '"\n')
    _executable(tools / 'python3', '#!/bin/sh\ntouch PYTHON_WAS_RUN\n')
    result = subprocess.run(['bash', str(SCRIPTS / filename), 'install', '--profile', 'profile.local'],
                            cwd=tmp_path, capture_output=True, text=True,
                            env={**os.environ, 'PATH': str(tools) + os.pathsep + os.environ['PATH']})
    assert result.returncode == 2
    assert not (tmp_path / 'PYTHON_WAS_RUN').exists()


def test_windows_powershell_parses_when_runtime_is_available(tmp_path):
    powershell = shutil.which('pwsh') or shutil.which('powershell')
    if powershell is None:
        pytest.skip('PowerShell unavailable; Windows/WSL2 live acceptance remains separate')
    parser = tmp_path / 'check.ps1'
    parser.write_text('''param([string]$Target)
$tokens = $null
$parseErrors = $null
$null = [System.Management.Automation.Language.Parser]::ParseFile($Target, [ref]$tokens, [ref]$parseErrors)
if ($parseErrors.Count -gt 0) { $parseErrors | ForEach-Object { Write-Error $_ }; exit 1 }
exit 0
''')
    subprocess.run([powershell, '-NoProfile', '-NonInteractive', '-File', str(parser),
                    '-Target', str(SCRIPTS / 'windows.ps1')], check=True)


@pytest.fixture
def windows_launcher(tmp_path):
    """Exercise PowerShell's real native-command quoting without touching a WSL installation."""
    powershell = shutil.which('pwsh')
    if os.name == 'nt' or powershell is None:
        pytest.skip('Requires PowerShell on a POSIX host with a disposable wsl.exe shim')
    tools = tmp_path / 'tools'
    tools.mkdir()
    _executable(tools / 'wsl.exe', r'''#!/usr/bin/env python3
import json, os, pathlib, sys
a = sys.argv[1:]
if a == ['--list', '--verbose']:
    print('* Ubuntu-24.04   Stopped   2')
    sys.exit()
assert a[:3] == ['--distribution', 'Ubuntu-24.04', '--exec']
if a[3:] == ['cat', '/etc/os-release']:
    print('ID=ubuntu')
elif a[3:6] == ['wslpath', '-a', '-u'] and len(a) == 7:
    value = a[6].replace('\\', '/')
    if value.endswith('/bad-translation'):
        print('/first\n/second')
    elif value.startswith('D:/'):
        print('/mnt/d/' + value[3:])
    else:
        assert value.startswith('/')
        print(value)
elif a[3] == 'python3':
    pathlib.Path('forwarded.json').write_text(json.dumps(a))
    sys.exit(int(os.environ['MOCK_WSL_EXIT']))
else:
    raise SystemExit('unexpected WSL command')
''')
    def invoke(*args, code=0):
        env = dict(os.environ, OS='Windows_NT', PATH=str(tools) + os.pathsep + os.environ['PATH'],
                   MOCK_WSL_EXIT=str(code), POWERSHELL_TELEMETRY_OPTOUT='1', POWERSHELL_UPDATECHECK='Off')
        result = subprocess.run([powershell, '-NoProfile', '-NonInteractive', '-File', str(SCRIPTS / 'windows.ps1'),
                                 '-Distribution', 'Ubuntu-24.04', '-Profile', r'D:\설정 폴더\기관.local', *args],
                                env=env, cwd=tmp_path, capture_output=True, text=True, timeout=20)
        forwarded = tmp_path / 'forwarded.json'
        return result, json.loads(forwarded.read_text()) if forwarded.exists() else None
    return invoke


def test_windows_setup_status_checks_only_the_selected_installation(windows_launcher):
    result, forwarded = windows_launcher('-Command', 'Setup-Status')
    assert result.returncode == 0, result.stderr
    assert forwarded == ['--distribution', 'Ubuntu-24.04', '--exec', 'python3', str(SCRIPTS / 'deploy.py'),
                         'setup-status', '--profile', '/mnt/d/설정 폴더/기관.local']


@pytest.mark.parametrize('history', [False, True])
def test_windows_restore_forwards_each_path_and_digest_as_a_single_argument(windows_launcher, history):
    archive = r'D:\학기 보관\week 4; $(not-a-command).tar.gz'
    if history:
        snapshot = '20261215T005959Z-0123456789ab'
        extra = ['-ClosureHistory', r'D:\정리\파기 목록.json', '-ClosureSha256', 'b' * 64,
                 '-ConfirmAccessReview', snapshot]
        expected = ['--closure-history', '/mnt/d/정리/파기 목록.json', '--closure-sha256', 'b' * 64,
                    '--confirm-access-review', snapshot]
    else:
        extra = ['-CompareDataRoot', '/home/teacher/offline data']
        expected = ['--compare-data-root', '/home/teacher/offline data']
    result, forwarded = windows_launcher('-Command', 'Restore', '-Archive', archive, '-Sha256', 'A' * 64,
                                         *extra, code=7)
    assert result.returncode == 7, result.stderr
    assert forwarded == ['--distribution', 'Ubuntu-24.04', '--exec', 'python3', str(SCRIPTS / 'deploy.py'),
                         'restore', '--profile', '/mnt/d/설정 폴더/기관.local',
                         '--archive', '/mnt/d/학기 보관/week 4; $(not-a-command).tar.gz', '--sha256', 'A' * 64,
                         *expected]


@pytest.mark.parametrize('extra', [
    [], ['-CompareDataRoot', '/copy', '-Sha256', 'a' * 63],
    ['-Sha256', 'a' * 64], ['-Sha256', 'a' * 64, '-ClosureHistory', '/history'],
    ['-Sha256', 'a' * 64, '-ClosureHistory', '/history', '-ClosureSha256', 'g' * 64],
    ['-Sha256', 'a' * 64, '-ClosureHistory', '/history', '-ClosureSha256', 'b' * 64, '-CompareDataRoot', '/copy'],
    ['-Sha256', 'a' * 64, '-CompareDataRoot', '/copy\ninvalid'],
    ['-Sha256', 'a' * 64, '-CompareDataRoot', r'D:\bad-translation'],
])
def test_windows_restore_rejects_invalid_options_before_invoking_python(windows_launcher, extra):
    result, forwarded = windows_launcher('-Command', 'restore', '-Archive', '/backup.tar.gz', *extra)
    assert result.returncode != 0
    assert forwarded is None


@pytest.mark.parametrize('key,value', [('-Archive', '/backup.tar.gz'), ('-ConfirmAccessReview', 'other')])
def test_windows_restore_options_cannot_be_silently_ignored_by_install(windows_launcher, key, value):
    result, forwarded = windows_launcher('-Command', 'install', key, value)
    assert result.returncode != 0 and 'supported only by restore' in result.stderr
    assert forwarded is None


def test_windows_rollback_plan_never_accepts_backup(windows_launcher):
    result, forwarded = windows_launcher('-Command', 'rollback-plan', '-Backup', '/ignored')
    assert result.returncode != 0 and forwarded is None
    result, forwarded = windows_launcher('-Command', 'rollback-plan')
    assert result.returncode == 0, result.stderr
    assert forwarded[-3:] == ['rollback-plan', '--profile', '/mnt/d/설정 폴더/기관.local']


@pytest.mark.parametrize('command', ['upgrade', 'rollback'])
def test_windows_release_switch_requires_and_forwards_backup_pair(windows_launcher, command):
    result, forwarded = windows_launcher('-Command', command, '-Backup', '/missing-pin')
    assert result.returncode != 0 and forwarded is None
    result, forwarded = windows_launcher('-Command', command, '-Backup', r'D:\학기 자료\backup.tar.gz',
                                         '-BackupSha256', 'a' * 64)
    assert result.returncode == 0, result.stderr
    assert forwarded[-4:] == ['--backup', '/mnt/d/학기 자료/backup.tar.gz', '--backup-sha256', 'a' * 64]
