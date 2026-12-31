"""Mac first installation from a disposable signed delivery. No account or service creation."""
from argparse import ArgumentParser
import json
import os
from pathlib import Path
import pwd
import signal
import stat
import subprocess
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE), str(ROOT)]
import check_deadlines_offline as previous
import check_offline_order as reference
import check_portal_offline_mac as observation
from check_classroom55_receipt_cli import sign
from scripts import build_service_order as order
from scripts.build_web_maintenance import replace_once
from scripts.maintenance import qa_run
from scripts.qa_files import _cli_path, _read

TARGET = "macos-arm64"
PYTHON = [sys.executable, "-ISB"]


def guides():
    driver = order._private(previous, "e5ff052f82dcd8024c5ca2b424b18a10e996cb8dac98d9ae38af2ddb08c9e768")
    driver.order = order
    return driver.guides()


def signed(media, edition, root):
    check = order._private(reference, "90e3d7156643fd4fd97f80af02294b575452ad63b28f73c85f57dffe2e648e0a")
    check.supplier, check.OFFLINE = order, order.offline
    guest = _read(HERE / "offline_order_guest.py", 64 << 10)
    assert order.digest(guest) == "1f1e15ace20f015b7c482a3303c625c34a7366065be8f5b02377b901c776d256"
    guest = replace_once(guest.decode(), '501 if edition == "standard" else 502',
                         repr(order.intake.COUNTS) + '[edition]')
    desk = media / order.FOLDER
    tools = order.handout(media)
    order.original.compare(desk, tools)
    base = _read(media / order.original.FOLDER / "delivery.json", 1 << 20)
    pin, _ = sign(root, {"server": base, "offline": tools["offline.json"]})
    tool = root / "tool" / order.TOOL
    tool.parent.mkdir(mode=0o700)
    tool.write_bytes(tools[order.TOOL])
    (root / "trial.py").write_text(guest)
    (root / "test.pin").write_text(pin)
    args = [*PYTHON, order.__file__, "issue", "--media", media, "--desk", desk,
            "--signature", root / "server.sig", "--offline-signature", root / "offline.sig",
            "--public-key", root / "trial.pub", "--fingerprint", pin, "--target", TARGET,
            "--expect", edition, "--output", root / "order"]
    issued = json.loads(subprocess.check_output(args, stdin=subprocess.DEVNULL, timeout=200))
    assert issued["ok"] and issued["orders_created"] == 1 and not issued["production_approved"]
    result = check.mac(root, edition)
    check.compare(result, edition, TARGET, tools, base)
    assert result["artifacts"] == issued["artifacts"]
    return result, tool, root / "새 설치 준비"


def prepare_build(root, ready, edition):
    before = observation.snapshot(ready)
    cache, prepared = ready / "Portal-Offline.pyz", ready / "Autograde-Institution-Python"
    row, code, _ = observation.run(root / "build", cache, "build-check", "--prepared", prepared)
    assert code == 0 and row["status"] == "built" and row["release"] == order.intake.RELEASE, row.get("code")
    assert row["ok"] and row["temporary_removed"] and not row["service_started"]
    assert row["sums_sha256"] == order.cache.SUMS[edition] and row["edition"] == edition
    assert observation.snapshot(ready) == before and len(bytes.fromhex(row["web_sha256"])) == 32
    installed = json.loads((root / "build/built.json").read_bytes())
    assert installed == {"python": {"present": order.cache.PYTHON[edition] + 1, "tool": 1},
                         "npm": {"present": 66, "optional_absent": 32}}, installed
    return dict(web_sha256=row["web_sha256"], network_allowed=False, observed=installed, prepared_unchanged=True)


