"""Exercise a sealed .57 or .58 server via two synchronized HTTPS portal waves.

Uses a fresh private loopback installation, 20-60 synthetic accounts and the
installed Docker workers. Only aggregate metrics and public artifact pins leave
the directory. Run with python3.12 -IB in the isolated desktop QA environment.
"""

import json
import os
import secrets
import subprocess
import sys
import tarfile
import threading
import time
from argparse import ArgumentParser
from collections import Counter
from contextlib import redirect_stdout
from hashlib import sha256
from io import BytesIO, StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE), str(ROOT), str(ROOT / "src")]

from institution_guard import check_ports, exclusive_rehearsal
from portal_active_results import interval

from scripts.portal_update import board_release, session_release as current
from scripts.qa_files import _cli_path, _read


TARGET = "macos-arm64"


def pin_client_package(media, edition, work, *, release=current, target=TARGET):
    """Resolve QA imports to exactly the wheel deployed to the temporary server."""
    name = f"Autograde-Server-{release.VERSION}-{edition}-{target}.zip"
    raw = _read(media / f"Autograde-Server-{release.VERSION}" / name, 160 << 20)
    if sha256(raw).hexdigest() != release.DELIVERIES[name]:
        raise ValueError("Unreviewed server input")
    with ZipFile(BytesIO(raw)) as server:
        compact = server.read(f"Autograde-Compact-{edition}-{target}.zip")
    with ZipFile(BytesIO(compact)) as kit:
        archive = kit.read("server.tar.gz")
    if sha256(archive).hexdigest() != release.ARCHIVES[edition]:
        raise ValueError("Wrong server edition")
    with tarfile.open(fileobj=BytesIO(archive), mode="r:gz") as package:
        member = package.getmember(
            "Autograde-Institution-Python/source/release/school_autograde-0.1.0-py3-none-any.whl"
        )
        assert member.isreg() and member.size < 8 << 20
        wheel = package.extractfile(member).read()
    if sha256(wheel).hexdigest() != release.WHEEL or "autograde" in sys.modules:
        raise ValueError("Unexpected QA package")
    local = work / "wheel"
    local.mkdir()
    with ZipFile(BytesIO(wheel)) as archive:
        archive.extractall(local)
    sys.path.insert(0, str(local))
    import autograde

    assert Path(autograde.__file__) == local / "autograde/__init__.py"


def set_up_modules():
    global seat, clients, institution, account, install
    import check_seat_release as seat
    import institution_web_capacity as clients
    import test_python_institution_install as institution

    account, install = seat.account, seat.account.install


if __name__ != "__main__":
    set_up_modules()


class Metrics(StringIO):
    """Keep raw diagnostics private, forwarding only closed phase names."""

    def write(self, value):
        if value.startswith("WEB_CLASS_STAGE ") and value.split()[-1] in (
            "enroll",
            "login",
            "practice",
            "first",
            "final",
            "restore",
            "guidance",
            "export",
            "logout",
        ):
            print(value.strip(), file=sys.stderr, flush=True)
        return super().write(value)

    def record(self, tag):
        (row,) = [line[len(tag) + 1 :] for line in self.getvalue().splitlines() if line.startswith(tag + " ")]
        return json.loads(row)


