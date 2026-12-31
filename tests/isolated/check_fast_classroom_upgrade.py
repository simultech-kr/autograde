"""Exercise reviewed one-step updates on disposable HTTPS.

Run once per edition as an ordinary user on a dedicated Mac or Ubuntu host.
The arguments identify reviewed software and offline dependencies only.
No existing server directory, user records or Google credentials are accepted.
"""
import argparse
from contextlib import contextmanager, redirect_stdout
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from html import unescape
import http.client
import json
import os
from pathlib import Path
import platform
import re
import runpy
import secrets
import shutil
import stat
import subprocess
import sys
from tempfile import TemporaryDirectory
import time
from types import SimpleNamespace
from urllib.parse import urlencode, urlsplit

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE), str(ROOT), str(ROOT / "src")]

from autograde.instructor_sessions import totp
from scripts import build_fast_classroom as fast
from scripts import build_quiz_recovery_institution as quiz
from scripts.faculty_live import IMAGE
from classroom_https import _certificate, _ports
from institution_capacity import _login
from institution_guard import check_ports, exclusive_rehearsal
from recovered_python_class import verify_recovered
from test_institution_outage import _loopback
from test_python_dashboard_upgrade import _grant_browser, _interrupt_practice_upgrade, _private_draft
from test_python_institution_install import _check_release, _course, _extract_release, _init_account, _proxy
from test_python_https_classroom import _export

TRANSITION = "fast-classroom-r10.49.45-r10.49.46"
AMD64_GRADER = "4427763a1ba36f5aa8f656a03e5d00f3b8d61f5dd950c73df6c14f8c7640f8ab"


def host():
    """Resolve the server/runner pair in the guest, never on the packaging host."""
    if sys.platform == "darwin" and platform.machine() == "arm64":
        return "macos-arm64"
    if sys.platform == "linux":
        system = platform.freedesktop_os_release()
        cpu = {"aarch64": "arm64", "x86_64": "amd64"}.get(platform.machine())
        if cpu and system.get("ID") == "ubuntu" and system.get("VERSION_ID") == "24.04":
            return "ubuntu-" + cpu
    raise ValueError("Use Apple Silicon macOS or Ubuntu 24.04 ARM64/x86-64.")


def grader_for(target):
    if target == "ubuntu-amd64":
        return f"docker.io/library/autograde-kit-python-312-{AMD64_GRADER[:16]}@sha256:{AMD64_GRADER}"
    if target in ("macos-arm64", "ubuntu-arm64"):
        return IMAGE
    raise ValueError("Unsupported classroom runner target")


def tcg_guest():
    """Opt into longer outer QA waits only for a software-emulated Linux x86 guest."""
    mode = os.environ.get("AG_QA_X86_TCG")
    if mode is None:
        return False
    if mode != "1" or host() != "ubuntu-amd64":
        raise ValueError("AG_QA_X86_TCG=1 is only supported on an emulated Ubuntu 24.04 x86-64 guest.")
    return True


def qa_timeout(seconds):
    # Do not override any timeout, resource limit or SLA inside the shipped server.
    return seconds * 5 if tcg_guest() else seconds


def local_docker():
    endpoint = os.environ.get("DOCKER_HOST")
    if not endpoint or os.environ.get("DOCKER_CONTEXT"):
        endpoint = subprocess.check_output(
            ["docker", "context", "inspect", "--format", "{{.Endpoints.docker.Host}}"],
            text=True, timeout=qa_timeout(10)).strip()
    if (not endpoint.startswith("unix:///") or any(c in endpoint for c in "\r\n?#")
            or not stat.S_ISSOCK(Path(endpoint[7:]).stat().st_mode)):
        raise ValueError("A local Unix socket for Docker is required.")
    return endpoint


def verify_grader(target, env, cwd):
    """Reject a remote engine and a wrong-platform local image before running the installer."""
    image = grader_for(target)
    details = subprocess.check_output(
        ["docker", "image", "inspect", "--format", "{{.Os}}/{{.Architecture}}", image],
        cwd=cwd, env=env, stdin=subprocess.DEVNULL, text=True, timeout=qa_timeout(30)).strip()
    if details != "linux/" + target.split("-")[1]:
        raise ValueError("The installed grader does not match the classroom CPU.")


def x86_receipt(target):
    tcg = tcg_guest()
    if target != "ubuntu-amd64":
        return {}
    return dict(target=target, grader=grader_for(target), **({"tcg": True} if tcg else {}))


