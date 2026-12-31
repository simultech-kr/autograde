"""Build and inspect both local compact kits, with a fresh offline Ubuntu guest per edition.

Use python3.12 -ISB. Only the empty, pinned Ubuntu fixture uses APT networking.
Node and the kits come from trusted local builds. SHA256SUMS detects corruption,
not publisher identity. No bind mounts, volumes, server startup or grading jobs.
"""
from argparse import ArgumentParser
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import re
import secrets
import signal
import subprocess
import sys
import tarfile
from tempfile import TemporaryFile
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parent))
from prepare_installed_ubuntu50 import APT, BASE, NODE, Engine, read, require, save
from check_menu_fit_assets import require_fit_assets

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts.portal_update import (account_release, board_release, field_release, fit_release,
                                       refresh_release, session_release, start_release)
finally:
    sys.path.pop(0)


EDITIONS = ("standard", "google")
MACHINE = {"arm64": "aarch64", "amd64": "x86_64"}
DELIVERIES = (refresh_release, field_release)
VERSIONS = (fit_release, account_release, start_release, session_release, board_release, *DELIVERIES)
RELEASES = {
    "24ae6ac9a880dfd654c075d8d49da0d75d95f6a3e6fd3f5fd2eb7e9c66fe400e": "R10.49.51",
    "b003104b471fef41c6074349523a494c598c9917babb4c8ecd428ab709f79480": "R10.49.52",
    "dd89e61879cc1c468b903261f41bc4f1f550cc67bae68164d24b9ed5b1562a44": "R10.49.53",
    **{s.SUMS_PIN: s.VERSION for s in VERSIONS},
    **{s.DELIVERY_PIN: s.VERSION for s in DELIVERIES},
}
SETUP = r"""
umask 077
test "$(id -u)" = 1000
test "$(wc -l </proc/net/route)" = 1
tar --no-same-owner --no-same-permissions -xf -
sha256sum --quiet -c INPUTS
mkdir tools
tar -xzf node.tgz --no-same-owner -C tools --strip-components=1
export PATH="$PWD/tools/bin:$PATH"
test "$(node -v)" = v26.15.1
python3.12 -ISB -m zipfile -e kit.zip kit
cd kit
python3.12 -ISB prepare.py --output ../class-kit >&2
source ../class-kit/offline.sh >&2
python3.12 -ISB ../install.py "$1" "$2" "$3" >&2
cat ../result.json
"""