class Monitor:
    """Record sampled concurrency and the exact RUNNING timestamps separately."""

    def __init__(self):
        self.waves, self.reads, self.states = [], [], Counter()
        self.lock = threading.Lock()
        self.observe = clients._observe

    def snapshot(self, state, assignment, previous):
        with state._connection() as db:
            rows = db.execute(
                "SELECT submission_id,state FROM bundle_submission_requests WHERE assignment_id=?",
                (assignment,),
            ).fetchall()
        counts = Counter(row["state"] for row in rows if row["submission_id"] not in previous)
        return [
            counts["accepted"] + counts["queued"],
            counts["running"],
            counts["graded"],
            counts["published"],
        ]

    def queued(self, state, assignment, previous, jobs):
        samples, errors = [], []
        stop = threading.Event()
        start = time.monotonic()

        def sample():
            try:
                while not stop.is_set():
                    row = self.snapshot(state, assignment, previous)
                    samples.append([round(time.monotonic() - start, 3), *row])
                    if row[-1] == len(jobs) or stop.wait(0.25):
                        break
            except Exception as exc:  # noqa: BLE001 - propagate any sampler failure on the main thread
                errors.append(exc)

        thread = threading.Thread(target=sample)
        thread.start()
        try:
            running = self.observe(state, assignment, previous, jobs)
        finally:
            stop.set()
            thread.join()
        if errors:
            raise errors[0]
        row = self.snapshot(state, assignment, previous)
        assert row == [0, 0, 0, len(jobs)] and len(running) == len(jobs)
        if not samples or samples[-1][1:] != row:
            samples.append([round(time.monotonic() - start, 3), *row])
        self.waves.append(
            {
                "queue_peak": max(r[1] for r in samples),
                "running_peak": max(r[2] for r in samples),
                "timeline": samples,
            }
        )
        return running

    def visible(self, portal, trial, student, record, prior):
        """Match the scoped portal timer while checking current and previous scores on every GET."""
        sid, score, code_digest, _ = record
        start, delay = time.monotonic(), None
        while time.monotonic() - start < 360:
            sent = time.monotonic()
            overview, _, revision = clients._overview(
                portal.portal, portal.scope, trial.course, student, trial.assignment
            )
            received = time.monotonic()
            assert revision == portal.revision
            (latest,) = overview["latest"]
            assert (latest["assignment_id"], latest["submission_id"], latest["code_version"]) == (
                trial.assignment,
                sid,
                code_digest,
            )
            assert (latest["previous_best_id"], latest["previous_best_score"]) == (
                prior[:2] if prior else (None, None)
            )
            state = latest["state"]
            with self.lock:
                self.states[state] += 1
                self.reads.append(received - sent)
            if state in ("infra_failed", "assessment_failed"):
                raise clients._GradeInterrupted("Grading stopped after receipt")
            if state == "published" and latest["published_at"] is not None:
                assert (latest["score"], latest["max_score"]) == (score, 100)
                expected = [record[:3]] + ([prior[:3]] if prior else [])
                assert [
                    (r["submission_id"], r["score"], r["code_version"]) for r in overview["history"]
                ] == expected
                return latest["published_at"]
            assert state in ("accepted", "queued", "running", "graded", "published")
            assert latest["score"] is None and latest["published_at"] is None
            next_delay = interval(state, received - start)
            time.sleep(next_delay if delay != next_delay else next_delay - (received - sent) % next_delay)
            delay = next_delay
        raise clients._GradeVisibilityTimeout("Portal score not visible within 360 seconds")


