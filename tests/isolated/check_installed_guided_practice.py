"""Run a private, offline installation of a reviewed practice build through a real Chrome session.

Use a dedicated test machine with local Docker, the pinned grader image, Nginx,
Node and the development QA venv (Python 3.12, Playwright, pytest). Run once per
edition with -IB and free loopback ports 18080–18082. No external login is used.
"""
from argparse import ArgumentParser
from datetime import date
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import runpy
import secrets
import select
import subprocess
import sys
from tempfile import TemporaryDirectory
import time
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
SCRIPTS = HERE.parents[1] / "scripts"


def _stage(archive, edition, dependencies, stage, cache, revision):
    """Bind offline wheels and npm cache to the exact tar before running any of its code."""
    from build_python_acceptance import _requirements
    import prepare_offline_classroom as offline
    from prepare_python_feedback_update import TARGETS, unpack

    payload = offline.local(archive, 16 << 20)
    if sha256(payload).hexdigest() != TARGETS[revision][edition]:
        raise ValueError(f"Expected the pinned R10.49.{revision} archive for this edition")
    bundle = stage / "bundle"
    (bundle / edition).mkdir(parents=True)
    (bundle / edition / offline.KIT).write_bytes(payload)
    kit, version = unpack(bundle, edition, stage)
    assert version == revision
    locks = offline._server_locks(payload)
    locks["qa-requirements.txt"] = _requirements(locks["uv.lock"])
    assert offline._google(locks) == (edition == "google")
    meta = offline.verify(locks, dependencies, cache)
    env = {key: os.environ[key] for key in ("HOME", "PATH", "LANG", "TMPDIR", "DOCKER_CONTEXT") if key in os.environ}
    env.update(offline.exports(cache))
    env["SSL_CERT_FILE"] = str(stage / "ca.pem")
    return kit / "source", env, meta


