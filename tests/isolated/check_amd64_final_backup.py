"""Offline Ubuntu amd64 .61 final-backup exercise for both frozen server editions.

Run with python3.12 -ISB, --kits <server folder>, --node <v26.15.1 tar.gz>,
--tool <Autograde-Continuity.pyz> and --output <new json>. APT preparation
uses a separate empty container. No socket, host volumes, users or services.
The actual CLI must reject this partial installation. Positive coverage is the
packaged sealing and recovery engine and installed deployer, not CLI approval.
"""
from argparse import ArgumentParser
from base64 import b64encode
from copy import deepcopy
from hashlib import sha256
from inspect import getsource
import json
import os
from pathlib import Path
import signal
import sys
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_amd64_ide_release as base

PIN = "69fd2418acaf92c5f145ee4d7db39c8a18ef81af181fd98d25be13788aab34b4"


def _guest():
    from pathlib import Path
    from types import SimpleNamespace
    import json
    import os
    import secrets
    import subprocess
    import sys

    from autograde import deployment_backup as backup
    from autograde.course_admin import CourseAdminService
    from autograde.extension_distribution import ExtensionDistribution
    from autograde.instructor_identity import InstructorIdentityStore
    from autograde.instructor_sessions import totp
    from autograde.platform_auth import create_or_load_auth_secret
    from autograde.platform_state import PlatformStateStore
    from autograde.settings import AppPaths

    root = Path.cwd()
    assert os.getuid() == 1000 and Path(sys.prefix).parent == root
    assert not any((root / 'data').iterdir()) and not Path('/var/run/docker.sock').exists()
    tool = root.parent / 'Autograde-Continuity.pyz'
    sys.path[:0] = [str(tool), str(root / 'source/scripts/deploy')]
    from scripts.portal_setup import continuity as final, driver, ide_recovery, operations as ops
    import deploy
    assert all(m.__file__.startswith(str(tool) + '/') for m in (final, driver, ops))
    assert Path(deploy.__file__) == root / 'source/scripts/deploy/deploy.py'
    profile = json.loads((root / 'deployment.json').read_bytes())
    state = json.loads((root / 'installation.json').read_bytes())
    release = state['release_id']
    assert state == dict(release_id=release, offline_fixture=True)
    vault = root.parent / 'vault'
    vault.mkdir(mode=0o700)
    env = driver.environment(vault)

    def execute(command, *args):
        if command == 'status':
            return dict(ok=True, result=deploy.status(root))
        if command == 'rehearse':
            return ops._execute(root, env, command, *args)
        assert command == 'restore'
        flags = {k[2:].replace('-', '_'): v for k, v in zip(args[::2], args[1::2], strict=True)}
        opts = SimpleNamespace(**flags, compare_data_root=None)
        return dict(ok=True, result=deploy.restore_installation(profile, root, state, opts))

    def refuse(action, code=None):
        try:
            action()
        except ValueError as exc:
            if code is not None:
                assert isinstance(exc, ops.Problem) and exc.code == code
            return True
        raise AssertionError('Unsafe recovery accepted')

    paths = AppPaths(root / 'data').ensure()
    (paths.root / '.operations').mkdir(mode=0o700, exist_ok=True)
    create_or_load_auth_secret(paths.platform_auth_secret)
    courses = CourseAdminService(PlatformStateStore(paths.database))
    courses.set_status('come2201', 'archived')
    preview = courses.deletion_preview('come2201')
    courses.delete_course('come2201', confirm_course='come2201', expected_state=preview['expected_state'])
    course = courses.create_course(code='qa101', name='QA', year=2027, semester='1')['course_key']
    courses.set_status(course, 'active')
    files = _payload(course, 'fixture', True)
    store = InstructorIdentityStore(paths.root / 'instructor-identities.sqlite3', browser_auth=True)
    store.initialize()
    password = secrets.token_hex(18)
    store.create('owner', '관리자', 'admin', password)
    store.check_ready()
    auth = store.browser
    auth.clock = lambda: 1800000000
    token, _ = auth.login('owner', password)
    seed = auth.begin_enrollment(token)
    auth.finish_enrollment(token, totp(seed, 60000000))

    def snapshot():
        entry = backup.create_snapshot(paths, vault, config=root / 'pilot.csv', release_id=release)
        return Path(entry['archive']), entry['snapshot_id'], entry['sha256']

    def seal(archive, sid, digest):
        scratch = vault / ('tmp-' + sid)
        scratch.mkdir(mode=0o700)
        return final.seal(root, release, archive, sid, digest, folder, scratch, env, execute)

    folder = vault / 'detached'
    older = snapshot()
    auth.clock = lambda: 1800000030
    auth.login('owner', password, totp(seed, 60000001))
    assert refuse(lambda: seal(*older)) and not folder.exists()
    archive, sid, digest = snapshot()
    reply = seal(archive, sid, digest)
    pin = reply['record_sha256']
    assert reply['ok'] and reply['latest_data_compared']
    record = final._load(folder, pin)
    assert record['history_counts']['reference_closures'] == 1
    assert record['ide_history'] == dict(learning_checkpoints=2, ide_extension_releases=1, ide_extensions_published=1)
    # No genuine installation receipt exists without system/Docker preflight.
    # The outside CLI must not operate on this harness, even with genuine pins.
    probe = subprocess.run(['/usr/bin/python3.12', '-ISB', tool, 'rehearse', '--json',
                            '--profile', root.parent / 'classroom.json', '--kits', root.parent,
                            '--archive', archive, '--record', folder, '--record-sha256', pin],
                           env=env, capture_output=True, timeout=60)
    assert probe.returncode == 1 and json.loads(probe.stdout)['code'] == 'integrity'

    def recover(apply=False, selected=sid, stamp=pin, source=archive):
        return final.recover(root, release, source, folder, stamp, apply, selected, execute)

    assert refuse(recover, 'fresh')
    # Model loss from the point of the witness. Use a new, empty data
    # directory and deny this uid access to the original directory.
    saved = paths.root.rename(vault / 'unavailable')
    (root / 'run/supervisor.lock').rename(vault / 'old.lock')
    paths.root.mkdir(mode=0o700)
    saved.chmod(0)
    try:
        assert not os.access(saved, os.R_OK | os.X_OK)
        assert refuse(lambda: recover(stamp='0' * 64))
        assert refuse(lambda: recover(source=older[0]))
        assert refuse(lambda: recover(True, selected=older[1]), 'confirmation')
        ledger = folder / 'closures.json'
        contents = ledger.read_bytes()
        ledger.write_bytes(contents + b' ')
        assert refuse(lambda: recover(True))
        ledger.write_bytes(contents)
        assert not any(paths.root.iterdir())
        trial, rehearsal = recover()
        assert trial == record and not rehearsal['restored'] and not any(paths.root.iterdir())
        current, result = recover(True)
        assert current == record and result['restored'] and result['access_review_confirmed']
        assert not result['started'] and not result['latest_data_compared']
        assert deploy.status(root)['running'] is False and _payload(course, 'fixture', False) == files
        assert refuse(lambda: recover(True), 'fresh')
        newer, post_sid, post_digest = snapshot()
        assert backup.rehearse_restore(newer, sha256=post_digest,
                                       compare_data_root=paths.root)['offline_checks_passed']
        ext = ExtensionDistribution(PlatformStateStore(paths.database), paths.root / 'ide-extensions')
        ext.withdraw(course, files[0], 'synthetic')
        assert not ext.list_for_student(course)
        stale = vault / 'stale'
        try:
            final.seal(root, release, newer, post_sid, post_digest, stale, vault, env, execute)
        except ide_recovery.Incomplete as exc:
            assert exc.args == ('extension_history_mismatch',)
        else:
            raise AssertionError('Stale extension approval accepted')
        assert not stale.exists()
    finally:
        saved.chmod(0o700)
    return dict(installation_receipt=False, cli_rejected_fixture=True, closures=1,
                checkpoints=2, published_extensions=1, identical_downloads=True,
                stale_mfa_rejected=True, stale_extension_rejected=True, detached=True,
                wrong_pin_rejected=True, wrong_archive_rejected=True, wrong_confirmation_rejected=True,
                nonempty_rejected=True, altered_ledger_rejected=True, rehearsed=True, restored=True,
                new_backup_rehearsed=True,
                latest_data_compared_on_restore=False, services_started=False)


