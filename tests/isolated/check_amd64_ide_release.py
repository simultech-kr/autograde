"""R10.49.61 Ubuntu amd64 offline installation, portal and IDE backup checks.

Use python3.12 -ISB as an ordinary user with the pinned local Ubuntu image.
Only the empty OS package fixture has a network. No services, real users,
classroom data, IDE binaries, host mounts or Google credentials are used.
"""
from argparse import ArgumentParser
from hashlib import sha256
from inspect import getsource
import json
import os
from pathlib import Path
import re
import signal
import subprocess
import sys
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE), str(ROOT)]

import check_compact_ubuntu as compact
from check_access_release import _compact, _exact
from ide_update_payload import _payload
from prepare_installed_ubuntu50 import Engine, require, save
from scripts.portal_update import ide_release as release


def _exercise():
    """Run only inside the installed interpreter, using a disposable data root."""
    from datetime import datetime, timezone
    from hashlib import sha256
    from io import BytesIO
    import json
    import os
    from pathlib import Path
    import sys
    from tempfile import TemporaryDirectory
    from types import SimpleNamespace

    from autograde import backup_checkpoints, backup_extensions, backup_ide_health
    from autograde import deployment_backup as backup, operations_web, recovery_report
    from autograde.backup_integrity import SnapshotCheckError
    from autograde.course_admin import CourseAdminService
    from autograde.extension_distribution import ExtensionDistribution
    from autograde.learning_checkpoints import LearningCheckpointStore
    from autograde.operations import OperationsService
    from autograde.platform_auth import create_or_load_auth_secret
    from autograde.platform_bundle import BundleStore
    from autograde.platform_state import PlatformStateStore
    from autograde.settings import AppPaths

    prefix = Path(sys.prefix).resolve(strict=True)
    modules = (backup_checkpoints, backup_extensions, backup_ide_health)
    for module in modules:
        installed = Path(module.__file__).resolve(strict=True)
        assert installed.is_relative_to(prefix)
        assert installed.read_bytes() == (prefix.parent / 'source/src/autograde' / installed.name).read_bytes()

    with TemporaryDirectory() as scratch:
        root = Path(scratch).resolve(strict=True)
        server = root / 'server'
        server.mkdir()
        os.chdir(server)
        paths = AppPaths(server / 'data').ensure()
        (paths.root / '.operations').mkdir(mode=0o700)
        create_or_load_auth_secret(paths.platform_auth_secret)
        courses = CourseAdminService(PlatformStateStore(paths.database))
        course = courses.create_course(code='qa101', name='QA', year=2027, semester='1')['course_key']
        courses.set_status(course, 'active')
        files = _payload(course, 'fixture', True)
        folder = root / 'backups'
        folder.mkdir()

        def status(saved, extensions, submitted='접수 0건 · 채점 0건 · 공개 0건'):
            web = SimpleNamespace(principal=SimpleNamespace(role='admin'),
                                  operations=OperationsService(paths, workers=[], cache_seconds=0))
            reply = operations_web.request(web, 'GET', '/instructor/operations/status', {}, {'scope': 'probe'})
            assert reply.status == 200 and not any(
                value in reply.body for value in (str(root), files[0], files[1], 'qa.vsix', 'qa-seat'))
            rows = dict(json.loads(reply.body)['overview']['health'])
            assert rows['백업 이후 정식 제출 기록'] == submitted
            assert rows['백업 이후 IDE 작업 저장본'] == saved
            assert rows['백업 이후 IDE 확장 등록·승인·철회'] == extensions

        def reject(snapshot, reason):
            try:
                backup.rehearse_restore(snapshot['archive'], sha256=snapshot['sha256'], compare_data_root=paths.root)
            except SnapshotCheckError as exc:
                assert exc.code == reason
                return exc.code
            raise AssertionError('Outdated IDE history accepted.')

        saved = backup.create_snapshot(paths, folder)
        status('변경 없음', '변경 없음')
        previous = paths.root.rename(server / 'preserved')
        options = dict(sha256=saved['sha256'], compare_data_root=previous)
        rehearsal = backup.rehearse_restore(saved['archive'], **options)
        assert rehearsal['offline_checks_passed'] and not rehearsal['services_started'] and not paths.root.exists()
        page = recovery_report.render({'ok': True, 'result': rehearsal}, saved['sha256'], 0.0)
        assert '백업에서 검증한 버전 2건' in page and '등록 VSIX 1건 중 배포 승인 1건' in page
        assert not any(value in page for value in (str(root), files[0], files[1], 'qa.vsix', 'qa-seat'))
        restored = backup.restore_snapshot(saved['archive'], paths.root, **options)
        assert restored['restored'] and _payload(course, 'fixture', False) == files
        for reply in (rehearsal, restored):
            checks = reply['checks']
            assert checks['checkpoint_history_compared'] is checks['extension_history_compared'] is True
            assert checks['learning_checkpoints'] == 2
            assert checks['ide_extension_releases'] == checks['ide_extensions_published'] == 1
        status('미확인', '미확인', '비교할 수 없음')
        saved = backup.create_snapshot(paths, folder)
        status('변경 없음', '변경 없음')
        extensions = ExtensionDistribution(PlatformStateStore(paths.database), paths.root / 'ide-extensions')
        extensions.withdraw(course, files[0], 'synthetic')
        assert not extensions.list_for_student(course)
        status('변경 없음', '변경 있음')
        withdrawn = reject(saved, 'extension_history_mismatch')
        newer = backup.create_snapshot(paths, folder)
        status('변경 없음', '변경 없음')

        code = root / 'sample-editor'
        (code / 'main.py').write_text('print(2)\n')
        data = BundleStore(root / 'sample-uploads').create_from_directory(code, kind='submission').path.read_bytes()
        work = LearningCheckpointStore(paths.database.with_name('state.sqlite3.learning-checkpoints'),
                                       BundleStore(paths.bundles))
        work.save(course_key=course, assignment_id='fixture', student_identity=sha256(b'qa-seat').hexdigest(),
                  idempotency_key='synthetic-recovery-2', source=BytesIO(data), content_length=len(data),
                  clock=lambda: datetime.now(timezone.utc), authorize=lambda: None)
        status('변경 있음', '변경 없음')
        changed = reject(newer, 'checkpoint_history_mismatch')
        os.chdir(prefix)
        return dict(installed_modules=len(modules), restored_checkpoints=checks['learning_checkpoints'],
                    restored_extensions=checks['ide_extensions_published'], downloads_identical=True,
                    matched_report=True, status_transitions=6, rejected=[withdrawn, changed])


