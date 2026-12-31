"""Run two simultaneous HTTPS waves against the .62 server from the update ZIP.

Only for the disposable Ubuntu ARM64 guest. The .61 kit supplies the offline
dependency cache, not the deployed server. This is an engineering performance
trial, not evidence of a .62 standalone installer or an in-place upgrade.
"""
from argparse import ArgumentParser
from contextlib import redirect_stdout
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
from tempfile import TemporaryDirectory
import time
import traceback
from types import SimpleNamespace
from unittest.mock import patch
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
if __name__ == "__main__":
    sys.path[:0] = [str(HERE), str(ROOT)]

from scripts.portal_update import receipt_release as current
from scripts.qa_files import _read

TARGET = "ubuntu-arm64"
PRIOR = current.previous


def _guest():
    return (__debug__ and sys.flags.isolated and sys.dont_write_bytecode and sys.version_info[:2] == (3, 12)
            and sys.platform == "linux" and os.uname().machine == "aarch64"
            and os.getuid() == os.geteuid() == 1000 and Path("/dev/vdb").is_block_device()
            and Path("/dev/vdc").is_block_device() and os.listdir("/sys/class/net") == ["lo"])


def _server(media, edition):
    data = _read(media / Path(current.UPDATE).stem / current.UPDATE, 24 << 20)
    if sha256(data).hexdigest() != current.DELIVERIES[current.UPDATE]:
        raise ValueError("Unexpected update ZIP")
    with ZipFile(BytesIO(data)) as package:
        archive = package.read("server/" + edition + ".tar.gz")
    if sha256(archive).hexdigest() != current.ARCHIVES[edition]:
        raise ValueError("Unexpected server archive")
    return archive


def _pin_client(archive, work):
    """Import the test client from exactly the wheel used in this VM's new installation."""
    import tarfile

    with tarfile.open(fileobj=BytesIO(archive), mode="r:gz") as package:
        wheel = package.extractfile("Autograde-Institution-Python/source/release/"
                                    "school_autograde-0.1.0-py3-none-any.whl").read()
    if sha256(wheel).hexdigest() != current.WHEEL or "autograde" in sys.modules:
        raise ValueError("Unexpected client import")
    location = work / "client"
    location.mkdir()
    with ZipFile(BytesIO(wheel)) as package:
        package.extractall(location)
    sys.path.insert(0, str(location))
    import autograde
    assert Path(autograde.__file__) == location / "autograde/__init__.py"


def _prepare(capacity, args, work, archive):
    from scripts.portal_setup import driver

    account, install = capacity.account, capacity.install
    with patch.object(account, "VERSIONS", {61: PRIOR}), patch.object(install, "compact_release", {61: PRIOR}.__getitem__):
        kit = account.inputs(args.media, work, 61, args.edition, TARGET)
        before, _, pin = install.source_fixture(work, kit, TARGET)
    bundle, cache = work / "compact", work / "offline"
    driver.unpack(kit.kits / f"Autograde-Compact-{args.edition}-{TARGET}.zip", pin, bundle)
    path = work / "current.tar.gz"
    path.write_bytes(archive)
    source = install._extract_release(path, current.ARCHIVES[args.edition], work / "current")
    manifest = json.loads((source.parent / "RELEASE.json").read_bytes())
    assert manifest["trial"] is True and manifest["production_approved"] is False
    assert manifest.get("google_client_available", False) is (args.edition == "google")
    wheel, = (source / "release").glob("*.whl")
    assert sha256(wheel.read_bytes()).hexdigest() == manifest["wheel_sha256"] == current.WHEEL
    for name in ("release/server-requirements.txt", "web/package-lock.json"):
        assert (source / name).read_bytes() == (before / name).read_bytes()
    result = driver.invoke([sys.executable, "-ISB", "prepare.py", "--output", cache],
                           bundle, dict(os.environ), timeout=240)
    assert result.returncode == 0
    return source, pin, cache


