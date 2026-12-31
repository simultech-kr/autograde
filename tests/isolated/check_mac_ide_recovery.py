"""Fresh .61 installation and same-path replacement on a disposable Apple Silicon Mac.

Use python3.12 -IB as a regular user. --media contains Autograde-Server-R10.49.61.
Use a new private --output outside the media for each edition. Only synthetic
accounts and loopback listeners are used. No live installation is an input.
"""
from argparse import ArgumentParser
from contextlib import ExitStack, contextmanager, redirect_stderr, redirect_stdout
import os
from pathlib import Path
import sys
from traceback import walk_tb
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE), str(ROOT), str(ROOT / 'src')]

import check_mac_field_release as field
from check_mac_ide_release import _probe
from ide_update_payload import inspect_files
from institution_guard import exclusive_rehearsal
from scripts.maintenance import qa_run
from scripts.portal_update import ide_release as current
from scripts.qa_files import _cli_path

IDE_HISTORY = dict(learning_checkpoints=2, ide_extension_releases=1, ide_extensions_published=1,
                   checkpoint_history_compared=True, extension_history_compared=True)


def require_lookup_tools(detached):
    """A .63 restore without direct comparison requires both pinned .63 tools."""
    if detached is None:
        return
    from hashlib import sha256
    from check_mac_receipt_continuity import Detached
    from scripts import build_lookup_continuity as build
    from scripts.portal_update import lookup_install
    if (type(detached) is not Detached or detached.release is not lookup_install
            or build.release is not lookup_install or detached.copy_pin != build.PINS[build.COPY]
            or {build.TOOL: sha256(detached.binary).hexdigest(),
                build.COPY: sha256(detached.checker).hexdigest()} != build.PINS):
        raise ValueError('Use the verified .63 continuity and copy tools.')