# Run this file with the installed interpreter. No checkout modules or existing
# classroom data are available in the guest.
FIELD_PROBE = r"""
import json, sys
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

from autograde import backup_reports, deployment_backup, operations_web, recovery_report, restore_counts
from autograde.backup_integrity import SnapshotCheckError
from autograde.course_admin import CourseAdminService
from autograde.operations import OperationsService
from autograde.platform_auth import create_or_load_auth_secret
from autograde.platform_state import PlatformStateStore
from autograde.settings import AppPaths

base = Path(sys.prefix).resolve()
modules = (backup_reports, deployment_backup, operations_web, recovery_report, restore_counts)
for module in modules:
    installed = Path(module.__file__).resolve()
    assert installed.is_relative_to(base)
    assert installed.read_bytes() == (base.parent / 'source/src/autograde' / installed.name).read_bytes()

with TemporaryDirectory() as scratch:
    root = Path(scratch).resolve(strict=True)
    paths = AppPaths(root / 'data').ensure()
    (paths.root / '.operations').mkdir(mode=0o700)
    create_or_load_auth_secret(paths.platform_auth_secret)
    courses = CourseAdminService(PlatformStateStore(paths.database))
    backups = root / 'backups'
    backups.mkdir(mode=0o700)
    web = SimpleNamespace(principal=SimpleNamespace(role='admin'),
                          operations=OperationsService(paths, workers=[], cache_seconds=0))
    path = '/instructor/operations'
    def status():
        reply = operations_web.request(web, 'GET', path + '/status', {}, {'scope': 'probe'})
        assert reply.status == 200
        assert 'snapshot_id' not in reply.body and str(paths.root) not in reply.body
        return dict(json.loads(reply.body)['overview']['health'])

    label = '백업 이후 정식 제출 기록'
    assert status()[label] == '비교할 수 없음'
    copy = deployment_backup.create_snapshot(paths, backups)
    record = status()
    assert record[label] == '접수 0건 · 채점 0건 · 공개 0건'
    assert record['백업 안내'] == '정식 제출 기록에 변화가 없습니다.'
    _, page = operations_web.request(web, 'GET', path, {}, {'csrf': 'fixture'})
    assert 'id="operations-rehearsal"' in page and record[label] in page
    def compare():
        return deployment_backup.rehearse_restore(copy['archive'], sha256=copy['sha256'],
                                                   compare_data_root=paths.root)
    result = compare()
    assert result['offline_checks_passed'] and not result['services_started'] and not result['restored']
    assert result['checks']['submission_history_compared']
    report = recovery_report.render({'ok': True, 'result': result}, copy['sha256'], 0.0)
    assert '<h1 class="matched">' in report
    courses.set_status('come2201', 'archived')
    assert status()[label] == '비교할 수 없음'
    try:
        compare()
    except SnapshotCheckError as error:
        assert error.code == 'restore_would_revive_data'
        rejected = error.code
    else:
        raise AssertionError('An archived course would have been restored')
    print(json.dumps(dict(installed_modules=len(modules), status_transitions=3,
                          rehearsal_page=True, matched_report=True, rejected=rejected)))
"""