def install_script(binary):
    source = getsource(base._payload) + '\n' + getsource(_guest) + '\nimport json\nprint(json.dumps(_guest()))\n'
    # Only adjust the generated fixture inputs, never the source in the delivery.
    original = base.install_script()
    line = 'profile = deployment_config.validate_profile(template)'
    assert original.count(line) == 1
    original = original.replace(line, "template.update(http_server='uvicorn-asgi', "
                                "instructor_assignment_languages='python')\n" + line)
    return original + """
from base64 import b64decode
tool = base / 'Autograde-Continuity.pyz'
tool.write_bytes(b64decode(%r, validate=True))
assert sha256(tool.read_bytes()).hexdigest() == %r
deploy.write_json(base / 'classroom.json', template)
deploy.write_json(target / 'deployment.json', profile)
deploy.write_json(target / 'installation.json', dict(offline_fixture=True, release_id=deploy.release_id(profile, manifest)))
probe = base / 'final.py'
probe.write_text(%r, encoding='utf-8')
result['final'] = json.loads(subprocess.check_output([py, '-IB', probe], cwd=target, timeout=360))
(base/'result.json').write_text(json.dumps(result))
""" % (b64encode(binary), PIN, source)


def verify(result):
    report = deepcopy(result)
    base.require(type(report) is dict and type(report.get('editions')) is dict, 'Missing amd64 evidence.')
    base._exact(report.pop('tool_sha256', None), PIN, 'tool_sha256')
    for edition, row in report['editions'].items():
        base.require(type(row) is dict, 'Missing amd64 edition.')
        base._exact(row.pop('final', None), dict(
            installation_receipt=False, cli_rejected_fixture=True, closures=1,
            checkpoints=2, published_extensions=1, identical_downloads=True,
            stale_mfa_rejected=True, stale_extension_rejected=True, detached=True,
            wrong_pin_rejected=True, wrong_archive_rejected=True, wrong_confirmation_rejected=True,
            nonempty_rejected=True, altered_ledger_rejected=True, rehearsed=True, restored=True,
            new_backup_rehearsed=True,
            latest_data_compared_on_restore=False, services_started=False), edition)
    base.verify(report)


