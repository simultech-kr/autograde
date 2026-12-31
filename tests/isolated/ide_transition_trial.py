"""Exercise same-path replacement after an issued update in the same isolated lab."""
from contextlib import contextmanager
from hashlib import sha256
from io import BytesIO
import json
import os
import runpy
import secrets
import sys
import time
from types import SimpleNamespace
from zipfile import ZipFile

import check_setup_first_class as first
from ide_update_payload import inspect_files
from scripts.portal_setup import driver
from scripts.portal_update import ide_release as current


def command(argv, cwd, env):
    process = driver.invoke(argv, cwd, env, timeout=first.qa_timeout(900))
    if process.returncode:
        raise RuntimeError('Isolated deployment command failed')
    reply = json.loads(process.stdout)
    assert reply['ok'] is True
    return reply


def update_files(media, directory, release=current):
    data = first.read(media / release.UPDATE[:-4] / release.UPDATE, 24 << 20, release.DELIVERIES[release.UPDATE])
    directory.mkdir(mode=0o700)
    with ZipFile(BytesIO(data)) as z:
        names = z.namelist()
        assert len(names) == len(set(names)) == 12
        pins = {k: v for v, k in (line.split('  ') for line in z.read('SHA256SUMS').decode().splitlines())}
        assert set(pins) == set(names) - {'SHA256SUMS'}
        for name, pin in pins.items():
            assert all(part not in ('', '.', '..') for part in name.split('/')) and '\\' not in name
            raw = z.read(name)
            assert sha256(raw).hexdigest() == pin
            output = directory / name
            output.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            output.write_bytes(raw)
        (directory / 'SHA256SUMS').write_bytes(z.read('SHA256SUMS'))


def move_forward(stage, media, env, old, pin, release=current):
    root, kit = stage / 's', stage / 'update'
    update_files(media, kit, release)
    # Use the same dependency collection the previous institution received.
    # Never reuse the developer's global npm or Python environment.
    cache = stage / 'deps'
    cache.mkdir(mode=0o700)
    compact = old.kits / f'Autograde-Compact-{old.edition}-macos-arm64.zip'
    driver.unpack(compact, pin, cache / 'issued')
    offline = driver.environment(cache)
    offline.update(env)
    driver._prepare(cache / 'issued', offline)

    def guided(action, vault, *options):
        argv = [sys.executable, '-ISB', kit / 'classroom.py', action, '--root', root, '--vault', vault, *options]
        return command(argv, kit, offline)['result']

    def backup(action, directory, version):
        assert not directory.exists()
        item = guided(action, directory)
        assert item['version'] == version and not item['started'] and not item['switched']
        record = (directory / 'plan.json').read_bytes()
        assert sha256(record).hexdigest() == item['plan_sha256']
        assert sha256((directory / 'closure-history.json').read_bytes()).hexdigest() == item['closure_sha256']
        info = json.loads(record)
        archive, = directory.glob('*.tar.gz')
        assert sha256(archive.read_bytes()).hexdigest() == info['sha256'] == item['backup_sha256']
        assert info['snapshot_id'] == item['snapshot_id']
        return item['plan_sha256'], (archive, info['sha256'], info['snapshot_id'])

    vault = stage / 'prepare'
    plan, before = backup('prepare', vault, release.previous.VERSION)
    result = guided('apply', vault, '--plan-sha256', plan)
    assert result['status'] == 'upgraded' and result['installed_version'] == release.VERSION
    assert not result['started'] and result['backup_checks'] == 2
    assert (vault / 'handoff.html').is_file()
    _, after = backup('backup', stage / 'after', release.VERSION)
    assert before[1] != after[1] and before[2] != after[2]
    return before, after