# Use the shipped installer, its Python import tests and the real Next.js build.
# Do not simulate a Docker prerequisite check or claim an installation receipt.
INSTALL = r"""
from hashlib import sha256
import json, os, platform, shutil, subprocess, sys
from pathlib import Path

edition, arch, release = sys.argv[1:]
assert os.getuid() == 1000 and sys.version_info[:2] == (3, 12)
assert len(Path('/proc/net/route').read_text().splitlines()) == 1
assert os.environ['PIP_NO_INDEX'] == '1' and os.environ['npm_config_offline'] == 'true'
base = Path.cwd().parent
src = base / 'class-kit/Autograde-Institution-Python/source'
target = base / 'installed'
sys.path.insert(0, str(src / 'scripts/deploy'))
import deploy, deployment_config

template = json.loads((src/'config/deployment/institution-ubuntu.example.json').read_bytes())
template.update(install_dir=str(target), google_client_enabled=edition == 'google',
    web_url='https://web.example.invalid', api_url='https://api.example.invalid',
    runner_image='docker.io/library/autograde-kit-python-312-457e0286fc132c45@sha256:457e0286fc132c4531ea071629ae6959095aa4074f172cd271aedb6950714ae6')
profile = deployment_config.validate_profile(template)
target.mkdir()
manifest = deploy.copy_source(src, target / 'source')
deploy.require_google_runtime(profile, target / 'source', manifest)
for directory in (*deploy.RUNTIME_DIRECTORIES, 'data'):
    (target / directory).mkdir(parents=True, exist_ok=True)
for name, content in deploy.render_installation(profile, target / 'source', target).items():
    deploy.write_private(target / name, content)
wheel = deploy._server_wheel(manifest)
assert wheel
deploy.build_runtime(target, profile, wheel, {k: shutil.which(k) for k in ('node', 'npm')})
runtime = deploy.web_runtime_digest(target)
py = target / '.venv/bin/python'
packages = json.loads(subprocess.check_output([py, '-IB', '-c',
    "from importlib.metadata import distributions; import json; "
    "print(json.dumps(sorted(d.name.lower() for d in distributions())))"]))
assert not {'iniconfig','packaging','pluggy','pygments','pytest'}.intersection(packages)
assert ('google-auth' in packages) == (edition == 'google')
web = target / 'source/web'
locked = json.loads((web / 'package-lock.json').read_bytes())['packages']
installed = {p for p in locked if p and (web / p / 'package.json').is_file()}
assert len(installed) == 66
assert not {'node_modules/@emnapi/runtime','node_modules/@img/sharp-wasm32'}.intersection(installed)
cpu = {'arm64': 'arm64', 'amd64': 'x64'}[arch]
subprocess.run(['node', '-e', f"require('@next/swc-linux-{cpu}-gnu');"
    f"require('@img/sharp-linux-{cpu}/sharp.node');require('sharp');require('next')"], cwd=web, check=True)
raw = subprocess.check_output([sys.executable, '-ISB', 'prepare.py', '--inspect', target], timeout=240)
inspection = json.loads(raw)
assert inspection['ok'] is True and inspection['release'] == release
assert inspection['edition'] == edition and inspection['target'] == 'ubuntu-' + arch
number = int(release.rsplit('.', 1)[1])
new_menu = number >= 52
permission_slots = number >= 53
tokens = (target / 'source/src/autograde/web_tokens.css').read_bytes()
installed_tokens = target / '.venv/lib/python3.12/site-packages/autograde/web_tokens.css'
assert tokens == installed_tokens.read_bytes()
assert (b'grid-template-columns:18px minmax(0,1fr) 28px' in tokens) == new_menu
css = [p.read_bytes() for p in sorted((web/'.next/static').rglob('*.css'))]
menus = [body for body in css if b'.ag-task-menu' in body]
assert menus
assert any(b'grid-template-columns:18px minmax(0,1fr) 28px' in body for body in menus) == new_menu
if permission_slots:
    components = web / 'src/components'
    shell = (components/'InstructorUI.tsx').read_text()
    styles = (components/'instructor-ui.module.css').read_text()
    for slot in ('switchSlot', 'menuSlot'):
        assert any('styles.' + slot in line and 'aria-hidden="true"' in line for line in shell.splitlines())
        assert '.' + slot in styles
    assert '[data-portal="instructor"] .breadcrumb { flex-wrap:nowrap;' in (
        components/'portal-location.module.css').read_text()
    # Next emits the instructor CSS module separately from the shared .ag-task-menu stylesheet.
    assert any(b'_switchSlot_' in body and b'_menuSlot_' in body and b'padding:16px 26px' in body
               for body in css)
result = dict(ok=True, edition=edition, release=release, ubuntu=platform.freedesktop_os_release()['VERSION_ID'],
    checked_files=inspection['checked_files'], server_sha256=inspection['server_sha256'],
    menu_css_checked=True, menu_grid=new_menu, token_sha256=sha256(tokens).hexdigest(),
    machine=platform.machine(), python=sys.version.split()[0],
    node=subprocess.check_output(['node','-v'], text=True).strip(),
    source_files=len(manifest), wheel_sha256=manifest[wheel], web_runtime_sha256=runtime,
    npm_packages=len(installed), qa_packages=0, wasm_fallbacks=0,
    pip_check=True, native_imports=True, inspect_sha256=sha256(raw).hexdigest())
if permission_slots:
    result['permission_slots_checked'] = True
if number >= 54:
    sys.path.insert(0, str(base))
    import check_menu_fit_assets as check
    if number >= 57:
        # The .57 dashboards share a session hook at the route boundary. Follow
        # that actual manifest entry, not a same-named chunk from another page.
        inspect_route = check._route
        def route(build, key, component):
            if key == 'student/page':
                js, css = inspect_route(build, key, component)
                assert b'/instructor/session/status' not in js and b'data-faculty-logout' not in js
                return js, css
            assert key in ('page', 'classroom/page')
            js, css = inspect_route(build, key, 'src/app/' + key)
            check._contains(js, b'/instructor/session/status', b'session_remaining_seconds', b'data-faculty-logout')
            return js, css
        check._route = route
    result['fit_assets'] = check.check_fit_assets(target)
if number >= 55:
    # Run against site-packages, without the checkout, server sockets or a customer database.
    from email.message import Message
    output = subprocess.check_output([py, '-IB', '-c', '''
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from autograde import instructor_account_history as history, instructor_account_web as web
from autograde.instructor_identity import InstructorIdentityStore
import secrets, sys
root = Path(sys.prefix).parent
for module in (history, web):
    path = Path(module.__file__).resolve(strict=True)
    assert path.is_relative_to(Path(sys.prefix))
    assert path.read_bytes() == (root / 'source/src/autograde' / path.name).read_bytes()
tabs = history.navigation(history=True)
assert tabs.count('<a ') == 5 and tabs.count('aria-current="page"') == 1
assert 'href="/instructor/accounts?view=history" aria-current="page"' in tabs
with TemporaryDirectory() as scratch:
    store = InstructorIdentityStore(Path(scratch) / 'audit.sqlite3', browser_auth=True)
    store.initialize()
    store.create('teacher', 'QA teacher', 'instructor', secrets.token_urlsafe(24))
    for enabled in (True, False):
        store.set_grant('teacher', 'lab55', allowed=enabled)
    events = store.prepare_browser_auth().audit_page(account='teacher', group='grants')['events']
    assert [r['action'] for r in events] == ['course_revoked', 'course_granted']
    assert all(r['course_key'] == 'lab55' for r in events)
# Use a synthetic value, never print a live session or entry token.
print(web.cookie(SimpleNamespace(web_url='https://web.example.invalid'), 'fixture', login=True))
'''], text=True)
    headers = Message()
    headers['Cache-Control'] = 'no-store'
    headers['Set-Cookie'] = output.strip()
    assert deploy._login_cookie(headers, 'autograde_instructor_entry', '/instructor/login', 'strict')
    result.update(account_history=True, account_tabs=5, login_cookie_checked=True)
if number >= 56:
    # A stale page or a partial API refresh must not satisfy the installation check.
    js, _ = check._route(web / '.next', 'student/page', 'StudentPortal')
    assert b'activation_status_changed' in js and b'linked-enrollment' in js
    subprocess.run([py, '-IB', '-c', '''
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
import secrets, sys
from autograde import instructor_assignment_catalog as catalog, instructor_course_start as start
from autograde import student_membership_api as api
from autograde.platform_state import PlatformStateStore

for module in (catalog, start, api):
    path = Path(module.__file__).resolve(strict=True)
    assert path.is_relative_to(Path(sys.prefix))
    assert path.read_bytes() == (Path(sys.prefix).parent / 'source/src/autograde' / path.name).read_bytes()
assert 'activation_status_changed' in Path(api.__file__).read_text()
with TemporaryDirectory() as scratch:
    db = PlatformStateStore(Path(scratch) / 'lab.sqlite3')
    progress = catalog.InstructorAssignmentCatalog(db)
    course, exercise = 'lab56', 'lab_add'
    def check(count, primary):
        visible = progress.list(course, visibility='open', include_progress=True)
        assert visible['count'] == 1 and visible['progress']['received'] == count
        assert visible['items'][0]['submission_count'] == count * 2
        _, actions = start._submission_action('/instructor', visible['progress'])
        assert actions[0][0] == '/instructor/' + primary
    db.register_bundle_assignment_release(assignment_id=exercise, course_key=course,
        assignment_key=exercise, release_id='v1', title='Add',
        starter_path='/synthetic/starter.tar.gz', starter_digest='a'*64, starter_size_bytes=10,
        assessment_path='/synthetic/private', assessment_digest='b'*64, runner_image='pilot-local:v1',
        rubric_version='v1', max_score=100, result_policy='immediate', ready=True)
    check(0, 'assignments/lab_add#student-handoff')
    now = datetime.now(timezone.utc)
    student = db.upsert_local_student(student_key='001', auth_subject='local:001', at=now)
    db.upsert_enrollment(student_id=student.id, course_key=course, at=now)
    device, code, token = (secrets.token_hex(32) for _ in range(3))
    db.create_device_authorization(authorization_id='local-device', device_code_hash=device, user_code_hmac=code,
        course_key=course, device_label='Fixture', expires_at=now+timedelta(minutes=5), at=now)
    db.approve_device_authorization(user_code_hmac=code, auth_subject=student.auth_subject,
        course_key=course, at=now+timedelta(seconds=1))
    db.consume_device_authorization(device_code_hash=device, course_key=course, session_id='lab-session',
        token_family_id='lab-family', access_token_hash=token, access_token_expires_at=now+timedelta(hours=1),
        refresh_token_hash=secrets.token_hex(32), refresh_token_expires_at=now+timedelta(days=1),
        at=now+timedelta(seconds=2))
    for i, name in enumerate(('attempt_a', 'attempt_b')):
        db.create_accepted_bundle_submission(submission_id='bsub_'+name, receipt_id='receipt-'+name,
            access_token_hash=token, course_key=course, assignment_id=exercise,
            idempotency_key=name, request_hash=secrets.token_hex(32),
            source_path='/synthetic/'+name+'.tar.gz', source_digest=secrets.token_hex(32),
            source_size_bytes=30, at=now+timedelta(minutes=1, seconds=i))
    check(1, 'submissions?assignment_id=lab_add')
'''], check=True)
    result.update(enrollment_bundle_checked=True, first_submission_actions=True,
                  synthetic_attempts=2, synthetic_latest_count=1)
if number >= 57:
    subprocess.run([py, '-IB', base / 'check_compact_seat.py'], check=True)
    result.update(faculty_seat=dict(faculty_routes=2, student_separate=True, synthetic_clock=True,
                                    idle_seconds=1800, wrong_csrf=403, expired=401, revoked=401))
if number >= 58:
    result['operations_board'] = json.loads(subprocess.check_output([py, '-IB', base / 'board_runtime.py']))
if number >= 59:
    # Verify a route actually ships the refresh logic as well as exercising
    # the source module from this archived installer with its offline Node.
    check._contains(js, b'publication_wait', b'linked-enrollment')
    for name in ('student_portal_data.py', 'student_portal_view.py', 'student_registration_web.py', 'student_browser.py'):
        assert (installed_tokens.parent / name).read_bytes() == (target / 'source/src/autograde' / name).read_bytes()
    assert b'publication_wait' in (installed_tokens.parent / 'student_portal_data.py').read_bytes()
    script = '''
        import {scoreRefreshSeconds} from './src/features/student/scoreboard.ts';
        const at = new Date(0).toISOString();
        const ages = [-1, 0, 59999, 60000, 60001, 119999, 120000, 120001];
        const cases = [[null], ['received'], ['accepted'], ['queued'], ['running'],
                       ['graded'], ['published'], ['graded','manual'], ['graded','after_deadline']];
        console.log(JSON.stringify(cases.map(([state, publication_wait]) =>
            ages.map(ms => scoreRefreshSeconds(ms, state ? {state, publication_wait,
                score:null, published_at:null} : undefined, at)))));
    '''
    waits = json.loads(subprocess.check_output(['node','--input-type=module','-e',script], cwd=web, timeout=30))
    pending = [15, 3, 3, 3, 3, 3, 15, 15]
    assert waits == [[15, 3, 3, 15, 15, 15, 15, 15], pending, pending, pending,
                     [15, 1, 1, 1, 1, 1, 15, 15], pending, pending, [15]*8, [15]*8]
    result['score_refresh'] = dict(timer_cases=sum(map(len, waits)), student_route=True, installed_modules=4)
if number == 60:
    check._contains(js, b'student-shared-seat', b'logout-other-tab', b'confirm-logout')
    result['shared_seat_route'] = True
    result['recovery'] = json.loads(subprocess.check_output([py, '-IB', base / 'field_probe.py'], timeout=120))
(base/'result.json').write_text(json.dumps(result))
"""