def _exercise(media, work, edition, *, upgrade_first=False, receiver=None, detached=None, replacement=None,
              lookup=False):
    account, institution = field.account, field.first.institution
    install, upgrade = account.install, account.upgrade
    target = install.host()
    before, after, release = 60, 61, current
    if lookup:
        from scripts.portal_update import lookup_install
        from check_mac_lookup_release import _installed as inspect_receipt_files
        assert upgrade_first and replacement is not None and receiver is None
        before, after, release = 62, 63, lookup_install
        assert release.previous.previous is current
    elif replacement is not None:
        from scripts.portal_update import receipt_install
        from receipt_installed_files import inspect_receipt_files
        assert upgrade_first and receiver is None
        before, after, release = 61, 62, receipt_install
    versions = {before: release.previous, after: release}
    assert target == 'macos-arm64' and (lookup or versions[61] is current)
    assert all(spec.VERSION == f'R10.49.{n}' for n, spec in versions.items())
    stage = work / 'trial'
    stage.mkdir(mode=0o700)
    root = stage / 's'
    starts, assignments, materials, payloads, history, admin, results = [], [], [], [], [], [], []
    proxy, course, login = install._proxy, install._course, institution._login
    recover, navigate = install.verify_recovered, install._portal_navigation

    @contextmanager
    def observed_proxy(path, config, env, web):
        assert path == root
        with proxy(path, config, env, web), field.seat.activity_route(web):
            number = before if upgrade_first and not starts else after
            inspected = _probe(path, web, number, versions)
            if replacement is not None:
                inspected.update(inspect_receipt_files(path, number))
            starts.append(inspected)
            yield

    def original_class(source, path, env, web, api, owner, image):
        # Reuse the authenticated instructor from the real first-class flow.
        # Do not replay the enrollment factor or expose it in a handover file.
        sessions = []

        def observe_login(demo, server, user, password):
            teacher, location = login(demo, server, user, password)
            assert user == 'owner' and server is web
            sessions.append((demo, teacher))
            return teacher, location

        with patch.object(institution, '_login', observe_login):
            state = course(source, path, env, web, api, owner, image)
        (demo, teacher), = sessions
        assignments.append((state.course, state.assignment))
        material = upgrade._publish_material(demo['field'], teacher, web, state.course)
        student, csrf = install._login(demo, web, '990001', state.pin)
        upgrade._check_material(student, state.course, material[0], received=False)
        student.request('/student/api/logout', form={'csrf': csrf})
        materials.append(material)
        return state

    class Operations(install.OperationsTrial):
        def request(self, action, *args, **kwargs):
            reply = super().request(action, *args, **kwargs)
            if action in ('rehearse', 'restore') and reply['ok']:
                checked = reply['ide_history']
                assert checked == IDE_HISTORY and all(type(checked[k]) is type(v) for k, v in IDE_HISTORY.items())
                assert reply['started'] is False and reply['checks']['external_digest_checked'] is True
                assert reply['roster_compared'] and reply['roster_counts']['platform_enrollments'] > 0
                official = reply['official']
                assert official['receipts'] == official['results'] == official['published'] == 2
                history.append(dict(action=action, **checked, official=official, roster=reply['roster_counts']))
                self.comparison = reply
            return reply

        def snapshot(self, vault, reference):
            # Both snapshots are made with the server stopped. Populate only
            # the first installation, before its real operator backup.
            assert reference == root / 'data' and self.stage == stage
            # A released supervisor.lock can remain on disk after shutdown.
            self.request('status', ok=False, expected_code='stopped')
            if not payloads:
                assert not (stage / 'offline').exists()
                payloads.append(inspect_files(root, *assignments[0], seed=True))
            else:
                assert (stage / 'offline/data').is_dir()
                assert inspect_files(root, *assignments[0]) == payloads[0]
            snapshot = super().snapshot(vault, reference)
            if detached is not None and len(history) == 1:
                detached.seal(self, reference, snapshot, self.comparison)
            return snapshot

        def restore(self, path, reference, snapshot):
            assert path == root and reference == stage / 'offline/data'
            assert not path.samefile(reference.parent)
            # The original trial also refuses a bad digest, wrong confirmation
            # and a second restore. It verifies revocation before restarting.
            if detached is None:
                super().restore(path, reference, snapshot)
            else:
                detached.restore(self, path, reference, snapshot)
            assert inspect_files(root, *assignments[0]) == payloads[0]

        def receipt(self):
            result = super().receipt()
            if detached is not None:
                result.update(restore_history_verified=False, detached=detached.receipt())
            return result

    def recovered(state, web, api, *, inspect_admin):
        def inspect(owner, csrf):
            inspect_admin(owner, csrf)
            status = field.board(web, owner.cookie)
            field.check_backup_baseline(status)
            health = dict(status['overview']['health'])
            for key in ('백업 이후 IDE 작업 저장본', '백업 이후 IDE 확장 등록·승인·철회'):
                assert health[key] == '변경 없음'
            grant = field.accounts.administrator(owner, state)
            assert grant['grant_from_backup'] is True
            admin.append(grant)

        return recover(state, web, api, inspect_admin=inspect)

    def navigation(path, teacher, student, key, **kwargs):
        report = navigate(path, teacher, student, key, **kwargs)
        (course_key, assignment), = assignments
        assert key == course_key
        field.check_faculty(teacher, teacher.request(f'/courses/{key}/instructor'), 60)
        field.accounts.verify_teacher(teacher)
        field.board(teacher.server, teacher.cookie, expected=403)
        (material, collection, commit), = materials
        assert b'<code>' + commit + b'</code>' in teacher.request(collection)
        upgrade._check_material(student, key, material, received=True)
        scores = [60, 100]
        field.student_navigation(student, key, scores, mac=True)
        field.check_student_score(student, key, assignment, scores)
        results.append(scores)
        return report

    with patch.object(account, 'VERSIONS', versions), \
            patch.object(field.seat.assets, '_route', field.seat.seat_route), \
            patch.multiple(install, compact_release=versions.__getitem__, OperationsTrial=Operations,
                           _proxy=observed_proxy, _course=original_class, verify_recovered=recovered,
                           _portal_navigation=navigation):
        if upgrade_first:
            import ide_transition_trial
            prior = account.inputs(media, work, before, edition, target)
            if replacement is not None:
                selected = replacement(work, edition, target)
            elif receiver is None:
                selected = account.inputs(media, work, after, edition, target)
            else:
                from ide_recovery_inputs import from_intake
                selected = from_intake(media, receiver, work, prior, target)
            report = ide_transition_trial.run(media, stage, prior, selected, payloads,
                                              release=release, detached=detached)
            if detached is not None:
                report.update(restore_history_verified=False, detached=detached.receipt())
            report['intake_only'] = receiver is not None
            if receiver is not None:
                report['intake_zip_sha256'] = current.INTAKE_ZIP_PIN
                report['rebuild_sha256'] = current.REBUILD_PIN
        else:
            selected = account.inputs(media, work, after, edition, target)
            report = install.run_trial(stage, selected)

    assert report['ok'] and report['restored'] and report['clean_stops'] == 2
    assert report['release'] == release.VERSION and report['wheel_sha256'] == release.WHEEL
    assert report['operations_sha256'] == release.OPERATIONS_PIN and report['tool_sha256'] == release.SETUP_PIN
    assert len(starts) == 2 and len(admin) == 1 and results == [[60, 100]]
    expected = ['rehearse', 'restore', 'rehearse'] if detached is None else ['rehearse', 'rehearse']
    assert [row['action'] for row in history] == expected
    assert inspect_files(root, *assignments[0]) == payloads[0]
    assert (stage / 'offline/data').is_dir()
    return dict(report, installed_starts=starts, original_installation_isolated=True, ide_history=history,
                ide_files_verified_after_reopening=True, ide_backup_status=dict(checkpoints='same', extensions='same'),
                admin_grant_verified=True, faculty_operations_denied=403, student_pdf_and_download_history=True,
                content_commit_preserved=True, student_latest_and_previous_best=results[0],
                browser_widths=list(field.WIDTHS), next_student_score_refreshed=True)


