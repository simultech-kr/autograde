"""Rehearse .60 → .61 → .60 from the issued server and the update ZIP only.

Call trial under python3.12 -IB on a disposable Apple Silicon Mac. Pass the
media directory containing Autograde-Server-R10.49.60, the update ZIP and a
new, empty TemporaryDirectory. Never point work at an installation.
"""
from argparse import ArgumentParser
from contextlib import ExitStack, contextmanager, redirect_stdout
from hashlib import sha256
import json
import os
from pathlib import Path
import sys
from types import SimpleNamespace
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE), str(ROOT), str(ROOT / 'src')]

import check_mac_field_release as field
from ide_update_payload import inspect_files
from institution_guard import exclusive_rehearsal
from scripts.build_operations_update import PORTAL_61
from scripts.maintenance import qa_run
from scripts.qa_files import _cli_path
from scripts.portal_update import ide_release as current

VERSIONS = {60: field.current, 61: current}
IDE_CHECKS = dict(learning_checkpoints=0, checkpoint_history_compared=True,
                  ide_extension_releases=0, ide_extensions_published=0, extension_history_compared=True)


class _ScenarioJSON:
    """Compare the new checks separately from the frozen .60 common fields.

    Only the regression driver's JSON reader is adapted. The installed CLI,
    update tools, backup receipts and their comparisons run unmodified.
    """

    def __init__(self, with_ide_data, versions=VERSIONS):
        self.versions = versions
        before, after = sorted(versions)
        # Reader revision and number of receipts, across both switches.
        self.readers = ((before, 2), (after, 2), (after, 2), (after, 3), (before, 3), (before, 3))
        self.observed = []
        self.expected = dict(IDE_CHECKS)
        if with_ide_data:
            self.expected.update(learning_checkpoints=2, ide_extension_releases=1, ide_extensions_published=1)

    def __getattr__(self, name):
        return getattr(json, name)

    def loads(self, *args, **kwargs):
        reply = json.loads(*args, **kwargs)
        result = reply.get('result') if isinstance(reply, dict) else None
        if not isinstance(result, dict) or result.get('offline_checks_passed') is not True:
            return reply
        reader, submissions = self.readers[len(self.observed)]
        assert reply['ok'] is True
        checks = dict(result['checks'])
        assert checks['submission_receipts'] == submissions
        ide = {key: checks.pop(key) for key in IDE_CHECKS if key in checks}
        expected = self.expected if reader >= 61 else {}
        assert ide == expected and all(type(ide[k]) is type(v) for k, v in expected.items())
        self.observed.append(dict(reader=self.versions[reader].VERSION, submission_receipts=submissions, **ide))
        return {**reply, 'result': {**result, 'checks': checks}}


def _probe(root, web, number, versions=VERSIONS):
    source = root / 'source'
    site = root / '.venv/lib/python3.12/site-packages/autograde'
    wheel, = (source / 'release').glob('*.whl')
    digest = sha256(wheel.read_bytes()).hexdigest()
    assert digest == versions[number].WHEEL
    for name in ('backup_integrity.py', 'backup_health.py', 'operations_live_view.py',
                 'operations_readiness.py', 'instructor_web.py'):
        assert (site / name).read_bytes() == (source / 'src/autograde' / name).read_bytes()
    for name in ('backup_checkpoints.py', 'backup_extensions.py', 'backup_ide_health.py', 'instructor_course_opening.py'):
        packaged, installed = source / 'src/autograde' / name, site / name
        if number >= 61:
            assert installed.read_bytes() == packaged.read_bytes()
        else:
            assert not packaged.exists() and not installed.exists()
    field.seat.session(web, expected=401)
    field.board(web, expected=401)
    return dict(release=versions[number].VERSION, wheel_sha256=digest, installed_sources_matched=True)