def main():
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    for flag in ('kits', 'node', 'tool', 'output'):
        cli.add_argument('--' + flag, type=Path, required=True)
    options = cli.parse_args()
    options.architecture = 'amd64'
    base.require(sys.version_info[:2] == (3, 12) and sys.flags.isolated and sys.flags.no_site
                 and sys.dont_write_bytecode and __debug__ and os.getuid() == os.geteuid() != 0,
                 'Use python3.12 -ISB without sudo.')
    os.umask(0o077)
    options.output = options.output.absolute()
    base.require(not os.path.lexists(options.output)
                 and options.output.parent.resolve(strict=True) == options.output.parent,
                 'Specify a new report under an existing directory without links.')
    for sig in (signal.SIGTERM, signal.SIGHUP):
        signal.signal(sig, signal.default_int_handler)
    binary = base.compact.read(options.tool, 1 << 20)
    base.require(sha256(binary).hexdigest() == PIN, 'Use the pinned .61 companion.')
    script = install_script(binary)
    release = base.release
    base.require(sha256(base.compact.read(options.kits / 'SHA256SUMS', 1 << 20)).hexdigest() == release.DELIVERY_PIN,
                 'Use the pinned .61 server delivery.')
    with patch.multiple(base.compact, RELEASES={release.DELIVERY_PIN: release.VERSION}, DELIVERIES=(release,),
                        VERSIONS=(release,), INSTALL=script, Engine=base.MeasuredEngine):
        report = base.compact.rehearse(options)
    report['tool_sha256'] = PIN
    verify(report)
    base.save(options.output, report)
    print(json.dumps(dict(ok=True, release=base.release.VERSION, architecture='amd64', editions=base.compact.EDITIONS)))


if __name__ == '__main__':
    main()