def trial(media: Path, work: Path, edition: str, *, upgrade_first=False, receiver=None,
          detached=None, replacement=None, lookup=False) -> dict:
    if not (__debug__ and sys.flags.isolated and sys.flags.dont_write_bytecode
            and sys.version_info[:2] == (3, 12) and os.getuid() == os.geteuid() != 0):
        raise RuntimeError('Use python3.12 -IB as a regular user.')
    assert edition in ('standard', 'google') and media.is_dir()
    if lookup:
        require_lookup_tools(detached)
    assert detached is None or not upgrade_first or replacement is not None
    assert work.is_dir() and not work.is_symlink() and not any(work.iterdir())
    assert receiver is None or (upgrade_first and receiver.is_file() and receiver.resolve(strict=True) == receiver)
    media, work = media.resolve(strict=True), work.resolve(strict=True)
    assert not work.is_relative_to(media) and work.stat().st_uid == os.getuid()
    assert not work.stat().st_mode & 0o077
    with exclusive_rehearsal(), ExitStack() as stack:
        stack.callback(os.umask, os.umask(0o077))
        # Browser assertions and child failures can contain cookies, IDs and
        # form values. Expose only a fixed error type and QA source locations.
        log = stack.enter_context(open(os.devnull, 'w'))
        with redirect_stdout(log), redirect_stderr(log):
            try:
                return _exercise(media, work, edition, upgrade_first=upgrade_first, receiver=receiver,
                                 detached=detached, replacement=replacement, lookup=lookup)
            except Exception as error:
                frames = [(Path(frame.f_code.co_filename), line) for frame, line in walk_tb(error.__traceback__)]
                locations = ' / '.join(f'{p.name}:{n}' for p, n in frames if p.parent == HERE)
                code = f' [{detached.failure}]' if detached is not None and detached.failure else ''
                revision = '.63' if lookup else '.62' if replacement is not None else '.61'
                raise RuntimeError(f'{revision} recovery failed ({type(error).__name__}){code} at {locations}') from None


def main():
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('--media', type=_cli_path, required=True)
    parser.add_argument('--edition', choices=('standard', 'google'), required=True)
    parser.add_argument('--upgrade-first', action='store_true',
                        help='Install .60 and apply the issued .61 update before the replacement trial.')
    parser.add_argument('--receiver', type=_cli_path,
                        help='With --upgrade-first use the pinned intake ZIP instead of a new .61 installer.')
    parser.add_argument('--output', type=_cli_path, required=True)
    args = parser.parse_args()
    if args.receiver and not args.upgrade_first:
        parser.error('--receiver requires --upgrade-first')
    os.umask(0o077)
    with qa_run.attempt(args.output, args.media) as (work, summary):
        report = trial(args.media, work, args.edition, upgrade_first=args.upgrade_first, receiver=args.receiver)
        size = sum(p.stat().st_size for p in work.rglob('*') if not p.is_symlink() and p.is_file())
        summary.update(passed=True, production_approved=False, result=report, temporary_file_bytes=size)
    print('Synthetic installation and replacement verified.')


if __name__ == '__main__':
    main()