def inputs(options):
    pins = {}
    index = read(options.kits / "SHA256SUMS", 1 << 20)
    digest = sha256(index).hexdigest()
    release = RELEASES.get(digest)
    require(release is not None, "Expected original .51 through .60 compact kits or .59–.60 server kits.")
    packaged = next((spec for spec in DELIVERIES if digest == spec.DELIVERY_PIN), None)
    if packaged:
        # Select only the two CPU-specific payloads, verifying both layers
        # against the reviewed catalogs before any installer code runs.
        number = packaged.VERSION.rsplit(".", 1)[1]
        index = read(Path(__file__).resolve().parents[2] / f"docs/testing/assets/compact{number}/SHA256SUMS", 1 << 20)
        require(sha256(index).hexdigest() == packaged.SUMS_PIN, f"Unexpected .{number} compact index.")
    for line in index.decode().splitlines():
        pin, _, name = line.partition("  ")
        require(name and name not in pins and re.fullmatch("[a-f0-9]{64}", pin), "Invalid SHA256SUMS.")
        pins[name] = pin
    node = read(options.node, 80 << 20)
    require(sha256(node).hexdigest() == NODE[options.architecture], "Expected Node v26.15.1 for this CPU.")
    kits = {}
    for edition in EDITIONS:
        name = f"Autograde-Compact-{edition}-ubuntu-{options.architecture}.zip"
        if packaged:
            wrapper = f"Autograde-Server-{release}-{edition}-ubuntu-{options.architecture}.zip"
            container = read(options.kits / wrapper, 160 << 20)
            require(sha256(container).hexdigest() == packaged.DELIVERIES[wrapper],
                    "Missing or invalid checksum for " + wrapper)
            with ZipFile(BytesIO(container)) as archive:
                data = archive.read(name)
        else:
            data = read(options.kits / name, 160 << 20)
        require(sha256(data).hexdigest() == pins.get(name), "Missing or invalid checksum for " + name)
        kits[edition] = data
    return kits, node, release