def install(root, tool, ready, edition):
    import check_portal_offline_install as mac
    from check_portal_offline_guide import SCRIPT

    live = mac.audit.live
    assert all(path.resolve(strict=True) == path and mac.digest(path) == pin for path, pin in live.TOOLS.items())
    socket = Path(pwd.getpwuid(os.getuid()).pw_dir) / ".docker/run/docker.sock"
    assert socket.is_socket() and socket.resolve(strict=True) == socket and socket.stat().st_uid == os.getuid()
    prefix = Path(sys.executable).resolve(strict=True).parent
    assert (prefix / "python3.12").samefile(sys.executable)
    temp = root / "temp"
    temp.mkdir(mode=0o700)
    env = dict(PATH=f"{prefix}:{live.NODE.parent}:{live.NGINX.parent}:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin",
               LANG="en_US.UTF-8", DOCKER_HOST="unix://" + str(socket), TMPDIR=str(temp), HOME=str(temp))
    room = root / "server"
    source = ready / "Autograde-Institution-Python"
    kit = ready / "Portal-Offline.pyz"
    profile = source / "classroom.local"
    settings = json.loads((source / "source/config/deployment/institution-macos.example.json").read_bytes())
    settings.update(install_dir=str(room), runner_image=mac.IMAGE, web_url="https://portal.invalid",
                    api_url="https://api.invalid", allowed_cidrs=["127.0.0.1/32"],
                    tls_certificate=str(root / "unused.pem"), tls_key=str(root / "unused.key"))
    if edition == "google":
        settings["google_client_enabled"] = True
    mac.audit.deploy.write_json(profile, dict(settings, runner_image="invalid"))
    mac.invoke([kit, "install", "--prepared", source], env, ready, reject=True)
    assert not os.path.lexists(room) and not list(temp.iterdir())
    mac.audit.deploy.write_json(profile, settings)
    initial = mac.audit.snapshot(ready)
    record = order.profiles()[edition + "-" + TARGET]
    snippet = SCRIPT.replace("@CHECK@", "shasum -a 256").replace("@PIN@", record["sha256"])

    def run(action, status):
        command = action + ' --prepared "$prepared"'
        row, _ = mac.invoke([kit, action], env, ready, snippet=snippet.replace("@ACTION@", command))
        assert row["status"] == status and row["edition"] == edition and row["release"] == order.intake.RELEASE
        assert row["ok"] and row["temporary_removed"] and not any(row[key] for key in
            ("production_approved", "redistribution_approved", "service_started", "restore_pending"))
        assert row["sums_sha256"] == record["sums_sha256"] and not list(temp.iterdir())

    run("preflight", "checked")
    assert not os.path.lexists(room)
    run("install", "installed")
    state = json.loads((room / "installation.json").read_bytes())
    assert state["status"] == "installed" and not list((room / "data").iterdir())
    assert mac.audit.site._digest(state["source_manifest"]) == order.cache.lab.MANIFESTS[edition]
    assert json.loads((room / "deployment.json").read_bytes()) == mac.audit.deploy.load_profile(profile)
    before = mac.audit.snapshot(room)
    args = [*PYTHON, tool, "inspect", "--source", source / "source", "--profile", profile, "--release",
            order.intake.RELEASE, "--expect", edition, "--json"]
    invocation = subprocess.run(args, cwd=ready, env=env, capture_output=True, timeout=60)
    inspection = json.loads(invocation.stdout)
    assert invocation.returncode == 1 and inspection["code"] == "installed" and not inspection["modified"]
    assert not inspection["started"] and not invocation.stderr and mac.audit.snapshot(room) == before
    run("install", "already-installed")
    mac.invoke([kit, "install", "--prepared", source, "--for-restore"], env, ready, reject=True)
    assert mac.audit.snapshot(room) == before and mac.audit.snapshot(ready) == initial and not list(temp.iterdir())
    return dict(invalid_profile_refused=True, preflight_created_root=False, status=state["status"],
                inspection=inspection["code"], repeat_unchanged=True, installed_entries=len(before),
                convert_to_restore_refused=True, prepared_unchanged=True, install_cache_removed=True)


def trial(media, edition, output):
    assert order.offline.local_target() == TARGET and all(observation.digest(p) == v for p, v in observation.TOOLS.items())
    assert output.parent == Path("/private/tmp") and output.name.startswith("ag-direct-") and len(output.name) < 32
    assert not any(os.getenv(k) for k in ("DOCKER_HOST", "DOCKER_CONTEXT", "DOCKER_CONFIG"))
    with qa_run.attempt(output, media) as (work, report):
        receipt, tool, ready = signed(media, edition, work)
        build = prepare_build(work, ready, edition)
        installation = install(work, tool, ready, edition)
        size = sum(s.st_size for p in work.rglob("*") if stat.S_ISREG((s := p.lstat()).st_mode))
        report.update(passed=True, release=order.intake.RELEASE, edition=edition, target=TARGET,
                      receipt=receipt, build=build, installation=installation, scratch_bytes=size,
                      synthetic_signer=True, installed=True, service_started=False, grader_executed=False,
                      real_google_checked=False, production_approved=False, redistribution_approved=False)
    assert not work.exists()
    return json.loads((output / "summary.json").read_bytes())


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--media", type=_cli_path, required=True)
    cli.add_argument("--edition", choices=order.intake.EDITIONS)
    cli.add_argument("--output", type=_cli_path)
    args = cli.parse_args()
    if not (__debug__ and sys.flags.isolated and sys.dont_write_bytecode and sys.version_info[:2] == (3, 12)
            and os.getuid() == os.geteuid() != 0 and bool(args.output) == bool(args.edition)):
        cli.error("Use Python 3.12 -IB as a regular user and pair --output with --edition.")
    os.umask(0o077)
    for name in (signal.SIGTERM, signal.SIGHUP):
        signal.signal(name, signal.default_int_handler)
    order.publish(args.media, args.media / order.FOLDER, verify=True)
    result = trial(args.media, args.edition, args.output) if args.edition else guides()
    print(json.dumps(result, sort_keys=True, indent=2))