def run(media, stage, old, new, payloads, *, release=current, detached=None):
    started = time.monotonic()
    target = first.host()
    assert target == 'macos-arm64' and old.edition == new.edition
    if (old.release, new.release) == (62, 63):
        from check_mac_ide_recovery import require_lookup_tools
        from scripts.portal_update import lookup_install
        assert release is lookup_install
        require_lookup_tools(detached)
    else:
        assert (old.release, new.release) in ((60, 61), (61, 62))
    assert first.release_for(old) is release.previous and first.release_for(new) is release
    google = old.edition == 'google'
    root = stage / 's'
    image = first.grader_for(target)
    tls, ports = first._certificate(stage), first._ports(2)
    web, api = (SimpleNamespace(public_base_url=f'https://127.0.0.1:{port}', demo_tls_context=tls) for port in ports)
    env = dict(PATH=os.environ['PATH'], HOME=str(stage), TMPDIR=str(stage), SSL_CERT_FILE=str(stage / 'ca.pem'),
               LANG='en_US.UTF-8', DOCKER_HOST=first.local_docker(), PYTHONDONTWRITEBYTECODE='1',
               NEXT_TELEMETRY_DISABLED='1')
    first.verify_grader(target, env, stage)
    inputs = {}
    for args in (old, new):
        source = stage / str(args.release)
        source.mkdir(mode=0o700)
        inputs[args.release] = first.source_fixture(source, args, target)
    origin, _, pin = inputs[old.release]
    profile = json.loads((origin / 'config/deployment/institution-macos.example.json').read_bytes())
    profile.update(install_dir=str(root), tls_certificate=str(stage / 'leaf.pem'), tls_key=str(stage / 'leaf.key'),
                   runner_image=image, web_url=web.public_base_url, api_url=api.public_base_url,
                   allowed_cidrs=['127.0.0.1/32'], google_client_enabled=google)
    config = stage / 'classroom.json'
    first.browser_profile(old.page, profile, target, old.edition, config, release.previous.VERSION)
    original = config.read_bytes()
    deploy = [sys.executable, '-ESB', root / 'source/scripts/deploy/deploy.py']

    def cli(action, *items):
        return command([*deploy, action, '--profile', root / 'deployment.json', *items], stage, env)['result']

    def same_release(args):
        release = first.release_for(args)
        expected = inputs[args.release][0]
        identity = profile['installation_id'] + '-' + release.MANIFESTS[args.edition][:16]
        first._check_release(root, expected, identity, env)
        assert config.read_bytes() == original and not cli('status')['running']

    def setup(args):
        assert not root.exists()
        first.read(args.tool, 16 << 20, first.release_for(args).SETUP_PIN)
        for action in ('check', 'install', 'inspect'):
            reply = command([sys.executable, '-ISB', args.tool, action, '--kits', args.kits, '--json'], stage, env)
            assert reply['release'] == first.release_for(args).VERSION and reply['action'] == action
            if action == 'check':
                assert not root.exists()
            else:
                assert reply['inspected'] and reply['web_build_verified']
        same_release(args)
        if google:
            callback = web.public_base_url + '/auth/google/callback'
            with (root / 'google-oauth.local.json').open('x') as f:
                json.dump({'web': {'client_id': 'offline', 'client_secret': secrets.token_urlsafe(32),
                                   'redirect_uris': [callback]}}, f)
            check = cli('check-google')
            assert check['google_client_ready'] and check['redirect_uri'] == callback and not check['network_checked']

    routes = []

    @contextmanager
    def running(operator):
        first.check_ports()
        operator.status('stopped')
        try:
            assert all(cli('start')['checks'].values())
            operator.status('https')
            with first._proxy(root, first._loopback(root, ports), env, web):
                operator.status('ready')
                response = cli('check')
                for key in ('internal', 'https'):
                    assert response[key].keys() == first.ENDPOINTS and all(v is True for v in response[key].values())
                routes.append({key: response[key] for key in ('internal', 'https')})
                yield
        finally:
            assert cli('stop')['portal_shutdown'] == 'clean'
            assert not cli('status')['running']

    setup(old)
    owner, faculty = secrets.token_urlsafe(28), secrets.token_urlsafe(28)
    first._init_account([*deploy, 'init-admin', '--profile', root / 'deployment.json', '--username', 'owner',
                         '--name', '시험 관리자'], env, owner)
    previous = first.OperationsTrial(stage, old, env)
    with running(previous):
        trial = first._course(root / 'source', root, env, web, api, owner, image)
        session = first.prior_ide(trial, web, api)
    identity = [root / '.venv/bin/python', '-IB', '-m', 'autograde.instructor_identity_cli', '--config', root / 'pilot.csv']
    first._init_account([*identity, 'create', '--username', 'faculty', '--name', '담당 교수', '--role', 'instructor'],
                        env, faculty)
    assert command([*identity, 'grant', '--username', 'faculty', '--course', trial.course], stage, env)['result']['action'] == 'grant'
    payloads.append(inspect_files(root, trial.course, trial.assignment, seed=True))
    before, after = move_forward(stage, media, env, old, pin, release)
    same_release(new)
    previous.request('status', ok=False, expected_code='integrity')
    previous.tool.rename(stage / 'previous-operator.pyz')
    operator = first.OperationsTrial(stage, new, env)
    operator.request('rehearse', '--archive', before[0], '--sha256', before[1], '--compare-data-root', root / 'data',
                     ok=False, expected_code='version')
    archive, digest, sid = after
    rehearsal = operator.request('rehearse', '--archive', archive, '--sha256', digest, '--compare-data-root', root / 'data')
    first.history_verified(rehearsal, sid)
    assert not rehearsal['restored']
    assert inspect_files(root, trial.course, trial.assignment) == payloads[0]
    if detached is not None:
        detached.seal(operator, root / 'data', after, rehearsal)
    saved = root.rename(stage / 'offline')
    setup(new)
    operator.restore(root, saved / 'data', after)
    replacement = stage / 'replacement'
    replacement.mkdir(mode=0o700)
    next_backup = operator.snapshot(replacement, root / 'data')
    assert next_backup[1] != digest and next_backup[2] != sid
    with running(operator):
        session.request('/v1/accepted-assignments', expected=(401,))
        latest = first.verify_recovered(trial, web, api, inspect_admin=first.inspect_admin)
        demo = runpy.run_path(str(first.ROOT / 'scripts/demo_python_class.py'))
        teacher, _ = first._instructor(demo, web, trial, faculty, resubmission=latest)
        student, csrf = first._login(demo, web, '990001', trial.pin)
        navigation = first._portal_navigation(root, teacher, student, trial.course, portal48=True)
        path = f'/instructor/api/v1/courses/{trial.course}/results?assignment_id={trial.assignment}'
        row, = teacher.request(path)['rows']
        assert row['submission_id'] == latest[0]
        navigation.update(first._task_return(root, teacher, student, trial.course, trial.assignment, row))
        student.request('/student/api/logout', form={'csrf': csrf})
        teacher.request('/instructor/logout', expected=(303,),
                        form={'csrf': teacher.request('/instructor/api/v1/bootstrap')['csrf']})

    assert previous.status_sequence == operator.status_sequence == ['stopped', 'https', 'ready']
    return dict(ok=True, release=release.VERSION, edition=new.edition, target=target, routes=routes,
                navigation=navigation, clean_stops=len(routes), restored=True, inspected=True,
                upgraded_from=release.previous.VERSION, upgrade_sha256=release.DELIVERIES[release.UPDATE],
                previous_kit_sha256=pin, kit_sha256=inputs[new.release][2], tool_sha256=new.sha256,
                server_sha256=release.ARCHIVES[new.edition], wheel_sha256=inputs[new.release][1]['wheel_sha256'],
                original_profile_preserved=True, previous_tool_rejected=True, previous_backup_rejected=True,
                guided_backup_restored=True, mfa_login=True, google_local_check=google,
                portal_and_api_history=[60, 100, 60], synthetic=True, loopback=True, docker=True,
                external_google_account_tested=False, production_approved=False,
                elapsed_seconds=round(time.monotonic() - started, 1), operations_sha256=operator.pin,
                status_before_update=previous.status_sequence, status_after_restore=operator.status_sequence,
                previous_ide_session_revoked=True, bad_digest_rejected=True, wrong_confirmation_rejected=True,
                second_restore_rejected=True, replacement_backup_verified=True)