def payload(stream, kit, node):
    files = {"node.tgz": node, "kit.zip": kit, "install.py": INSTALL.encode(), "field_probe.py": FIELD_PROBE.encode()}
    for name in ("check_menu_fit_assets.py", "check_compact_seat.py"):
        files[name] = read(Path(__file__).resolve().with_name(name), 64 << 10)
    files["board_runtime.py"] = read(Path(__file__).resolve().parent / "classroom_vm/board_runtime.py", 64 << 10)
    files["INPUTS"] = "".join(f"{sha256(data).hexdigest()}  {name}\n" for name, data in files.items()).encode()
    with tarfile.open(mode="w", fileobj=stream) as archive:
        for name, data in files.items():
            member = tarfile.TarInfo(name)
            member.size, member.mode = len(data), 0o600
            archive.addfile(member, BytesIO(data))
    stream.seek(0)


def verify_field(result):
    expected = dict(installed_modules=5, status_transitions=3, rehearsal_page=True, matched_report=True,
                    rejected="restore_would_revive_data")
    recovery = result.get("recovery")
    require(result.get("shared_seat_route") is True and recovery == expected and
            all(type(recovery[key]) is type(value) for key, value in expected.items()),
            "Missing seat handoff, backup status, recovery report or stale snapshot rejection.")