def install_script():
    # Append probes to the frozen installation harness. Neither the .60 tool nor
    # the shipped .61 installer, server wheel and web sources are rewritten.
    source = getsource(_payload) + '\n' + getsource(_exercise) + '\nimport json\nprint(json.dumps(_exercise()))\n'
    return compact.INSTALL + """
assert number == 61 and arch == 'amd64'
check._contains(js, b'student-shared-seat', b'logout-other-tab', b'confirm-logout')
result['shared_seat_route'] = True
result['recovery'] = json.loads(subprocess.check_output([py, '-IB', base / 'field_probe.py'], timeout=120))
result['ide_recovery'] = json.loads(subprocess.check_output([py, '-IB', '-c', %r], timeout=180))
(base/'result.json').write_text(json.dumps(result))
""" % source


class MeasuredEngine(Engine):
    """Log logical input sizes only. They do not measure physical free space."""

    def docker(self, *args, **opts):
        reply = super().docker(*args, **opts)
        if args[:2] == ('start', '-ai'):
            size = os.fstat(opts['stdin'].fileno()).st_size
            self.inspect('container', args[2])
            layer = int(super().docker('container', 'inspect', '--size', '--format', '{{.SizeRw}}', args[2]))
            print(json.dumps(dict(temporary_tar_bytes=size, guest_writable_bytes=layer)), file=sys.stderr, flush=True)
        return reply