def exercise(stage, media, edition, students, *, spec=current, target=TARGET):
    started = time.monotonic()
    image = install.grader_for(target)
    number = int(spec.VERSION.rsplit(".", 1)[1])
    with (
        patch.object(account, "VERSIONS", {number: spec}),
        patch.object(install, "compact_release", {number: spec}.__getitem__),
    ):
        selected = account.inputs(media, stage, number, edition, target)
        original, release, pin = install.source_fixture(stage, selected, target)
    assert release["wheel_sha256"] == spec.WHEEL
    root, profile = stage / "server", stage / "classroom.json"
    tls, ports = install._certificate(stage), install._ports(2)
    web, api = (
        SimpleNamespace(public_base_url=f"https://127.0.0.1:{p}", demo_tls_context=tls) for p in ports
    )
    template = original / f"config/deployment/institution-{target.split('-')[0]}.example.json"
    settings = json.loads(template.read_bytes())
    assert settings["worker_count"] == 4 and settings["course_keys"] == []
    settings.update(
        install_dir=str(root),
        tls_certificate=str(stage / "leaf.pem"),
        tls_key=str(stage / "leaf.key"),
        runner_image=image,
        web_url=web.public_base_url,
        api_url=api.public_base_url,
        allowed_cidrs=["127.0.0.1/32"],
        google_client_enabled=edition == "google",
    )
    if target == "ubuntu-arm64":
        assert selected.page is None
        profile.write_text(json.dumps(settings))
        page = None
    else:
        page = install.browser_profile(selected.page, settings, target, edition, profile, spec.VERSION)
    env = {
        "PATH": os.environ["PATH"],
        "HOME": str(stage),
        "TMPDIR": str(stage),
        "SSL_CERT_FILE": str(stage / "ca.pem"),
        "LANG": "C.UTF-8" if target == "ubuntu-arm64" else "en_US.UTF-8",
        "DOCKER_HOST": install.local_docker(),
        "PYTHONDONTWRITEBYTECODE": "1",
        "NEXT_TELEMETRY_DISABLED": "1",
    }
    install.verify_grader(target, env, stage)

    def invoke(command, *, setup=False):
        child = subprocess.run(
            command,
            cwd=stage,
            env=env,
            capture_output=True,
            stdin=subprocess.DEVNULL,
            timeout=750,
            check=False,
        )
        if child.returncode != 0:
            raise RuntimeError("Local installation command was unsuccessful")
        item = json.loads(child.stdout if setup else child.stdout.splitlines()[-1])
        assert item["ok"] is True
        return item if setup else item["result"]

    for action in ("check", "install", "inspect"):
        print(edition, action, file=sys.stderr, flush=True)
        result = invoke(
            [sys.executable, "-ISB", selected.tool, action, "--kits", selected.kits, "--json"], setup=True
        )
        assert result["release"] == spec.VERSION and result["action"] == action
        if action == "check":
            assert not os.path.lexists(root)
        else:
            assert (
                result["installed"] is (action == "install")
                and result["inspected"]
                and result["web_build_verified"]
            )
    source = root / "source"
    manifest = json.loads((original / ".autograde-source-manifest.json").read_bytes())
    version = (
        settings["installation_id"]
        + "-"
        + sha256(json.dumps(manifest, sort_keys=True).encode()).hexdigest()[:16]
    )
    install._check_release(root, original, version, env)
    entry = [sys.executable, "-ESB", source / "scripts/deploy/deploy.py"]
    profile_args = ["--profile", root / "deployment.json"]

    def run(action):
        return invoke([*entry, action, *profile_args])

    assert not run("status")["running"]
    if edition == "google":
        callback = web.public_base_url + "/auth/google/callback"
        with (root / "google-oauth.local.json").open("x") as client:
            json.dump(
                {
                    "web": {
                        "client_id": "offline",
                        "client_secret": secrets.token_urlsafe(32),
                        "redirect_uris": [callback],
                    }
                },
                client,
            )
        check = run("check-google")
        assert (
            check["google_client_ready"]
            and check["redirect_uri"] == callback
            and check["network_checked"] is False
        )
    owner = secrets.token_urlsafe(28)
    install._init_account(
        [*entry, "init-admin", *profile_args, "--username", "owner", "--name", "시험 관리자"], env, owner
    )
    config = install._loopback(root, ports)
    check_ports()
    stream, monitor = Metrics(), Monitor()
    try:
        assert all(run("start")["checks"].values())
        with install._proxy(root, config, env, web):
            health = run("check")
            for scope in ("internal", "https"):
                assert health[scope].keys() == install.ENDPOINTS and all(
                    v is True for v in health[scope].values()
                )
            workers = institution._installed_workers(root, web, api, settings["worker_count"])
            print(edition, "course", file=sys.stderr, flush=True)
            with (
                redirect_stdout(stream),
                patch.dict(os.environ, AUTOGRADE_CAPACITY_TIMING="1"),
                patch.object(clients, "_observe", monitor.queued),
                patch.object(clients, "_visible", monitor.visible),
            ):
                install._course(
                    source, root, env, web, api, owner, image, web_class_size=students, workers=workers
                )
    finally:
        assert run("stop")["portal_shutdown"] == "clean" and not run("status")["running"]
    check_ports()
    report = {
        "release": spec.VERSION,
        "edition": edition,
        "target": target,
        "workers": workers,
        "students": students,
        "client_wheel_sha256": spec.WHEEL,
        "server_sha256": spec.DELIVERIES[f"Autograde-Server-{spec.VERSION}-{edition}-{target}.zip"],
        "setup_sha256": selected.sha256,
        "compact_sha256": pin,
        "page_sha256": page,
        "synthetic": True,
        "loopback": True,
        "docker": True,
        "https": True,
        "clean_stop": True,
        "production_approved": False,
        "physical_seats": False,
        "external_google_account_tested": False,
        "metrics": stream.record("WEB_CLASS_METRICS"),
        "restore": stream.record("WEB_RESTORE_METRICS"),
        "guidance": stream.record("WEB_GUIDANCE_METRICS"),
        "elapsed_seconds": round(time.monotonic() - started, 1),
        "portal_reads": {
            "states": dict(monitor.states),
            "requests": len(monitor.reads),
            "read_seconds": clients._seconds(monitor.reads),
        },
    }
    report["waves"] = {
        name: dict(**row, **stream.record("WEB_CLASS_TIMING " + name))
        for name, row in zip(("first", "final"), monitor.waves, strict=True)
    }
    return report