def _instructor(demo, web, trial, password, previous=None, *, resubmission=None):
    """A granted instructor must retain their own MFA, course and non-admin role."""
    account = "/instructor/account"
    teacher = demo["Browser"](web)
    factor = ""
    if previous:
        delay = (previous.counter + 1) * 30 - time.time()
        assert delay < 31
        if delay > 0:
            time.sleep(delay + .1)
        factor = totp(previous.seed, int(time.time()) // 30)
    login = "/instructor/login"
    target = teacher.request(login, expected=(303,), form=dict(
        csrf=demo["field"](teacher.request(login), "csrf"), username="faculty", password=password, factor=factor))
    assert target == "/instructor"
    if not previous:
        setup = teacher.request(account + "/mfa", form=dict(
            current_password=password, csrf=demo["field"](teacher.request(account), "csrf")))
        seed = re.search(rb"<code>([A-Z2-7]{32})</code>", setup)[1].decode()
        counter = int(time.time()) // 30
        response = teacher.request(account + "/mfa/confirm", form=dict(
            csrf=demo["field"](setup, "csrf"), factor=totp(seed, counter)))
        assert response.count(b"RC-") == 8
    teacher.request("/instructor/accounts", expected=(403,))
    teacher.request("/instructor/admin/plugins", expected=(403,))
    # The /admin URL doubles as a restricted overview of the instructor's courses.
    overview = teacher.request("/instructor/admin").decode()
    assert "담당 수업 · 교과목별 현황" in overview
    assert 'id="course-registration"' not in overview and '/instructor/admin/plugins' not in overview
    data = teacher.request("/instructor/api/v1/bootstrap")
    person = data["principal"]
    assert person["mode"] == "personal" and person["display_name"] == "담당 교수"
    assert [(c["course_key"], c["status"]) for c in data["courses"]] == [(trial.course, "active")]
    url = f"/instructor/api/v1/courses/{trial.course}/results?assignment_id={trial.assignment}"
    row, = teacher.request(url)["rows"]
    scores = (60, 100) if resubmission else (100, 60)
    assert row["student_key"] == "990001" and (row["score"], row["previous_best"]["score"]) == scores
    if resubmission:
        from operations_round_trip import both_grade_policies
        grades = both_grade_policies(teacher, trial, resubmission)
    else:
        grades, _ = _export(teacher, f"/courses/{trial.course}/instructor", submitted=1, missing=0)
    if previous:
        assert previous.principal == person["id"] and previous.grades == grades
        previous.counter = int(time.time()) // 30
        return teacher, previous
    return teacher, SimpleNamespace(principal=person["id"], grades=grades, seed=seed, counter=counter)


PDF = (b"%PDF-1.4\n% synthetic practice notes\n1 0 obj\n<< /Type /Catalog >>\nendobj\n"
       b"trailer\n<< /Root 1 0 R >>\n%%EOF\n")


def _publish_material(field, teacher, web, course):
    base = f"/courses/{course}/instructor/materials"
    now = datetime.now(timezone.utc)
    path = teacher.request(base, expected=(303,), form=dict(
        csrf=field(teacher.request(base), "csrf"), title="실습 노트", instructions="개별 배포",
        opens_at=(now - timedelta(minutes=5)).isoformat(), closes_at=(now + timedelta(hours=2)).isoformat()))
    assert re.fullmatch(base + "/mat_[0-9a-f]{32}", path)

    def form(path):
        page = teacher.request(path)
        return {name: field(page, name) for name in ("csrf", "revision")}

    _upload(teacher, web, path, form(path), "990001.pdf", "application/pdf", PDF)
    teacher.request(path + "/publish", form=dict(form(path), confirm="yes"), expected=(303,))
    # Content objects and individual files are separate collections. Exercise both.
    content = f"/courses/{course}/instructor/content"
    collection = teacher.request(content, expected=(303,), form=dict(
        csrf=field(teacher.request(content), "csrf"), title="Python notes", instructions="실습 전 읽기"))
    assert re.fullmatch(content + "/cc_[0-9a-f]{32}", collection)
    _upload(teacher, web, collection, form(collection), "notes.md", "text/markdown", b"# Reading\n")
    token = field(teacher.request(collection), "idempotency_key")
    teacher.request(collection + "/publish", expected=(303,),
                    form=dict(form(collection), confirm="yes", idempotency_key=token))
    commit, = re.findall(rb'<code>([0-9a-f]{40,64})</code>', teacher.request(collection))
    return path.rsplit("/", 1)[1], collection, commit


def _upload(teacher, web, path, fields, filename, media, data):
    boundary = secrets.token_hex(16)
    part = f'--{boundary}\r\nContent-Disposition: form-data; name='
    body = "".join(f'{part}"{key}"\r\n\r\n{v}\r\n' for key, v in fields.items()).encode()
    body += f'{part}"file"; filename="{filename}"\r\nContent-Type: {media}\r\n\r\n'.encode()
    body += data + f"\r\n--{boundary}--\r\n".encode()
    origin = urlsplit(web.public_base_url)
    assert origin.hostname == "127.0.0.1" and origin.scheme == "https" and origin.port
    client = http.client.HTTPSConnection(origin.hostname, origin.port, timeout=qa_timeout(10), context=web.demo_tls_context)
    try:
        client.request("POST", path + "/upload", body, {
            "Origin": web.public_base_url, "Cookie": teacher.cookie,
            "Content-Type": f"multipart/form-data; boundary={boundary}"})
        with client.getresponse() as reply:
            assert reply.status == 303, reply.status
    finally:
        client.close()


def _check_material(student, course, material, *, received):
    data = student.request("/student/api/course/" + course)["result"]
    item, = data["materials"]["items"]
    assert item["id"] == material and item["filename"] == "990001.pdf" and item["requested"] is received
    body = student.request(item["download_path"], form=dict(
        csrf=data["csrf"], revision=item["revision"], file_revision=item["file_revision"]))
    assert body == PDF
    print("Student-specific PDF and download history verified", flush=True)


def _portal_navigation(root, teacher, student, course, *, portal48=False):
    """Check both served Next pages and the rehydrated instructor's course access."""
    from test_python_institution_install import _page_chunk

    menus = []
    for suffix in ("", "/assignments"):
        html = teacher.request(f"/courses/{course}/instructor" + suffix).decode()
        if portal48 and suffix:
            # Verify the new catalog is served, not just installed on disk.
            assert '<div class="catalog-item">' in html and '<div class="catalog-name">' in html
            assert '<span class="catalog-counts">' in html and 'data-assignment-select' in html
        top, = re.findall(r'<nav class="ag-primary"[^>]*>(.*?)</nav>', html, re.S)
        links = re.findall(r'<a data-task="([^"]+)"', html)
        assert 'href="/instructor"' in top and "assignments" in links
        assert len(set(links)) == len(links)
        menus.append((re.findall(r'href="([^"]+)"', top), links))
    assert menus[0] == menus[1]
    for page, is_student in ((teacher, False), (student, True)):
        url = "/app/student" if is_student else "/app"
        html = page.request(url).decode()
        assert 'class="skip-link"' in html and 'href="#main"' in html and '본문으로 이동' in html
        _page_chunk(root, page, student=is_student)
    checks = dict(same_course_menu=True, task_count=len(links), next_pages_verified=2)
    if portal48:
        teacher.request("/instructor/operations/readiness/status", expected=(403,))
        checks.update(catalog_served=True, readiness_restricted=True)
    return checks


def _task_return(root, teacher, student, course, assignment, row):
    """Exercise the new review links and the deployed .50 bundles over HTTPS."""
    from test_python_institution_install import _page_chunk
    assert b"autogradeStudentReturn" in _page_chunk(root, student, student=True)
    receipt = f"/courses/{course}/instructor/submissions/{row['submission_id']}"
    assert row["detail_url"] == receipt
    filters = dict(assignment_id=assignment, status="published", sort="student")
    query = "?" + urlencode(filters)
    html = teacher.request(receipt + query).decode()
    parent, = re.findall(r'data-parent-link href="([^"]+)"', html)
    assert unescape(parent) == "/app?" + urlencode(dict(course_key=course, **filters))
    source = receipt + "/files/0" + query
    assert source + "#review-source" in unescape(html)
    source_html = teacher.request(source).decode()
    back, = re.findall(r'data-parent-link href="([^"]+)"', source_html)
    assert unescape(back) == receipt + query and 'id="review-source"' in source_html
    assert b'/app/_next/static/chunks/app/page-' in teacher.request(unescape(parent))
    return dict(grade_filters_retained=True, source_parent_verified=True, student_return_served=True)


# The network-free guest carries release metadata only through its target.
# Resolve lazily, without importing the desktop packaging scripts.
COMPACT_RELEASES = (51, 52, 53, 54)


def compact_release(number):
    if number == 51:
        from scripts.portal_update import ops_release as selected
    elif number == 52:
        from scripts.portal_update import menu_release as selected
    elif number == 53:
        from scripts.portal_update import access_release as selected
    elif number == 54:
        from scripts.portal_update import fit_release as selected
    else:
        raise ValueError("Unsupported compact release")
    assert selected.VERSION == f"R10.49.{number}"
    return selected


def reviewed_pair(number):
    old, new = compact_release(number - 1), compact_release(number)
    assert new.TRANSITION == f"portal-{old.VERSION.lower()}-{new.VERSION.lower()}"
    assert new.REVERSE == f"portal-{new.VERSION.lower()}-{old.VERSION.lower()}"
    if number == 53:
        assert old.WHEEL == new.WHEEL
    if number == 54:
        # The instructor menu also changes Python, unlike the .53 web patch.
        assert old.WHEEL != new.WHEEL
    return old, new


def exercise(stage, args):
    started = time.monotonic()
    target = host()
    image = grader_for(target)
    old, new, transition, start = quiz, fast, TRANSITION, 45
    targets = [v for v in COMPACT_RELEASES[1:] if getattr(args, f"portal{v}", False)]
    if targets:
        number, = targets
        old, new = reviewed_pair(number)
        transition, start = new.TRANSITION, number - 1
        assert args.guided
    elif getattr(args, "portal51", False):
        from scripts.portal_update import ux_release, ops_release
        old, new, transition, start = ux_release, ops_release, ops_release.TRANSITION, 50
        assert (old.VERSION, new.VERSION, transition) == ("R10.49.50", "R10.49.51", "portal-r10.49.50-r10.49.51")
    elif getattr(args, "portal50", False):
        from scripts.portal_update import ux_release, lab_release
        old, new, transition, start = lab_release, ux_release, ux_release.TRANSITION, 49
        assert (old.VERSION, new.VERSION, transition) == ("R10.49.49", "R10.49.50", "portal-r10.49.49-r10.49.50")
    elif getattr(args, "portal49", False):
        from scripts.portal_update import lab_release, next_release
        old, new, transition, start = next_release, lab_release, lab_release.TRANSITION, 48
        assert (old.VERSION, new.VERSION, transition) == ("R10.49.48", "R10.49.49", "portal-r10.49.48-r10.49.49")
    elif getattr(args, "portal48", False):
        from scripts.portal_update import next_release, release
        old, new, transition, start = release, next_release, next_release.TRANSITION, 47
        assert (old.VERSION, new.VERSION, transition) == ("R10.49.47", "R10.49.48", "portal-r10.49.47-r10.49.48")
    elif getattr(args, "portal", False):
        from scripts.portal_update import release
        old, new, transition, start = fast, release, release.TRANSITION, 46
    reversible = start >= 50
    all_student_files = start >= 51
    edition, kit = args.edition, args.maintenance
    name = edition + ".tar.gz"
    before = _extract_release(args.before / name, old.ARCHIVES[edition], stage / "before")
    after = _extract_release(args.after / name, new.ARCHIVES[edition], stage / "after")
    assert sha256((kit / "server" / name).read_bytes()).hexdigest() == new.ARCHIVES[edition]
    system = target.split("-")[0]
    tls, ports = _certificate(stage), _ports(2)
    web, api = (SimpleNamespace(public_base_url=f"https://127.0.0.1:{p}", demo_tls_context=tls) for p in ports)
    settings = json.loads((before / f"config/deployment/institution-{system}.example.json").read_bytes())
    google = edition == "google"
    root, profile, vault = stage / "server", stage / "profile.json", stage / "backups"
    settings.update(install_dir=str(root), tls_certificate=str(stage / "leaf.pem"), tls_key=str(stage / "leaf.key"),
                    runner_image=image, web_url=web.public_base_url, api_url=api.public_base_url,
                    allowed_cidrs=["127.0.0.1/32"], google_client_enabled=google)
    profile.write_text(json.dumps(settings))
    # Deployment switches to the normalized deployment.json after installation.
    # The operator accepts the instructor's original classroom.json input only.
    original_profile = profile
    vault.mkdir()
    shutil.copytree(args.offline / "npm/_cacache", stage / "npm/_cacache")
    env = {k: os.environ[k] for k in ("HOME", "PATH", "LANG", "LC_ALL", "USER", "TMPDIR") if k in os.environ}
    env.update(DOCKER_HOST=local_docker(), SSL_CERT_FILE=str(stage / "ca.pem"), PIP_CONFIG_FILE=os.devnull, PIP_NO_INDEX="1",
               PIP_DISABLE_PIP_VERSION_CHECK="1", PIP_NO_CACHE_DIR="1", PIP_FIND_LINKS=(args.offline / "wheels").as_uri(),
               npm_config_cache=str(stage / "npm"), npm_config_offline="true", NEXT_TELEMETRY_DISABLED="1",
               npm_config_userconfig=os.devnull, PYTHONDONTWRITEBYTECODE="1")
    verify_grader(target, env, stage)
    owner, password = secrets.token_urlsafe(28), secrets.token_urlsafe(28)
    demo = runpy.run_path(str(ROOT / "scripts/demo_python_class.py"))
    routes = []

    def checked(command, cwd, reject=None):
        child = subprocess.run(command, cwd=cwd, env=env, capture_output=True, timeout=qa_timeout(600))
        lines = (child.stderr if child.returncode else child.stdout).splitlines()
        if not lines or not lines[-1].startswith(b"{"):
            raise RuntimeError(f"Unexpected response to {Path(command[2]).name}")
        reply = json.loads(lines[-1])
        if reject:
            assert child.returncode == 1 and not reply["ok"] and reject in reply["message"], reply.get("message")
            return
        assert not child.returncode and reply["ok"], reply.get("message")
        return reply["result"]

    def cli(source, action, *extra, reject=None):
        if action in {"upgrade-plan", "upgrade", "recover-upgrade", "rollback-plan", "rollback"}:
            command = [sys.executable, "-ISB", kit / "maintain.py", "--root", root, action, *extra]
            return checked(command, kit, reject)
        command = [sys.executable, "-B", source / "scripts/deploy/deploy.py", action, "--profile", profile, *extra]
        return checked(command, source, reject)

    def operations(*args):
        return checked([root / ".venv/bin/python", "-IB", "-m", "autograde.operations_cli", *args], root)

    def guided(action, dest, *extra, reject=None):
        child = subprocess.run([sys.executable, "-ISB", kit / "classroom.py", action, "--root", root,
                                "--vault", dest, *extra], cwd=kit, env=env, capture_output=True, timeout=qa_timeout(720))
        reply = json.loads(child.stderr if child.returncode else child.stdout)
        if reject:
            assert child.returncode == 1 and not reply["ok"] and reject in reply["message"], reply.get("message")
            return
        assert not child.returncode and reply["ok"], reply.get("message")
        return reply["result"]

    probe_path = root / "data/synthetic-materials/.autograde-platform-student.lock"
    probe_body = b"synthetic student material, not a lock"

    def guided_backup(action, directory):
        report = guided(action, directory)
        record = (directory / "plan.json").read_bytes()
        assert sha256(record).hexdigest() == report["plan_sha256"]
        data = json.loads(record)
        archive, = directory.glob("*.tar.gz")
        assert sha256((directory / "closure-history.json").read_bytes()).hexdigest() == report["closure_sha256"]
        assert data["snapshot_id"] == report["snapshot_id"] and report["backup_sha256"] == data["sha256"]
        assert not report["switched"] and not report["started"]
        if all_student_files:
            import tarfile
            with tarfile.open(archive, "r:gz") as packed:
                name = probe_path.relative_to(root).as_posix()
                assert packed.getnames().count(name) == 1 and packed.getmember(name).isfile()
                assert packed.extractfile(name).read() == probe_path.read_bytes() == probe_body
        return dict(data, archive=str(archive)), report["plan_sha256"]

    @contextmanager
    def running(source):
        check_ports()
        try:
            assert all(cli(source, "start")["checks"].values())
            with _proxy(root, config, env, web):
                health = cli(source, "check")
                assert all(len(health[k]) == 8 and all(health[k].values()) for k in ("internal", "https"))
                routes.append({k: health[k] for k in ("internal", "https")})
                probe = getattr(args, "operator_status", None)
                if probe is not None:
                    probe(original_profile, env, upgraded=source == after)
                yield
        finally:
            assert cli(source, "stop")["portal_shutdown"] == "clean"
            assert not cli(source, "status")["running"]

    def fingerprint():
        files = ["deployment.json", "pilot.csv", "config/nginx.conf", "config/nginx-next.locations.conf",
                 "data/state.sqlite3", "data/instructor-identities.sqlite3"]
        if google:
            files.append("google-oauth.local.json")
        return {p: sha256((root / p).read_bytes()).digest() for p in files}

    def rehearse(backup):
        info = operations("rehearse-restore", backup["archive"], "--sha256", backup["sha256"],
                          "--compare-data-root", root / "data")
        assert info["snapshot_id"] == backup["snapshot_id"]
        assert info["offline_checks_passed"] and not info["access_review_required"]
        assert not info["services_started"] and not info["restored"]
        assert all(info["checks"][k + "_history_compared"] for k in ("identity", "seat", "closure",
                                                                     "assignment", "submission"))
        return info["checks"]

    assert not cli(before, "plan")["will_change"] and not root.exists()
    assert cli(before, "install")["status"] == "installed"
    profile = root / "deployment.json"
    if google:
        cli(after, "upgrade-plan", reject="google-oauth.local.json")
        with (root / "google-oauth.local.json").open("x") as client:
            json.dump({"web": {"client_id": "offline", "client_secret": secrets.token_urlsafe(32),
                               "redirect_uris": [web.public_base_url + "/auth/google/callback"]}}, client)
        assert not cli(before, "check-google")["network_checked"]
    _init_account([sys.executable, "-B", before / "scripts/deploy/deploy.py", "init-admin", "--profile", profile,
                   "--username", "owner", "--name", "시험 관리자"], env, owner)
    config = _loopback(root, ports)
    if start >= 49:
        proxy_config = (root / "config/nginx.conf").read_bytes()
        assert b"zone=portal_activate:" in proxy_config
    if start == 48:
        assert "zone=portal_activate:" not in (root / "config/nginx.conf").read_text()
        assert "zone=portal_activate:" in (after / "config/nginx-autograde-portal.conf.example").read_text()
    with running(before):
        trial = _course(before, root, env, web, api, owner, image)
    stale = cli(before, "backup", "--destination", vault)
    accounts = [root / ".venv/bin/python", "-IB", "-m", "autograde.instructor_identity_cli",
                "--config", root / "pilot.csv"]
    _init_account([*accounts, "create", "--username", "faculty", "--name", "담당 교수", "--role", "instructor"],
                  env, password)
    assert checked([*accounts, "grant", "--username", "faculty", "--course", trial.course], root)["action"] == "grant"
    with running(before):
        teacher, faculty = _instructor(demo, web, trial, password)
        student, _ = _login(demo, web, "990001", trial.pin)
        _grant_browser(demo, teacher, student, trial)
        private = _private_draft(student, trial)
        if start == 47:
            catalog = teacher.request(f"/courses/{trial.course}/instructor/assignments")
            assert b'<div class="catalog-item">' not in catalog
        if start >= 46:
            material, collection, commit = _publish_material(demo["field"], teacher, web, trial.course)
            _check_material(student, trial.course, material, received=False)
        plan = cli(after, "upgrade-plan")
        assert plan["status"] == "upgrade-available" and not plan["will_change"]
        assert plan["inspected_version"] == plan["installed_version"] == old.VERSION
        assert plan["requested_version"] == new.VERSION and plan["edition"] == edition
        assert plan["compatibility"]["reviewed_transition"] == transition
        assert not plan["compatibility"]["migration_required"]
        assert plan["target_release"] != plan["current_release"]
    _check_release(root, before, plan["current_release"], env)
    previous = fingerprint()
    cli(after, "upgrade", "--backup", stale["archive"], "--backup-sha256", stale["sha256"], reject="backup_mismatch")
    assert fingerprint() == previous and not (root / "run/upgrade.json").exists()
    secure = stage / "private copy"
    if start == 50 and args.guided:
        # .50 omitted lock-like names even inside student folders. A ready
        # receipt for that backup must never be produced. Only our temporary
        # probe directory and synthetic file are discarded after this check.
        incomplete = stage / "partial backup"
        with TemporaryDirectory(dir=root / "data") as probe:
            original = Path(probe) / ".autograde-platform-student.lock"
            original.write_bytes(b"synthetic, not a lock")
            guided("prepare", incomplete, reject="수업 파일 전체")
            assert original.read_bytes() == b"synthetic, not a lock" and not (incomplete / "plan.json").exists()
        print("Incomplete .50 backup stopped before prepare receipt", flush=True)
    if all_student_files:
        probe_path.parent.mkdir()
        probe_path.write_bytes(probe_body)
    if args.guided:
        backup, pin = guided_backup("prepare", secure)
        guided("apply", secure, "--plan-sha256", "0" * 64, reject="준비 기록")
        assert not (secure / "handoff.html").exists()
    else:
        backup = cli(before, "backup", "--destination", vault)
    assert sha256(Path(backup["archive"]).read_bytes()).hexdigest() == backup["sha256"]
    assert backup["snapshot_id"] != stale["snapshot_id"]
    prior = fingerprint()
    checks = rehearse(backup)
    if start >= 46:
        assert checks["material_objects"] == 1
    switch = ("--backup", backup["archive"], "--backup-sha256")
    cli(after, "upgrade", *switch, "0" * 64, reject="backup_mismatch")
    assert fingerprint() == prior and not (root / "run/upgrade.json").exists()
    print("Preserved grants, private draft and 2 submissions. Stale backup and wrong pin rejected.", flush=True)
    if args.interruptions:
        for cut_power in (True, False):
            _interrupt_practice_upgrade(kit, edition, root, env, backup, cli, after,
                                        version=start + 1, cut_power=cut_power, start=start)
            assert fingerprint() == prior
            _check_release(root, before, plan["current_release"], env)
    if args.guided:
        result = guided("apply", secure, "--plan-sha256", pin)
        assert not result["class_reopened"] and result["handoff"] == "handoff.html"
        page = (secure / result["handoff"]).read_text()
        assert all(x not in page for x in (str(root), "990001", owner, password, backup["snapshot_id"], pin, "__"))
        assert ("표준판" if not google else "Google 연동판") in page and "제출 접수</dt><dd>2</dd>" in page
        guided("apply", secure, "--plan-sha256", pin, reject="기존 확인서")
        schema = json.loads((root / "installation.json").read_bytes())["schema_verification"]
    else:
        result = cli(after, "upgrade", *switch, backup["sha256"])
        assert result["target_release"] == plan["target_release"] and result["inspected_version"] == old.VERSION
        assert result["rollback_supported"] is reversible and result["portal_assets_verified"]
        assert result["snapshot_id"] == backup["snapshot_id"]
        schema = result["schema_verification"]
    assert schema == dict(verified=True, from_schema=28, to_schema=28, data_changed=False)
    assert result["status"] == "upgraded" and result["installed_version"] == new.VERSION and not result["started"]
    preserve = {k: v for k, v in checks.items() if k != "legacy_roster_omitted"}
    assert result["preservation"] == preserve and result["backup_checks"] == 2
    assert checks["submission_receipts"] == 2
    _check_release(root, after, plan["target_release"], env)
    assert prior == fingerprint() and rehearse(backup) == checks
    active, record = (root / "source").stat(), (root / "installation.json").read_bytes()
    for action in ("upgrade-plan", "upgrade"):
        same = cli(after, action)
        assert same["status"] == "up-to-date" and not same["backup_required"] and not same["will_change"]
        assert os.path.samestat(active, (root / "source").stat())
        assert record == (root / "installation.json").read_bytes() and fingerprint() == prior
    if google:
        assert not cli(after, "check-google")["network_checked"]
    if start == 50:
        with TemporaryDirectory(dir=root / "data") as probe:
            original = Path(probe) / ".autograde-platform-student.lock"
            original.write_bytes(b"synthetic, not a lock")
            cli(after, "rollback-plan", reject="백업이 누락")
            assert original.read_bytes() == b"synthetic, not a lock"
    if reversible:
        assert cli(after, "rollback-plan")["status"] == "rollback-available"
        first_new, _ = guided_backup("backup", stage / "before reopening")
        assert first_new["snapshot_id"] != backup["snapshot_id"] and rehearse(first_new) == checks
    else:
        cli(after, "rollback-plan", reject="복귀 불가")
    rollback = {}
    with running(after):
        teacher, _ = _instructor(demo, web, trial, password, faculty)
        student, _ = _login(demo, web, "990001", trial.pin)
        navigation = (_portal_navigation(root, teacher, student, trial.course, portal48=start >= 47)
                      if start >= 46 else None)
        if start == 48:
            assert "zone=portal_activate:" not in (root / "config/nginx.conf").read_text()
            assert "zone=portal_activate:" in (root / "source/config/nginx-autograde-portal.conf.example").read_text()
        if navigation:
            assert b"<code>" + commit + b"</code>" in teacher.request(collection)
            _check_material(student, trial.course, material, received=True)
        _private_draft(student, trial, expected=private)
        if reversible:
            from operations_round_trip import both_grade_policies, inspect_admin
            current = verify_recovered(trial, web, api, inspect_admin=inspect_admin)
            assert both_grade_policies(teacher, trial, current) == faculty.grades
        else:
            verify_recovered(trial, web, api)
        url = f"/instructor/api/v1/courses/{trial.course}/results?assignment_id={trial.assignment}"
        row, = teacher.request(url)["rows"]
        assert row["score"] == 60 and row["previous_best"]["score"] == 100
        if start >= 49:
            assert (root / "config/nginx.conf").read_bytes() == proxy_config
            navigation.update(_task_return(root, teacher, student, trial.course, trial.assignment, row),
                              existing_proxy_preserved=True)
        if start >= 53:
            from check_menu_fit_assets import check_fit_assets
            navigation["fit_assets"] = check_fit_assets(root)
        if start >= 51 and sys.platform == "darwin":
            from check_installed_menu import check_installed_menu
            # verify_recovered signs the test student out. Start the browser
            # inspection with a fresh authenticated session after resubmission.
            viewer, csrf = _login(demo, web, "990001", trial.pin)
            assert viewer.request("/student/api/bootstrap")["result"]["authenticated"]
            navigation["installed_menu"] = check_installed_menu(root, web, teacher, viewer,
                                                               trial.course, trial.assignment,
                                                               check_access=start >= 52, check_fit=start >= 53)
            viewer.request("/student/api/logout", form={"csrf": csrf})
    if args.guided:
        last, _ = guided_backup("backup", stage / "new backup")
    else:
        last = cli(after, "backup", "--destination", vault)
    assert last["snapshot_id"] != backup["snapshot_id"] and rehearse(last) == dict(checks, submission_receipts=3)
    if reversible:
        from operations_round_trip import verify_rollback
        rollback = verify_rollback(cli=cli, old=before, new=after, first=backup, last=last, fingerprint=fingerprint,
                                   previous=old, updated=new,
                                   root=root, env=env, demo=demo, web=web, api=api, trial=trial, password=password,
                                   faculty=faculty, current=current, private=private, material=material, collection=collection,
                                   commit=commit, running=running, guided_backup=guided_backup, rehearse=rehearse,
                                   grade_row=row, instructor=_instructor, navigation=_portal_navigation)
    if all_student_files:
        assert probe_path.read_bytes() == probe_body
        rollback["lock_named_material_preserved"] = True
    return dict(ok=True, edition=edition, before=old.ARCHIVES[edition], after=new.ARCHIVES[edition],
                transition=transition, platform=sys.platform, synthetic=True, loopback=True, docker=True,
                **(x86_receipt(target) or {"grader": image}),
                external_google_account_tested=False, local_google_config_checked=google,
                production_approved=False, maintenance_sha256=sha256((kit / "maintain.py").read_bytes()).hexdigest(),
                prior_grades=[60, 100], resubmission=60, previous_best=100, submission_sources_verified=3,
                account_mfa=["admin", "instructor"], scoped_instructor_403=["accounts", "admin/plugins"],
                instructor_semester_csv_preserved=True, student_private_source_restored=True,
                wrong_sha_rejected=True, stale_account_backup_rejected=True, idempotent_update=True,
                interruption_recovery=args.interruptions, missing_css_recovery=args.interruptions,
                schema=schema, preservation=preserve, backup_checks=result["backup_checks"],
                guided=args.guided, **({"classroom_sha256": sha256((kit / "classroom.py").read_bytes()).hexdigest()}
                                      if args.guided else {}),
                post_submission_backup_receipts=3, **rollback,
                **({"partial_backup_refused_at_prepare": args.guided,
                    "rollback_rejected_legacy_backup_exclusions": True} if start == 50 else {}),
                **({"navigation": navigation, "private_material_and_history_verified": True,
                    "content_commit_preserved": True} if navigation else {}),
                routes=routes, clean_stops=len(routes), elapsed_seconds=round(time.monotonic() - started, 1))


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--edition", required=True, choices=fast.ARCHIVES)
    versions = parser.add_mutually_exclusive_group()
    versions.add_argument("--portal", action="store_true", help="Exercise the reviewed .46 to .47 portal updater")
    versions.add_argument("--portal48", action="store_true", help="Exercise the reviewed .47 to .48 portal updater")
    versions.add_argument("--portal49", action="store_true", help="Exercise the reviewed .48 to .49 portal updater")
    versions.add_argument("--portal50", action="store_true", help="Exercise the reviewed .49 to .50 portal updater")
    for number in COMPACT_RELEASES:
        versions.add_argument(f"--portal{number}", action="store_true",
                              help=f"Exercise the .{number-1} to .{number} update and offline rollback")
    parser.add_argument("--interruptions", action="store_true", help="Only in the temporary trial installation")
    parser.add_argument("--guided", action="store_true", help="Run the bundled prepare/apply/backup workflow")
    for name in ("before", "after", "offline", "maintenance"):
        parser.add_argument("--" + name, type=Path, required=True)
    args = parser.parse_args()
    if not __debug__ or sys.version_info[:2] != (3, 12) or os.geteuid() == 0:
        parser.error("Use Python 3.12 with assertions enabled as an unprivileged user")
    for path in (args.before, args.after, args.offline, args.maintenance):
        if path != path.resolve(strict=True):
            parser.error("Absolute paths without aliases are required")
    os.umask(0o077)
    with exclusive_rehearsal(), TemporaryDirectory(prefix="ag-setup-", dir="/tmp") as tmp, redirect_stdout(sys.stderr):
        report = exercise(Path(tmp).resolve(), args)
    print(json.dumps(report, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