def verify(result):
    expected = dict(installed_modules=3, restored_checkpoints=2, restored_extensions=1, downloads_identical=True,
                    matched_report=True, status_transitions=6,
                    rejected=['extension_history_mismatch', 'checkpoint_history_mismatch'])
    require(isinstance(result, dict) and result.get('release') == release.VERSION
            and isinstance(result.get('editions'), dict) and set(result['editions']) == set(compact.EDITIONS),
            'Unexpected scope of amd64 trial.')
    _exact({k: v for k, v in result.items() if k != 'editions'},
           dict(ok=True, release=release.VERSION, architecture='amd64', ubuntu_image=compact.BASE,
                node_sha256=compact.NODE['amd64'], apt_network=True, install_network=False,
                started=False, production_approved=False), 'amd64 host')
    kits = _compact(release)

    def digest(value):
        return isinstance(value, str) and re.fullmatch('[a-f0-9]{64}', value)

    for edition, row in result['editions'].items():
        require(isinstance(row, dict), 'Missing amd64 edition')
        compact.verify_field(row)
        _exact(row, dict(
            ok=True, edition=edition, release=release.VERSION, machine='x86_64', ubuntu='24.04',
            node='v26.15.1', python=lambda v: isinstance(v, str) and re.fullmatch(r'3\.12\.\d+', v),
            kit_sha256=kits[f'Autograde-Compact-{edition}-ubuntu-amd64.zip'],
            server_sha256=release.ARCHIVES[edition], wheel_sha256=release.WHEEL,
            checked_files={'standard': 13836, 'google': 14204}[edition], source_files=447,
            inspect_sha256=digest, token_sha256=digest, web_runtime_sha256=digest,
            native_imports=True, npm_packages=66, pip_check=True, qa_packages=0, wasm_fallbacks=0,
            permission_slots_checked=True, shared_seat_route=True, enrollment_bundle_checked=True,
            account_history=True, account_tabs=5, first_submission_actions=True, synthetic_attempts=2,
            synthetic_latest_count=1, login_cookie_checked=True, menu_css_checked=True, menu_grid=True,
            fit_assets=dict(compact_css=True, instructor_js=True, materials_visit=True, python_menu=True,
                            routes=3, student_breadcrumb=True),
            faculty_seat=dict(faculty_routes=2, student_separate=True, synthetic_clock=True,
                              idle_seconds=1800, wrong_csrf=403, expired=401, revoked=401),
            operations_board=dict(teacher=403, administrator=200, aggregate_metrics=6,
                                  subscriber_scope=True, student_tabs=3, anonymous_links=False),
            score_refresh=dict(timer_cases=72, student_route=True, installed_modules=4),
            recovery=row['recovery'], ide_recovery=expected), edition)


def trial(options):
    require(sha256(compact.read(options.kits / 'SHA256SUMS', 1 << 20)).hexdigest() == release.DELIVERY_PIN,
            'Use the original .61 server distribution.')
    # Restrict the frozen host-side harness to a single delivery and CPU.
    with patch.multiple(compact, RELEASES={release.DELIVERY_PIN: release.VERSION}, DELIVERIES=(release,),
                        VERSIONS=(release,), INSTALL=install_script(), Engine=MeasuredEngine):
        result = compact.rehearse(options)
    verify(result)
    return result


def main():
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    for flag in ('kits', 'node', 'output'):
        cli.add_argument('--' + flag, type=Path, required=True)
    options = cli.parse_args()
    options.architecture = 'amd64'
    require(sys.version_info[:2] == (3, 12) and sys.flags.isolated and sys.flags.no_site
            and sys.dont_write_bytecode and __debug__ and os.getuid() == os.geteuid() != 0,
            'Use python3.12 -ISB without sudo.')
    os.umask(0o077)
    options.output = options.output.absolute()
    require(not os.path.lexists(options.output) and options.output.parent.resolve(strict=True) == options.output.parent,
            'Specify a new report under an existing directory without links.')
    for sig in (signal.SIGTERM, signal.SIGHUP):
        signal.signal(sig, signal.default_int_handler)
    result = trial(options)
    save(options.output, result)
    print(json.dumps(dict(ok=True, release=release.VERSION, architecture='amd64', editions=compact.EDITIONS)))


if __name__ == '__main__':
    try:
        main()
    except (KeyboardInterrupt, OSError, ValueError, subprocess.SubprocessError) as error:
        print(str(error) if isinstance(error, ValueError) else 'Ubuntu amd64 trial stopped.', file=sys.stderr)
        sys.exit(2)