def main():
    p = ArgumentParser(description=__doc__, allow_abbrev=False)
    p.add_argument("--edition", choices=("standard", "google"), required=True)
    p.add_argument("--media", type=_cli_path, required=True)
    p.add_argument("--output", type=_cli_path, required=True)
    p.add_argument("--students", type=int, choices=range(20, 61), metavar="20..60", default=20)
    p.add_argument("--release", type=int, choices=(57, 58), default=57)
    a = p.parse_args()
    guest = (sys.platform == "linux" and a.release == 58 and os.getuid() == 1000
             and os.uname().machine == "aarch64" and Path("/dev/vdb").is_block_device()
             and Path("/dev/vdc").is_block_device() and os.listdir("/sys/class/net") == ["lo"])
    if not (
        __debug__
        and sys.flags.isolated
        and sys.flags.dont_write_bytecode
        and sys.version_info[:2] == (3, 12)
        and os.getuid() == os.geteuid() != 0
        and (sys.platform == "darwin" or guest)
    ):
        p.error("Use python3.12 -IB on an Apple Silicon Mac or the isolated .58 Ubuntu trial VM.")
    target = "ubuntu-arm64" if guest else TARGET
    spec = board_release if a.release == 58 else current
    if (
        a.output.parent.resolve(strict=True) != a.output.parent
        or os.path.lexists(a.output)
        or a.media.resolve(strict=True) != a.media
        or a.output.is_relative_to(a.media)
    ):
        p.error("Use a new file outside the actual media directory.")
    os.umask(0o077)
    try:
        with (
            exclusive_rehearsal(),
            TemporaryDirectory(prefix="ag-setup-", dir=Path("/tmp").resolve()) as temp,
            redirect_stdout(sys.stderr),
        ):
            pin_client_package(a.media, a.edition, Path(temp), release=spec, target=target)
            set_up_modules()
            assert install.host() == target
            report = exercise(Path(temp), a.media, a.edition, a.students, spec=spec, target=target)
    except Exception as error:  # noqa: BLE001 - third-party tracebacks may expose private test credentials
        import traceback

        trace = [(Path(f.filename).name, f.lineno) for f in traceback.extract_tb(error.__traceback__)]
        print(json.dumps({"ok": False, "error": type(error).__name__, "locations": trace}), file=sys.stderr)
        return 1
    with a.output.open("x", encoding="utf-8") as output:
        json.dump(report, output, sort_keys=True, indent=2, allow_nan=False)
        output.write("\n")
    print(json.dumps({"ok": True, "release": spec.VERSION, "edition": a.edition, "students": a.students}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