def _trial(capacity, args, work, source, cache):
    import check_portal_latency as probe
    from scripts.portal_setup import driver

    install, clients = capacity.install, capacity.clients
    edition, students = args.edition, args.students
    image = install.grader_for(TARGET)
    root, profile = work / "server", work / "profile.json"
    tls, ports = install._certificate(work), install._ports(2)
    web, api = (SimpleNamespace(public_base_url=f"https://127.0.0.1:{p}", demo_tls_context=tls) for p in ports)
    settings = json.loads((source / "config/deployment/institution-ubuntu.example.json").read_bytes())
    assert settings["worker_count"] == 4 and settings["course_keys"] == []
    settings.update(install_dir=str(root), tls_certificate=str(work / "leaf.pem"), tls_key=str(work / "leaf.key"),
                    runner_image=image, web_url=web.public_base_url, api_url=api.public_base_url,
                    allowed_cidrs=["127.0.0.1/32"], google_client_enabled=edition == "google")
    profile.write_text(json.dumps(settings))
    env = dict(PATH=os.environ["PATH"], HOME=str(work), TMPDIR=str(work), LANG="C.UTF-8",
               SSL_CERT_FILE=str(work / "ca.pem"), DOCKER_HOST=install.local_docker(), PYTHONDONTWRITEBYTECODE="1",
               PIP_CONFIG_FILE=os.devnull, PIP_NO_INDEX="1", PIP_FIND_LINKS=(cache / "wheels").as_uri(),
               PIP_DISABLE_PIP_VERSION_CHECK="1", PIP_NO_CACHE_DIR="1", npm_config_userconfig=os.devnull,
               npm_config_cache=str(cache / "npm"), npm_config_offline="true", NEXT_TELEMETRY_DISABLED="1")
    install.verify_grader(TARGET, env, work)
    entry = [sys.executable, "-ESB", source / "scripts/deploy/deploy.py"]

    def deploy(action):
        child = driver.invoke([*entry, action, "--profile", profile], source, env, timeout=900)
        if child.returncode:
            raise RuntimeError("Deployment command failed: " + action)
        item = json.loads(child.stdout.splitlines()[-1])
        assert item["ok"] is True
        return item["result"]

    assert not deploy("plan")["will_change"] and not root.exists()
    assert deploy("install")["status"] == "installed"
    profile = root / "deployment.json"
    manifest = json.loads((source / ".autograde-source-manifest.json").read_bytes())
    version = settings["installation_id"] + "-" + sha256(json.dumps(manifest, sort_keys=True).encode()).hexdigest()[:16]
    install._check_release(root, source, version, env)
    if edition == "google":
        callback = web.public_base_url + "/auth/google/callback"
        with (root / "google-oauth.local.json").open("x") as client:
            json.dump({"web": {"client_id": "offline", "client_secret": secrets.token_urlsafe(32),
                               "redirect_uris": [callback]}}, client)
        check = deploy("check-google")
        assert check["google_client_ready"] and check["redirect_uri"] == callback and check["network_checked"] is False
    owner = secrets.token_urlsafe(28)
    install._init_account([*entry, "init-admin", "--profile", profile, "--username", "owner", "--name", "시험 관리자"],
                          env, owner)
    config = install._loopback(root, ports)
    stream, monitor = capacity.Metrics(), probe.Polls("candidate")
    with patch.object(probe, "ROOT", root / "source"):
        timer_checks = probe.verify_candidate()
    assert timer_checks == 72
    capacity.check_ports()
    try:
        assert all(deploy("start")["checks"].values())
        with install._proxy(root, config, env, web):
            health = deploy("check")
            for scope in ("internal", "https"):
                assert health[scope].keys() == install.ENDPOINTS and all(v is True for v in health[scope].values())
            workers = capacity.institution._installed_workers(root, web, api, 4)
            with (redirect_stdout(stream), patch.dict(os.environ, AUTOGRADE_CAPACITY_TIMING="1"),
                  patch.object(clients, "_observe", monitor.queued), patch.object(clients, "_visible", monitor.visible)):
                install._course(root / "source", root, env, web, api, owner, image,
                                web_class_size=students, workers=workers)
    finally:
        assert deploy("stop")["portal_shutdown"] == "clean" and not deploy("status")["running"]
    capacity.check_ports()
    return _measurements(stream, monitor, students, clients._seconds, timer_checks)


