"""Exercise real offline installations on a prepared Apple Silicon Mac, without starting services.

Requires the local Docker Desktop socket and the reviewed Linux ARM64 grader
already present. No account creation, running containers, DNS or proxy changes.
"""
from argparse import ArgumentParser
from collections import Counter
from hashlib import file_digest, sha256
from io import BytesIO
import json
import os
from pathlib import Path
import platform
import pwd
import signal
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import monotonic

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE), str(ROOT)]
import check_installed_pack_mac as audit
from scripts.portal_installer.prepare import prepare, verified_server
from scripts.qa_files import _cli_path, _read

BUILD = ROOT / "scripts/build_portal_offline.py"
IMAGE = ("docker.io/library/autograde-kit-python-312-457e0286fc132c45"
         "@sha256:457e0286fc132c4531ea071629ae6959095aa4074f172cd271aedb6950714ae6")


def digest(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def invoke(args, env, root, *, reject=False, snippet=None):
    """Use an isolated process group so a timeout never leaves a build behind."""
    started = monotonic()
    cmd = [sys.executable, "-ISB", *args] if snippet is None else ["/bin/bash", "--noprofile", "--norc", "-c", snippet]
    with subprocess.Popen(cmd, cwd=root, env=env, start_new_session=True,
                          stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE) as child:
        try:
            output, _ = child.communicate(timeout=900)
        except BaseException:
            try:
                os.killpg(child.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            child.wait()
            raise
    assert not any(text in output for text in (os.fsencode(root), b"portal.invalid", b"api.invalid",
                                               os.fsencode(env["DOCKER_HOST"])))
    if reject:
        assert child.returncode > 0, "unexpectedly accepted invalid install request"
        return
    assert len(output.splitlines()) == 1, (args[1], child.returncode)
    record = json.loads(output)
    assert child.returncode == 0, (args[1], child.returncode, record.get("code"), record.get("stage"))
    return record, round(monotonic() - started, 2)


def exercise(media, edition, env, root, tool, *, pending=False):
    work = root / "work"
    work.mkdir(mode=0o700)
    env = dict(env, TMPDIR=str(work), HOME=str(work))
    room = root / edition
    assert not room.exists() and len(os.fsencode(room / "run/control.sock")) <= 100
    installer = media / ("Autograde-Portal-Review-" + audit.current.VERSION) / "candidate/portal"
    raw = _read(installer / ("Autograde-Portal-" + edition + ".zip"), 16 << 20)
    archive = sha256(raw).hexdigest()
    assert archive == audit.latest.INSTALLERS[edition, 2]
    files = verified_server(BytesIO(raw), edition, audit.latest.ARCHIVES[edition])
    prepared = prepare(files, root / "installer input").parent
    manifest = json.loads(files[audit.site.MANIFEST])
    assert audit.site._digest(manifest) == audit.current.MANIFESTS[edition]
    kit = prepared.parent / "Portal-Offline.pyz"
    summary, built = invoke([BUILD, "--media", media, "--edition", edition, "--target", audit.TARGET,
                             "--output", kit], env, root)
    assert digest(kit) == summary["sha256"] and archive == summary["installer_sha256"]
    assert summary["python"] == audit.EDITIONS[edition] and summary["npm"] == 68
    assert not list(work.iterdir())
    profile = prepared / "classroom.local"
    settings = json.loads(files["source/config/deployment/institution-macos.example.json"])
    settings.update(install_dir=str(room), runner_image=IMAGE, web_url="https://portal.invalid",
                    api_url="https://api.invalid", allowed_cidrs=["127.0.0.1/32"],
                    tls_certificate=str(root / "unused.pem"), tls_key=str(root / "unused.key"))
    if edition == "google":
        settings["google_client_enabled"] = True
    target = ["--prepared", prepared, "--profile", profile]
    audit.deploy.write_json(profile, dict(settings, runner_image="invalid"))
    invoke([kit, "install", *target], env, root, reject=True)
    assert not os.path.lexists(room) and not list(work.iterdir())
    audit.deploy.write_json(profile, settings)
    initial = audit.snapshot(prepared)

    # Use the same allowlisted shell text that Chrome rendered. A successful
    # check here tests the operator's actual default folder and profile layout.
    from check_portal_offline_guide import SCRIPT
    import re
    assert re.fullmatch(r"[a-f0-9]{64}", summary["sha256"])

    def run(action, status):
        if not pending:
            snippet = SCRIPT.replace("@CHECK@", "shasum -a 256").replace("@PIN@", summary["sha256"])
            command = action if action == "verify" else action + ' --prepared "$prepared"'
            snippet = snippet.replace("@ACTION@", command)
        else:
            snippet = None
        flags = ["--for-restore"] if pending and action == "install" else []
        result, duration = invoke([kit, action, *target, *flags], env, prepared.parent, snippet=snippet)
        assert result["ok"] is True and result["release"] == audit.current.VERSION
        assert result["edition"] == edition and result["target"] == audit.TARGET
        assert result["action"] == action and result["status"] == status
        assert result["temporary_removed"] is True and result["service_started"] is False
        assert result["production_approved"] is False
        assert result["restore_pending"] is (pending and action == "install")
        assert not list(work.iterdir())
        return duration

    if not pending:
        run("verify", "verified")
    checked = run("preflight", "checked")
    assert not os.path.lexists(room)
    installed = run("install", "installed")
    state = json.loads((room / "installation.json").read_bytes())
    assert state["status"] == ("restore-pending" if pending else "installed")
    assert state["source_manifest"] == manifest
    assert state["release_id"] == settings["installation_id"] + "-" + audit.current.MANIFESTS[edition][:16]
    assert json.loads((room / "deployment.json").read_bytes()) == audit.deploy.load_profile(profile)
    assert not list((room / "data").iterdir()) and all(p.is_dir() for p in (room / "run").rglob("*"))
    before = audit.snapshot(room)
    repeated = run("install", "already-installed")
    assert audit.snapshot(room) == before
    if pending:
        assert state["for_restore"] is True
        # The default profile location must resolve identically. A retry without
        # --for-restore cannot drop the block or initialize the database.
        result, _ = invoke([kit, "install", "--prepared", prepared], env, root)
        assert result["status"] == "already-installed" and result["restore_pending"] is True
        assert result["temporary_removed"] is True and not list(work.iterdir())
        assert audit.snapshot(room) == before and audit.snapshot(prepared) == initial
        profile = audit.deploy.load_profile(profile)
        try:
            audit.deploy.installed(profile)
        except ValueError as error:
            assert "restore_pending" in str(error)
        else:
            raise AssertionError("pending installation allowed ordinary operations")
        return dict(kit_sha256=summary["sha256"], installation_state=state["status"],
                    blocked_until_restore=True, repeated_install_unchanged=True,
                    retry_without_flag_preserves_block=True, temporary_cache_removed=True,
                    seconds=dict(preflight=checked, install=installed, repeat=repeated))
    # The installation inventory requires an ordinary, complete installation.
    # A restore operation must never convert this one into a restore target.
    invoke([kit, "install", *target, "--for-restore"], env, root, reject=True)
    assert audit.snapshot(room) == before and not list(work.iterdir())
    expected = audit.expected(room, edition)
    inventory, _ = audit.run(tool, room, env)
    rows = inventory["components"]
    observed = Counter((r["ecosystem"], r["name"], r["version"], r["status"]) for r in rows)
    assert observed == expected
    assert audit.snapshot(room) == before and audit.snapshot(prepared) == initial
    assert digest(kit) == summary["sha256"] and not list(work.iterdir())
    return dict(installer_sha256=archive, kit_sha256=summary["sha256"], kit_bytes=kit.stat().st_size,
                release_id=state["release_id"], intact_installation_entries=len(before),
                installation_state="installed", invalid_profile_refused=True, preflight_created_root=False,
                guide_commands=["verify", "preflight", "install", "install"],
                repeated_install_unchanged=True, conversion_to_restore_refused=True,
                inventory_code=inventory["code"], inventory_rows=len(rows), python_dependencies=summary["python"],
                npm_packed=summary["npm"], npm_installed=sum(1 for r in rows if r["ecosystem"] == "npm"
                                                          and r["status"] == "present"),
                temporary_cache_removed=True, seconds=dict(package=built, preflight=checked, install=installed,
                                                         repeat=repeated))


def check(media, only, pending):
    socket = Path(pwd.getpwuid(os.getuid()).pw_dir) / ".docker/run/docker.sock"
    assert socket.is_socket() and socket.resolve(strict=True) == socket and socket.stat().st_uid == os.getuid()
    audit.live.sources(media)  # Check Node/npm and the local Nginx binary against reviewed pins.
    python = Path(sys.executable).resolve(strict=True)
    assert (python.parent / "python3.12").samefile(python)
    env = dict(PATH=f"{python.parent}:{audit.live.NODE.parent}:{audit.live.NGINX.parent}:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin",
               LANG="en_US.UTF-8", DOCKER_HOST="unix://" + str(socket))
    folder = media / audit.kit.FOLDER
    original = audit.kit.build(media, folder, check=True)
    observations = {}
    for edition in ([only] if only else audit.EDITIONS):
        with TemporaryDirectory(dir="/private/tmp", prefix="ag-offline-") as tmp:
            root = Path(tmp).resolve(strict=True)
            observations[edition] = exercise(media, edition, env, root, folder / audit.kit.COMMAND,
                                             pending=pending)
        assert not os.path.lexists(tmp)
    assert original == audit.kit.build(media, folder, check=True)
    return dict(passed=True, target=audit.TARGET, release=audit.current.VERSION, editions=observations,
                installed_checker_sha256=original["entries"][audit.kit.COMMAND], temporary_removed=True,
                simulated_installation_state=False, synthetic=True, service_started=False,
                grader_executed=False, real_google_checked=False, production_approved=False)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--media", type=_cli_path, required=True)
    parser.add_argument("--only", choices=audit.EDITIONS)
    parser.add_argument("--restore-only", action="store_true")
    args = parser.parse_args()
    if not (__debug__ and sys.version_info[:2] == (3, 12) and sys.flags.isolated and sys.dont_write_bytecode
            and sys.platform == "darwin" and platform.machine() == "arm64" and os.getuid() == os.geteuid() != 0):
        parser.error("Use the prepared Apple Silicon Mac with Python 3.12 -IB as a regular user.")
    os.umask(0o077)
    for sig in (signal.SIGTERM, signal.SIGHUP):
        signal.signal(sig, signal.default_int_handler)
    print(json.dumps(check(args.media, args.only, args.restore_only), indent=2, sort_keys=True))