def _lesson(source, root, env, web, password, image, evidence, *, offline_save):
    """Use only the synthetic administrator's HTTPS session to provision a student and publish."""
    from autograde.instructor_sessions import totp
    from institution_capacity import enroll_one
    from test_python_https_classroom import _login
    from test_python_institution_install import _assignment_admin, _publish_bicycle, _start_course
    from test_python_guided_practice import guided_browser

    demo = runpy.run_path(str(SCRIPTS / "demo_python_class.py"))
    teacher, path = _login(demo, web, "owner", password)
    assert path == "/instructor/account"
    field = demo["field"]
    setup = teacher.request(path + "/mfa", form=dict(csrf=field(teacher.request(path), "csrf")))
    seed = re.search(rb"<code>([A-Z2-7]{32})</code>", setup)[1].decode()
    confirmed = teacher.request(path + "/mfa/confirm", form=dict(csrf=field(setup, "csrf"),
                                                                 factor=totp(seed, int(time.time()) // 30)))
    assert confirmed.count(b"RC-") == 8
    csrf = field(teacher.request("/instructor/admin"), "csrf")
    today = date.today()
    course_form = dict(csrf=csrf, code="py101", name="Python 입문", year=str(today.year),
                       semester="1" if today.month <= 6 else "2", section="01", description="합성 수업")
    base = teacher.request("/instructor/courses", expected=(303,), form=course_form)
    course = base.split("/")[2]
    _start_course(teacher, base, csrf)
    pin = enroll_one(demo, teacher, course, "990003")
    policy = [root / ".venv/bin/python", "-I", root / "source/scripts/configure_portal_ui.py",
              "--config", root / "pilot.csv", "--enable", course, "--apply"]
    assert json.loads(subprocess.check_output(policy, cwd=root, env=env, timeout=20))["applied"]
    assert course in json.dumps(teacher.request("/instructor/api/v1/bootstrap"))
    admin = _assignment_admin(root, image)
    assignment, _ = _publish_bicycle(demo, teacher, base, course, admin, source)
    guided_browser(web.public_base_url, teacher, base, course, assignment, pin,
                   source / "src/autograde/workshops/python_bicycle/instructor", "chrome", evidence, offline_save=offline_save)
    row, = admin.state.list_bundle_dashboard_rows(course_key=course)
    assert row.student_key == "990003" and row.submission_count == 2 and row.latest_score == 100


def _exercise(source, stage, env, image, evidence, *, pause_before_start=False, offline_save=False):
    # The QA client and read-only assertions use the pinned tar's Python sources.
    # The running service uses the installed wheel in its own .venv.
    sys.path.insert(0, str(source / "src"))
    import autograde
    assert Path(autograde.__file__).resolve().is_relative_to(source / "src")
    from classroom_https import LOOPBACK, _certificate, _ports
    from test_python_institution_install import _check_release, _check_browser_practice, _init_account, _proxy

    tls = _certificate(stage)
    ports = _ports(2)
    web, api = [SimpleNamespace(public_base_url=f"https://{LOOPBACK}:{p}", demo_tls_context=tls) for p in ports]
    root, profile = stage / "server", stage / "test.json"
    platform = "macos" if sys.platform == "darwin" else "ubuntu"
    values = json.loads((source / f"config/deployment/institution-{platform}.example.json").read_text())
    values.update(install_dir=str(root), tls_certificate=str(stage / "leaf.pem"), tls_key=str(stage / "leaf.key"),
                  runner_image=image, web_url=web.public_base_url, api_url=api.public_base_url, allowed_cidrs=["127.0.0.1/32"])
    profile.write_text(json.dumps(values))
    entry = [sys.executable, "-ESB", source / "scripts/deploy/deploy.py"]

    def run(command, timeout=120):
        reply = subprocess.check_output([*entry, command, "--profile", profile], cwd=source, env=env, timeout=timeout)
        return json.loads(reply.decode().strip().splitlines()[-1])["result"]

    assert run("install", 900)["status"] == "installed"
    manifest = json.loads((source / ".autograde-source-manifest.json").read_bytes())
    release = values["installation_id"] + "-" + sha256(json.dumps(manifest, sort_keys=True).encode()).hexdigest()[:16]
    _check_release(root, source, release, env)
    print("Verified installed Python wheel and source manifest", release, flush=True)
    if pause_before_start:
        print("Offline install complete. Type START within 15 minutes when the three test ports are free.", flush=True)
        if not select.select([sys.stdin], [], [], 900)[0] or sys.stdin.readline().strip() != "START":
            raise SystemExit("Cancelled before opening any listeners")
    password = secrets.token_urlsafe(28)
    _init_account([*entry, "init-admin", "--profile", profile, "--username", "owner",
                   "--name", "시험 관리자"], env, password)
    conf = root / "config/nginx.conf"
    text = re.sub(r"^user [^\n]+;\n", "", conf.read_text(), flags=re.MULTILINE)
    for port in ports:
        text = text.replace(f"listen {port} ssl;", f"listen {LOOPBACK}:{port} ssl;")
    assert re.findall(r"^\s*listen\s+([^;]+);", text, flags=re.M) == [f"{LOOPBACK}:{p} ssl" for p in ports]
    conf.write_text(text)
    try:
        assert all(run("start")["checks"].values())
        with _proxy(root, conf, env, web):
            checks = run("check")
            for layer in ("internal", "https"):
                assert len(checks[layer]) == 8 and checks[layer]["api_route"] and all(checks[layer].values())
            _check_browser_practice(root, web, "guided")
            _lesson(source, root, env, web, password, image, evidence, offline_save=offline_save)
    finally:
        stopped = run("stop")
        assert not stopped["running"] and stopped["portal_shutdown"] == "clean"
    return release


def main():
    if not __debug__ or not sys.flags.isolated or sys.version_info[:2] != (3, 12) or os.geteuid() == 0:
        raise SystemExit("Run as a normal user with Python 3.12 -IB and assertions enabled")
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--revision", type=int, choices=(17, 20), default=17)
    parser.add_argument("--archive", required=True, type=Path)
    parser.add_argument("--offline", required=True, type=Path)
    parser.add_argument("--edition", required=True, choices=("standard", "google"))
    parser.add_argument("--evidence", required=True, type=Path)
    parser.add_argument("--image", required=True, help="Preloaded local grading image pinned by digest")
    parser.add_argument("--pause-before-start", action="store_true",
                        help="Stage the two editions concurrently and run one server at a time")
    args = parser.parse_args()
    os.umask(0o077)
    sys.path[:0] = [str(HERE), str(SCRIPTS)]
    from prepare_python_feedback_update import TARGETS
    if os.environ.get("DOCKER_HOST") or not re.fullmatch(r"[a-z0-9./:_-]+@sha256:[a-f0-9]{64}", args.image):
        raise ValueError("Use a digest-pinned image in a local Docker context")
    endpoint = subprocess.check_output(["docker", "context", "inspect", "--format", "{{.Endpoints.docker.Host}}"],
                                       text=True, timeout=12).strip()
    if not endpoint.startswith("unix:///"):
        raise ValueError("A local Docker daemon is required")
    subprocess.run(["docker", "image", "inspect", args.image], check=True, stdout=subprocess.DEVNULL, timeout=15)
    args.evidence.mkdir(mode=0o700)
    # The shipped supervisor requires a short control socket path.
    with TemporaryDirectory(prefix="ag-setup-", dir="/tmp") as folder, TemporaryDirectory() as deps:
        stage = Path(folder).resolve()
        source, env, meta = _stage(args.archive.absolute(), args.edition, args.offline.absolute(), stage, Path(deps), args.revision)
        release = _exercise(source, stage, env, args.image, args.evidence, pause_before_start=args.pause_before_start,
                            offline_save=args.revision == 20)
    assert not stage.exists() and not Path(deps).exists()
    result = dict(release=f"R10.49.{args.revision}", edition=args.edition, kit_sha256=TARGETS[args.revision][args.edition],
                  portal_zip_downloaded_and_saved=args.revision == 20,
                  installed_release_id=release, offline_sha256=meta["sha256"], image=args.image, target=meta["target"],
                  synthetic=True, passed=True, production_approved=False, google_oauth_exercised=False,
                  scores=[60, 100], previous_best=60, instructor_confirmation=True, browser="chrome",
                  practice_outputs=[[500, 500], [500, 1000]], submissions=2, restored_from_fresh_seat=True,
                  clean_shutdown=True, temporary_installation_removed=True)
    (args.evidence / "guided.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
