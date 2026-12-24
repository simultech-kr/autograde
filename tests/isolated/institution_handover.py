"""Run one half of a synthetic recovery exercise on a disposable Ubuntu VM.

Use separate VMs. Only the handover directory travels between them. It contains
a synthetic administrator's MFA secret and must be destroyed after the test.
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import subprocess
import tarfile
import time
from types import SimpleNamespace

from classroom_https import _certificate, _ports
from recovered_python_class import read_handover, verify_recovered, write_handover
from test_python_institution_install import _course, _init_account, _proxy


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def run_trial(args):
    # Never aim the exercise at an existing server or use the host's certificates.
    if os.geteuid() == 0 or not __debug__:
        raise RuntimeError("Requires an unprivileged Ubuntu user with assertions enabled")
    os.umask(0o077)
    started = time.monotonic()
    if digest(args.kit) != args.sha256:
        raise ValueError("Installation archive checksum mismatch")
    stage = args.site.absolute()
    transfer = args.handover.absolute()
    recover = args.role == "recover"
    if (stage.resolve() != stage or transfer.resolve() != transfer or stage == transfer
            or stage in transfer.parents or transfer in stage.parents):
        raise ValueError("Choose two independent private directories")
    if recover:
        if not transfer.is_dir() or transfer.stat().st_mode & 0o077 or transfer.stat().st_uid != os.getuid():
            raise ValueError("A private synthetic handover is required")
        record = json.loads((transfer / "expected.json").read_bytes())
        if record["kit"] != args.sha256 or record["site"] != str(stage):
            raise ValueError("The same release and absolute installation path are required")
    else:
        transfer.mkdir(mode=0o700)
    stage.mkdir(mode=0o700)
    with tarfile.open(args.kit, "r:gz") as archive:
        if not all(entry.isfile() and entry.name.startswith("Autograde-Institution-Python/")
                   for entry in archive):
            raise ValueError("Unexpected release contents")
        archive.extractall(stage, filter="data")
    source = stage / "Autograde-Institution-Python/source"
    root = stage / "server"
    profile = stage / "trial.json"
    tls = _certificate(stage)
    ports = _ports(2)
    web, api = [SimpleNamespace(public_base_url=f"https://127.0.0.1:{p}", demo_tls_context=tls) for p in ports]
    env = dict(os.environ, SSL_CERT_FILE=str(stage / "ca.pem"), NEXT_TELEMETRY_DISABLED="1",
               PIP_DISABLE_PIP_VERSION_CHECK="1")
    for key in ("PYTHONPATH", "VIRTUAL_ENV", "PYTHONHOME"):
        env.pop(key, None)
    settings = json.loads((source / "config/deployment/institution-ubuntu.example.json").read_bytes())
    settings.update(install_dir=str(root), tls_certificate=str(stage / "leaf.pem"),
                    tls_key=str(stage / "leaf.key"), runner_image=args.image, web_url=web.public_base_url,
                    api_url=api.public_base_url, allowed_cidrs=["127.0.0.1/32"])
    profile.write_text(json.dumps(settings))
    cli = ["bash", source / "scripts/deploy/ubuntu.sh"]

    def run(*cmd, expect_failure=None):
        proc = subprocess.run([*cli, *cmd, "--profile", profile], env=env, cwd=source,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE if expect_failure else None,
                              timeout=550)
        if expect_failure:
            assert proc.returncode == 1 and expect_failure in json.loads(proc.stderr)["message"]
            return
        proc.check_returncode()
        reply = json.loads(proc.stdout.splitlines()[-1])
        assert reply["ok"]
        return reply["result"]

    assert not run("plan")["will_change"] and not root.exists()
    assert run("install")["status"] == "installed"
    assert run("install")["status"] == "already-installed"
    release = json.loads((root / "installation.json").read_bytes())["release_id"]
    print("Ubuntu installation verified", args.role, release, flush=True)
    # The generated configuration is used in its own prefix, with all test
    # listeners restricted to this VM. Never start the system Nginx service.
    conf = root / "config/nginx.conf"
    text = re.sub(r"^user [^\n]+;\n", "", conf.read_text(), flags=re.M)
    for port in ports:
        text = text.replace(f"listen {port} ssl;", f"listen 127.0.0.1:{port} ssl;")
    assert re.findall(r"^\s*listen\s+([^;]+);", text, flags=re.M) == [f"127.0.0.1:{p} ssl" for p in ports]
    conf.write_text(text)

    @contextmanager
    def service():
        try:
            assert all(run("start")["checks"].values())
            with _proxy(root, conf, env, web):
                report = run("check")
                assert all(all(report[k].values()) and len(report[k]) == 8 and report[k]["api_route"]
                           for k in ("internal", "https"))
                print("Readiness verified on 8 internal and 8 loopback TLS routes", flush=True)
                yield
        finally:
            assert not run("stop")["running"]

    ops = [root / ".venv/bin/python", "-I", "-m", "autograde.operations_cli"]
    def seat(command):
        name = stage / (command + ".json")
        try:
            label = ["--label", "연습 좌석"] if command == "register-seat" else []
            reply = subprocess.check_output([*ops, command, "--config", root / "pilot.csv",
                                             "--seat-id", "pc01", *label, "--output", name],
                                            cwd=root, env=env, timeout=30)
            assert json.loads(reply)["result"]["credential_written"]
        finally:
            name.unlink(missing_ok=True)

    if not recover:
        password = secrets.token_urlsafe(28)
        _init_account([*cli, "init-admin", "--profile", profile, "--username", "owner",
                       "--name", "시험 관리자"], env, password)
        with service():
            state = _course(source, root, env, web, api, password, args.image)
        if args.latest:
            seat("register-seat")
            old = run("backup", "--destination", transfer)
            Path(old["archive"]).rename(transfer / "before-rotation.tar.gz")
            seat("rotate-seat")
        snapshot = run("backup", "--destination", transfer)
        backup = Path(snapshot["archive"])
        assert backup.parent == transfer and digest(backup) == snapshot["sha256"]
        backup.rename(transfer / "backup.tar.gz")
        history = transfer / "history.json"
        saved = json.loads(subprocess.check_output([*ops, "export-closure-history", "--config",
                           root / "pilot.csv", "--output", history], cwd=root, env=env, timeout=60))["result"]
        assert saved["sha256"] == digest(history)
        write_handover(state, transfer / "synthetic.json")
        record = dict(kit=args.sha256, site=str(stage), release=release,
                      backup=snapshot["sha256"], history=saved["sha256"])
        if args.latest:
            record["before_rotation"] = old["sha256"]
            shutil.copytree(root / "data", transfer / "latest")
        (transfer / "expected.json").write_text(json.dumps(record))
        print("Source stopped, synthetic backup and closure history ready", flush=True)
    else:
        assert record["release"] == release
        compare = (["--compare-data-root", transfer / "latest"] if args.latest else
                   ["--closure-history", transfer / "history.json", "--closure-sha256", record["history"]])
        restore = ["restore", "--archive", transfer / "backup.tar.gz", *compare]
        original = (root / "pilot.csv").read_bytes()
        bad = ("0" if record["backup"][0] != "0" else "1") + record["backup"][1:]
        run(*restore, "--sha256", bad, expect_failure="backup_digest_mismatch")
        if args.latest:
            run("restore", "--archive", transfer / "before-rotation.tar.gz", "--sha256", record["before_rotation"],
                *compare, expect_failure="seat_authority_mismatch")
            print("Verified rejection of backup predating seat token rotation", flush=True)
        else:
            rehearsal = json.loads(subprocess.check_output(
                [*ops, "rehearse-restore", transfer / "backup.tar.gz", "--sha256", record["backup"], *compare],
                env=env, cwd=root, timeout=120))["result"]
            assert rehearsal["access_review_required"] and not rehearsal["access_review_confirmed"]
            assert rehearsal["offline_checks_passed"] and rehearsal["checks"]["closure_history_compared"]
            run(*restore, "--sha256", record["backup"], expect_failure="access_review_required")
            run(*restore, "--sha256", record["backup"], "--confirm-access-review", "different",
                expect_failure="access_review_mismatch")
            # Synthetic fixture only. A school operator must first consult current external records.
            restore.extend(["--confirm-access-review", rehearsal["snapshot_id"]])
            print("Missing and mismatched manual access attestations rejected", flush=True)
        assert not any((root / "data").iterdir()) and original == (root / "pilot.csv").read_bytes()
        recovered = run(*restore, "--sha256", record["backup"])
        assert recovered["restored"] and not recovered["started"] and recovered["restored_course_count"] == 1
        assert recovered["checks"]["seat_history_compared"] is args.latest
        assert recovered["access_review_required"] is not args.latest
        if not args.latest:
            assert recovered["access_review_confirmed"] and recovered["snapshot_id"] == rehearsal["snapshot_id"]
        assert not run("status")["running"]
        run(*restore, "--sha256", record["backup"], expect_failure="새 서버")
        print("Restore verified, bad checksum and second activation denied", flush=True)
        with service():
            verify_recovered(read_handover(transfer / "synthetic.json"), web, api)
        assert not (transfer / "synthetic.json").exists()

    print(json.dumps(dict(synthetic=True, role=args.role, sha256=args.sha256, release=release,
                          latest=args.latest, elapsed_seconds=round(time.monotonic() - started, 2), stopped=True)), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("role", choices=("source", "recover"))
    for option in ("kit", "site", "handover"):
        parser.add_argument("--" + option, type=Path, required=True)
    parser.add_argument("--sha256", required=True)
    parser.add_argument("--image", required=True)
    parser.add_argument("--latest", action="store_true", help="Use the latest stopped data copy and test seat rotation")
    run_trial(parser.parse_args())