def _measurements(stream, monitor, students, seconds, timer_checks):
    count = 2 * students
    assert len(monitor.lags) == count and len(monitor.reads) == count + sum(monitor.pauses.values())
    metrics = stream.record("WEB_CLASS_METRICS")
    assert metrics["submissions"] == metrics["portal_results"] == count and metrics["previous_verified"] == students
    assert metrics["verified_exports"] == 2 and metrics["verified_logouts"] == students
    return dict(metrics=metrics, restore=stream.record("WEB_RESTORE_METRICS"),
                guidance=stream.record("WEB_GUIDANCE_METRICS"),
                portal_reads=dict(states=dict(monitor.states), requests=len(monitor.reads),
                                  read_seconds=seconds(monitor.reads)),
                waves={name: dict(**wave, **stream.record("WEB_CLASS_TIMING " + name))
                       for name, wave in zip(("first", "final"), monitor.waves, strict=True)},
                refresh=dict(timer_checks=timer_checks, samples=count, pauses=dict(monitor.pauses),
                             pauses_after_minute=dict(monitor.after_minute),
                             published_after_minute=len(monitor.late_lags),
                             publication_to_visible_seconds=seconds(monitor.lags),
                             late_publication_to_visible_seconds=seconds(monitor.late_lags) if monitor.late_lags else None))


def run(args, work):
    if not (_guest() and args.students == 40 and args.edition in ("standard", "google")
            and args.media.is_dir() and args.media.resolve(strict=True) == args.media
            and work.parent == Path("/tmp") and work.name.startswith("ag-setup-")
            and work.resolve(strict=True) == work and not any(work.iterdir()) and not work.is_relative_to(args.media)):
        raise ValueError("Use the dedicated Ubuntu VM and a new private directory")
    start = time.monotonic()
    archive = _server(args.media, args.edition)
    _pin_client(archive, work)
    import check_capacity_release as capacity

    capacity.set_up_modules()
    assert capacity.install.host() == TARGET
    source, pin, cache = _prepare(capacity, args, work, archive)
    measurements = _trial(capacity, args, work, source, cache)
    return dict(release=current.VERSION, edition=args.edition, target=TARGET, students=args.students, workers=4,
                client_wheel_sha256=current.WHEEL, update_sha256=current.DELIVERIES[current.UPDATE],
                archive_sha256=current.ARCHIVES[args.edition],
                server_sha256=PRIOR.DELIVERIES[f"Autograde-Server-{PRIOR.VERSION}-{args.edition}-{TARGET}.zip"],
                setup_sha256=None, compact_sha256=pin, page_sha256=None,
                synthetic=True, loopback=True, docker=True, https=True, clean_stop=True,
                production_approved=False, physical_seats=False, external_google_account_tested=False,
                elapsed_seconds=round(time.monotonic() - start, 1), **measurements)


def main():
    cli = ArgumentParser(allow_abbrev=False, description=__doc__)
    cli.add_argument("--media", type=Path, required=True)
    cli.add_argument("--edition", choices=("standard", "google"), required=True)
    cli.add_argument("--students", type=int, choices=(40,), required=True)
    cli.add_argument("--output", type=Path, required=True)
    args = cli.parse_args()
    if not (_guest() and args.media.is_dir() and args.media.resolve(strict=True) == args.media
            and args.output.parent.resolve(strict=True) == args.output.parent and not os.path.lexists(args.output)
            and not args.output.is_relative_to(args.media)):
        cli.error("Use the disposable Ubuntu ARM64 rehearsal guest and a fresh output path.")
    os.umask(0o077)
    from institution_guard import exclusive_rehearsal

    try:
        with (exclusive_rehearsal(), TemporaryDirectory(prefix="ag-setup-", dir="/tmp") as stage,
              redirect_stdout(sys.stderr)):
            report = run(args, Path(stage))
    except Exception as error:
        trace = [(Path(f.filename).name, f.lineno) for f in traceback.extract_tb(error.__traceback__)]
        print(json.dumps(dict(ok=False, error=type(error).__name__, locations=trace)), file=sys.stderr)
        return 1
    with args.output.open("x") as output:
        json.dump(report, output, sort_keys=True, allow_nan=False)
        output.write("\n")
    print(json.dumps(dict(ok=True, release=current.VERSION, edition=args.edition, students=args.students)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
