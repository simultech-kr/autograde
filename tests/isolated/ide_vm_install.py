"""Run the released setup and operations tools twice on a disposable Ubuntu guest."""
from contextlib import contextmanager
from unittest.mock import patch

import check_mac_field_release as field
from ide_update_payload import inspect_files
from ide_vm_update import IDE_CHECKS, VERSIONS, _probe, current


def run(args, work):
    account, institution = field.account, field.first.institution
    install, upgrade = account.install, account.upgrade
    target = install.host()
    assert target == 'ubuntu-arm64' and args.edition in ('standard', 'google')
    stage = work / 'install'
    stage.mkdir(mode=0o700)
    root = stage / 's'
    proxy, course, login = install._proxy, install._course, institution._login
    recover, navigate = install.verify_recovered, install._portal_navigation
    checks = {'starts': []}
    assignments, materials, payloads, history, boards, scores = [], [], [], [], [], []

    @contextmanager
    def observed_proxy(path, config, env, web):
        assert path == root
        with proxy(path, config, env, web):
            checks['starts'].append(_probe(path, web, 61))
            yield

    def original_class(source, path, env, web, api, owner, image):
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
        def request(self, action, *options, **kwargs):
            reply = super().request(action, *options, **kwargs)
            if action in ('rehearse', 'restore') and reply['ok']:
                checked = reply['ide_history']
                assert checked == IDE_CHECKS and all(type(checked[k]) is type(v) for k, v in IDE_CHECKS.items())
                assert reply['started'] is False and reply['checks']['external_digest_checked'] is True
                assert reply['roster_compared'] is True
                history.append(dict(action=action, **checked, official=reply['official'], roster=reply['roster_counts']))
            return reply

        def snapshot(self, vault, reference):
            assert reference == root / 'data' and self.stage == stage
            self.request('status', ok=False, expected_code='stopped')
            if not payloads:
                assert not (stage / 'offline').exists()
                payloads.append(inspect_files(root, *assignments[0], seed=True))
            else:
                assert (stage / 'offline/data').is_dir()
                assert inspect_files(root, *assignments[0]) == payloads[0]
            return super().snapshot(vault, reference)

        def restore(self, path, reference, snapshot):
            assert path == root and reference == stage / 'offline/data'
            assert not path.samefile(reference.parent)
            super().restore(path, reference, snapshot)
            assert inspect_files(root, *assignments[0]) == payloads[0]

    def recovered(state, web, api, *, inspect_admin):
        active = []

        def inspect(owner, csrf):
            inspect_admin(owner, csrf)
            active.append(field.authenticated(owner, csrf))
            status = field.board(web, owner.cookie)
            field.check_backup_baseline(status)
            health = dict(status['overview']['health'])
            for key in ('백업 이후 IDE 작업 저장본', '백업 이후 IDE 확장 등록·승인·철회'):
                assert health[key] == '변경 없음'
            boards.append(dict(checkpoints='same', extensions='same'))
            checks['admin'] = field.accounts.administrator(owner, state)

        result = recover(state, web, api, inspect_admin=inspect)
        (cookie, _), = active
        field.seat.session(web, cookie, expected=401)
        field.board(web, cookie, expected=401)
        return result

    def navigation(path, teacher, student, key, **kwargs):
        report = navigate(path, teacher, student, key, **kwargs)
        (course_key, assignment), = assignments
        assert key == course_key
        overview = teacher.request(f'/courses/{key}/instructor')
        assert b'data-faculty-scope=' in overview and f'/submissions?assignment_id={assignment}'.encode() in overview
        assert '접수 1건'.encode() in overview
        field.check_faculty(teacher, overview, 60)
        field.accounts.verify_teacher(teacher)
        field.board(teacher.server, teacher.cookie, expected=403)
        checks['faculty_history_denied'] = 403
        (material, collection, commit), = materials
        assert b'<code>' + commit + b'</code>' in teacher.request(collection)
        upgrade._check_material(student, key, material, received=True)
        field.student_navigation(student, key, [60, 100], mac=False)
        scores.append([60, 100])
        return report

    with (patch.object(account, 'VERSIONS', VERSIONS),
          patch.object(field.seat.assets, '_route', field.seat.seat_route),
          patch.multiple(install, compact_release=VERSIONS.__getitem__, OperationsTrial=Operations,
                         _proxy=observed_proxy, _course=original_class, verify_recovered=recovered,
                         _portal_navigation=navigation)):
        selected = account.inputs(args.media, work, 61, args.edition, target)
        report = install.run_trial(stage, selected)

    assert report['ok'] and report['restored'] and report['release'] == current.VERSION
    assert len(checks['starts']) == 2 and len(boards) == 1 and scores == [[60, 100]]
    assert [row['action'] for row in history] == ['rehearse', 'restore', 'rehearse']
    assert inspect_files(root, *assignments[0]) == payloads[0] and (stage / 'offline/data').is_dir()
    guard = dict(installed_guard_matched=True, anonymous_status=401, authenticated_status=200, no_store=True,
                 nonrenewing_reads=True, renewal_csrf_required=True, stale_session=401, bootstrap_scope_matched=True,
                 old_scope_rejected=True, browser=None)
    operations = dict(anonymous=401, teacher=403, administrator=200, logged_out=401, no_store=True,
                      read_only=True, session_scope=True, nonrenewing=True, student_navigation=True,
                      student_scores=scores[0], browser=None, verified_backup_baseline=True, faculty_caption=True)
    return dict(report, account_checks=checks, course_start=dict(after_restore_or_upgrade=1),
                faculty_seat=guard, operations_board=operations, original_installation_isolated=True,
                ide_history=history, ide_files_verified_after_reopening=True, ide_backup_status=boards[0],
                student_pdf_and_download_history=True, content_commit_preserved=True,
                student_latest_and_previous_best=scores[0])