def trial(media: Path, update_path: Path, work: Path, edition: str, *, with_ide_data=False,
          update=PORTAL_61, observe_start=None, observe_admin=None, submit_via_browser=None) -> dict:
    if not (__debug__ and sys.flags.isolated and sys.flags.dont_write_bytecode
            and sys.version_info[:2] == (3, 12) and os.getuid() == os.geteuid() != 0):
        raise RuntimeError('Use python3.12 -IB as a regular user.')
    account = field.account
    upgrade, switch = account.upgrade, account.switch
    target = upgrade.host()
    assert target == 'macos-arm64' and edition in ('standard', 'google')
    before, after = update.start, update.end
    assert (before, after) in ((60, 61), (61, 62), (62, 63))
    versions = {before: update.release.previous, after: update.release}
    if before == 62:
        # .62 was issued as an update plus a separately pinned Compact reconstruction.
        from scripts.portal_update import receipt_install, receipt_release
        assert versions[62] in (receipt_release, receipt_install) and receipt_install.previous is current
        versions[62] = receipt_install
    else:
        assert versions[61] is current and (after != 61 or versions[60] is field.current)
    assert all(spec.VERSION == f"R10.49.{n}" for n, spec in versions.items())
    expected_starts = (before, before, after, before)
    assert media.is_dir() and update_path.is_file() and not update_path.is_symlink()
    media, update_path = media.resolve(strict=True), update_path.resolve(strict=True)
    assert work.is_dir() and not work.is_symlink() and not any(work.iterdir())
    work = work.resolve(strict=True)
    assert not work.is_relative_to(media) and not work.is_relative_to(update_path.parent)
    proxy, recover, navigate = upgrade._proxy, upgrade.verify_recovered, upgrade._portal_navigation
    create_course, check_release = upgrade._course, upgrade._check_release
    replies = _ScenarioJSON(with_ide_data, versions)
    starts, score_views, boards, assignments = [], [], [], []
    web_receipt = {}
    stored = []

    @contextmanager
    def installation(*, prefix, dir):
        # Keep the installer and both slots until the receipt has been verified.
        assert (prefix, dir) == ('ag-setup-', '/tmp')
        folder = work / 'trial'
        folder.mkdir(mode=0o700)
        yield str(folder)

    def observed_course(*args, **kw):
        state = create_course(*args, **kw)
        assignments.append((state.course, state.assignment))
        return state

    def stopped_release(root, *args, **kw):
        check_release(root, *args, **kw)
        if with_ide_data:
            assert root == work / 'trial/server'
            stored.append(inspect_files(root, *assignments[0], seed=not stored))
            assert stored[-1] == stored[0]

    @contextmanager
    def observed_proxy(root, config, env, web):
        number = expected_starts[len(starts)]
        with proxy(root, config, env, web), field.seat.activity_route(web):
            starts.append(_probe(root, web, number, versions))
            if observe_start:
                starts[-1].update(observe_start(root, number))
            yield

    def observed_navigation(root, teacher, student, course, **kwargs):
        report = navigate(root, teacher, student, course, **kwargs)
        overview = teacher.request(f'/courses/{course}/instructor')
        field.check_faculty(teacher, overview, 60)  # .61 retains the .60 faculty menu.
        field.board(teacher.server, teacher.cookie, expected=403)
        scores = [100, 60] if starts[-1]['release'] == update.release.VERSION else [60, 100]
        field.student_navigation(student, course, scores, mac=True)
        (expected_course, assignment), = assignments
        assert course == expected_course
        field.check_student_score(student, course, assignment, scores)
        score_views.append(scores)
        return report

    def observed_recovery(state, web, api, *, inspect_admin):
        def inspect(owner, csrf):
            inspect_admin(owner, csrf)
            status = field.board(owner.server, owner.cookie)
            field.check_backup_baseline(status)
            health = dict(status['overview']['health'])
            labels = ('백업 이후 IDE 작업 저장본', '백업 이후 IDE 확장 등록·승인·철회')
            assert all(health[label] == '변경 없음' for label in labels)
            boards.append(dict(checkpoints='same', extensions='same'))
            if observe_admin:
                observe_admin(owner, status)

        with ExitStack() as hooks:
            if submit_via_browser:
                hooks.enter_context(submit_via_browser(state, web, web_receipt))
            return recover(state, web, api, inspect_admin=inspect)

    with exclusive_rehearsal(), ExitStack() as stack, redirect_stdout(sys.stderr):
        stack.callback(os.umask, os.umask(0o077))
        upgrade.local_docker()
        stack.enter_context(patch.object(account, 'VERSIONS', versions))
        stack.enter_context(patch.object(switch, 'TemporaryDirectory', installation))
        stack.enter_context(patch.object(field.seat.assets, '_route', field.seat.seat_route))
        stack.enter_context(patch.object(upgrade, 'COMPACT_RELEASES', (*upgrade.COMPACT_RELEASES, before, after)))
        for driver in (account.install, switch, upgrade):
            stack.enter_context(patch.object(driver, 'compact_release', versions.__getitem__))
        stack.enter_context(patch.multiple(upgrade, _proxy=observed_proxy, _course=observed_course,
                                           _check_release=stopped_release,
                                           verify_recovered=observed_recovery,
                                           _portal_navigation=observed_navigation, json=replies))
        assert upgrade.reviewed_pair(after) == (versions[before], update.release)
        assert update.release.WHEEL != versions[before].WHEEL
        account.inputs(media, work, before, edition, target)
        options = SimpleNamespace(media=work, cache_release=before, release=after, edition=edition,
                                  update=update_path, sha256=update.release.DELIVERIES[update.release.UPDATE],
                                  operator_status=False, interruptions=False)
        report = switch.run(options, work)
        if with_ide_data:
            # Compare the original with the upgraded and rolled-back programs
            # before reopening and again after the final HTTPS session.
            assert len(stored) == 3
            assert inspect_files(work / 'trial/server', *assignments[0]) == stored[0]
            report['ide_files_preserved'] = dict(versions=2, published_vsix=1, verified_after_both_switches=True)
    assert [s['release'] for s in starts] == [versions[n].VERSION for n in expected_starts]
    assert report['ok'] and report['clean_stops'] == 4 and report['rollback']['resubmission_preserved']
    assert len(replies.observed) == len(replies.readers) and len(boards) == 1
    if submit_via_browser:
        assert web_receipt
        report['web_receipt'] = web_receipt
    assert score_views == [[100, 60], [60, 100]]
    return dict(report, installed_starts=starts, restore_readers=replies.observed, ide_backup_status=boards[0],
                student_latest_and_previous_best=score_views, operator_status_tested=False, update_only=True,
                browser_widths=list(field.WIDTHS), next_student_score_refreshed=True)


def main():
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('--media', type=_cli_path, required=True)
    parser.add_argument('--edition', choices=('standard', 'google'), required=True)
    parser.add_argument('--output', type=_cli_path, required=True)
    parser.add_argument('--with-ide-data', action='store_true')
    args = parser.parse_args()
    os.umask(0o077)
    bundle = args.media / Path(current.UPDATE).stem / current.UPDATE
    with qa_run.attempt(args.output, args.media) as (work, report):
        result = trial(args.media, bundle, work, args.edition, with_ide_data=args.with_ide_data)
        size = sum(p.stat().st_size for p in work.rglob('*') if not p.is_symlink() and p.is_file())
        report.update(passed=True, production_approved=False, result=result, temporary_file_bytes=size)
    print(args.output / 'summary.json')


if __name__ == '__main__':
    main()