def rehearse(options):
    arch = options.architecture
    kits, node, release = inputs(options)
    engine = Engine(secrets.token_hex(16), arch)
    require(engine.docker("image", "inspect", "--platform", engine.platform, "--format",
                          "{{.Os}}/{{.Architecture}}", BASE) == engine.platform, "Missing pinned Ubuntu base.")
    images, results = [], {}
    try:
        packages = APT if arch == "arm64" else APT.replace(
            "ports.ubuntu.com/ubuntu-ports/", "archive.ubuntu.com/ubuntu/")
        with engine.container(BASE, "bash", "-ec", packages, online=True) as apt:
            engine.docker("start", "-a", apt)
            images.append(engine.commit(apt))
        for edition, kit in kits.items():
            with TemporaryFile(dir=options.output.parent) as stream:
                payload(stream, kit, node)
                with engine.container(images[0], "bash", "-ec", SETUP, "compact", edition, arch, release) as job:
                    result = json.loads(engine.docker("start", "-ai", job, stdin=stream))
            require(result["edition"] == edition and result["release"] == release
                    and result["ok"] is True and result["ubuntu"] == "24.04"
                    and result["machine"] == MACHINE[arch], "Unexpected guest or inspection result.")
            spec = next((s for s in VERSIONS if release == s.VERSION), None)
            if spec:
                require(result["server_sha256"] == spec.ARCHIVES[edition]
                        and result["wheel_sha256"] == spec.WHEEL
                        and result.get("permission_slots_checked") is True, f"Wrong {release} installation.")
                require_fit_assets(result.get("fit_assets"))
            number = int(release.rsplit(".", 1)[1])
            if number >= 55:
                require(result.get("account_history") is True and result.get("account_tabs") == 5
                        and result.get("login_cookie_checked") is True, "Incomplete account checks.")
            if number >= 56:
                require(result.get("enrollment_bundle_checked") is True
                        and result.get("first_submission_actions") is True
                        and result.get("synthetic_attempts") == 2 and result.get("synthetic_latest_count") == 1,
                        "Missing enrollment or first-submission checks.")
            if number >= 57:
                require(result.get("faculty_seat") == dict(faculty_routes=2, student_separate=True,
                        synthetic_clock=True, idle_seconds=1800, wrong_csrf=403, expired=401, revoked=401),
                        "Missing installed session, logout or staff revocation checks.")
            if number >= 58:
                require(result.get("operations_board") == dict(teacher=403, administrator=200, aggregate_metrics=6,
                        subscriber_scope=True, student_tabs=3, anonymous_links=False),
                        "Missing board authorization or student navigation evidence.")
            if number >= 59:
                require(result.get("score_refresh") == dict(timer_cases=72, student_route=True, installed_modules=4),
                        "Missing refresh timer, student route or installed portal module checks.")
            if release == field_release.VERSION:
                verify_field(result)
            results[edition] = dict(result, kit_sha256=sha256(kit).hexdigest())
    finally:
        engine.clean(images)
    return dict(ok=True, architecture=arch, release=release, ubuntu_image=BASE, node_sha256=NODE[arch],
                apt_network=True, install_network=False, started=False, production_approved=False, editions=results)


def main():
    parser = ArgumentParser(allow_abbrev=False, description=__doc__)
    parser.add_argument("--kits", required=True, type=Path, help="Compact kit directory or .59–.60 Server directory")
    parser.add_argument("--architecture", required=True, choices=tuple(NODE))
    parser.add_argument("--node", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    options = parser.parse_args()
    require(sys.version_info[:2] == (3, 12) and sys.flags.isolated and sys.flags.no_site
            and sys.dont_write_bytecode and __debug__ and os.getuid() == os.geteuid() != 0,
            "Use python3.12 -ISB without sudo.")
    os.umask(0o077)
    options.output = options.output.absolute()
    require(not os.path.lexists(options.output) and options.output.parent.resolve(strict=True) == options.output.parent,
            "Specify a new report, without links.")
    for sig in (signal.SIGTERM, signal.SIGHUP):
        signal.signal(sig, signal.default_int_handler)
    report = rehearse(options)
    save(options.output, report)
    print(json.dumps({"ok": True, "architecture": options.architecture, "editions": EDITIONS}))


if __name__ == "__main__":
    try:
        main()
    except (KeyboardInterrupt, OSError, ValueError, subprocess.SubprocessError) as error:
        print(str(error) if isinstance(error, ValueError) else "Compact kit rehearsal stopped.", file=sys.stderr)
        sys.exit(2)
