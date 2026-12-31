"""School handover trial. Synthetic order, empty installation, real accounts, grades and inspection."""
from argparse import ArgumentParser
from hashlib import sha256
import json
import os
from pathlib import Path
import platform
import pwd
import runpy
import secrets
import subprocess
import sys
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE), str(HERE / "classroom_vm"), str(ROOT), str(ROOT / "src")]
import check_history_class as course
import check_portal_offline_install as offline
from check_classroom55_receipt_cli import sign
from scripts import build_offline_order as order, build_inspection_desk as inspector
from scripts.opening.entry import intake, offline_command
from scripts.qa_files import _read, _cli_path

kit, ops = course.kit, course.ops
VERSION = "3405e7cc80d5"
CDX = ROOT / "docs/testing/assets/grade194/mac.json"


def stage_tools(media, work):
    record = inspector.build(media, media / inspector.FOLDER, check=True)
    assert record["zip_sha256"] == "9364c04cd21b075ad9fd7a3f0ff37827a79e3b26557049fb6c096c4ec9b9a27e"
    bodies = intake(media)
    application = inspector.application(media)
    assert sha256(application).hexdigest() == record["inspector_sha256"]
    bodies["site/Inspect.pyz"] = application
    desk = work / "tools"
    for name, body in bodies.items():
        path = desk / name
        path.parent.mkdir(exist_ok=True, parents=True, mode=0o700)
        with path.open("xb") as stream:
            stream.write(body)
    sums = "".join(f"{sha256(body).hexdigest()}  {name}\n" for name, body in sorted(bodies.items())).encode()
    (desk / "SHA256SUMS").write_bytes(sums)
    return desk, sha256(sums).hexdigest(), {k: sha256(v).hexdigest() for k, v in bodies.items()}


def receive(media, edition, work, desk, checksum):
    delivery = work / "두 폴더"
    ready = work / "ready"
    catalog = media / order.FOLDER
    server = _read(media / order.original.FOLDER / "delivery.json", 1 << 20)
    supplement = _read(catalog / "offline.json", 1 << 20)
    assert order.digest(server) == order.original.CATALOG and order.digest(supplement) == order.CATALOG
    with TemporaryDirectory(dir=work) as staging:
        base = Path(staging)
        pin, _ = sign(base, {"server": server, "offline": supplement})
        issued = order.issue(media, catalog, expect=edition, target="macos-arm64", signature=base / "server.sig",
                             offline_signature=base / "offline.sig", public_key=base / "trial.pub",
                             fingerprint=pin, output=delivery)
        assert issued["signature_verified"] and issued["offline_signature_verified"]
    # Check-only must not print the public-key pin or accidentally prepare an installation.
    for answer in ("no", "yes"):
        run = subprocess.run(["/bin/bash", "--noprofile", "--norc", "-c", offline_command(edition, "mac")],
                             cwd=desk, capture_output=True, timeout=120, text=True,
                             input=f"{checksum}\n{delivery}\n{pin}\n{answer}\n{ready}\n")
        assert run.returncode == 0 and pin not in run.stdout and "두 목록" in run.stdout, ("receipt", run.returncode)
        assert ready.is_dir() == (answer == "yes")
    count = 503 if edition == "standard" else 504
    assert str(count) in run.stdout and sum(f.is_file() for f in ready.rglob("*")) == count
    assert (ready / "portal-offline.html").is_file()
    return ready, count


def install(app, ready):
    prepared = ready / "Autograde-Institution-Python"
    # Compare the two-catalog output to the original executable portal ZIP. Only run the former.
    original = app.source.parent
    assert course.lab._tree(prepared) == course.lab._tree(original)
    app.source = prepared / "source"
    app.profile = app.profile.rename(prepared / "classroom.local")
    app.entry = [sys.executable, "-B", app.source / "scripts/deploy/deploy.py"]
    docker = Path(pwd.getpwuid(os.getuid()).pw_dir) / ".docker/run/docker.sock"
    assert docker.resolve(strict=True) == docker and docker.is_socket() and docker.stat().st_uid == os.getuid()
    app.env.update(DOCKER_HOST="unix://" + str(docker))
    program = ready / "Portal-Offline.pyz"
    for step, expected in (("verify", "verified"), ("preflight", "checked"), ("install", "installed"),
                           ("install", "already-installed")):
        cmd = [program, step] if step == "verify" else [program, step, "--prepared", prepared]
        report, _ = offline.invoke(cmd, app.env, ready)
        assert report["ok"] and report["release"] == VERSION and report["edition"] == app.log["operator_zip"]
        assert report["temporary_removed"] and not report["service_started"] and not report["production_approved"]
        assert report["status"] == expected and not report["restore_pending"]
        print(step, expected, flush=True)
    kit._check_release(app.root, app.source, app.release, app.env)
    assert app.invoke("setup-status")["first_admin"] == "create"
    assert not app.invoke("status")["running"]
    app.log.update(offline_verified=True, offline_installed=True, repeated_install=True, setup_create=True)


def probe(app, inspector_path, stage):
    ticket = secrets.token_hex(16)
    dest = app.stage / ("report-" + stage)
    flags = ["--expect", app.log["operator_zip"], "--ticket", ticket, "--root", app.root, "--save", dest]
    if stage != "installed":
        flags.append("--online")
    process = subprocess.run([sys.executable, "-ISB", inspector_path, *flags], cwd=inspector_path.parent,
                             env=app.env, stdin=subprocess.DEVNULL, capture_output=True, timeout=470)
    data = json.loads(process.stdout)
    assert not process.stderr and data["ticket"] == ticket and not data["production_approved"]
    assert _read(dest / "report.json", 4096) == process.stdout
    assert data["installation"] == "verified" and data["packages"] == "verified", (
        stage, data["installation"], data["packages"])
    baseline = json.loads(CDX.read_bytes())["cyclonedx"]["document_sha256"]
    digest = sha256(_read(dest / "installed.cdx.json", 2 << 20)).hexdigest()
    assert digest == baseline[app.log["operator_zip"] + ".cdx.json"]
    check = {k: data[k] for k in ("ok", "routes", "portal", "internal", "https", "present", "target")}
    print(stage, check, flush=True)
    app.log.setdefault("inspection", {})[stage] = check
    if stage == "stopped":
        assert process.returncode == 1 and not data["ok"] and data["routes"] == "failed"
        assert len(data["internal"]) == len(data["https"]) == 8
    else:
        assert process.returncode == 0 and data["ok"]
        assert data["routes"] == ("not_checked" if stage == "installed" else "passed")
    return data


def exercise(app, desk, media, checksum):
    demo = runpy.run_path(str(ROOT / "scripts/demo_python_class.py"))
    ready, n = receive(media, app.log["operator_zip"], app.stage, desk, checksum)
    app.log.update(temporary_signer=True, prepared_files=n, checked_both_signatures=True, declined_before_prepare=True)
    print("signed inputs and prepared files", n, flush=True)
    install(app, ready)
    tool = desk / "site/Inspect.pyz"
    probe(app, tool, "installed")
    owner, teacher_password = secrets.token_urlsafe(26), secrets.token_urlsafe(26)
    app.accounts(owner, teacher_password)
    assert app.invoke("setup-status")["first_admin"] == "ready"
    with app.serving():
        assert app.invoke("setup-status")["first_admin"] == "service-active"
        probe(app, tool, "started")
        admin, teacher, base, key = ops.lesson._section(app, demo, owner, teacher_password)
        ops.lesson._check(app, demo, admin, teacher, base)
        ops._history(app, admin, teacher, 1)
        print("MFA and live readiness verified", flush=True)
        app.log.update(ops.progress.check(app, demo, admin, teacher, base, key))
        print("grades and report revisions verified", flush=True)
        # Retain only public status categories. No diagnostics, user identifiers or HTML.
        diagnostic = admin.request(ops.BOARD + "/diagnostics.json")
        assert diagnostic["installation"]["fingerprint"] == app.release.rsplit("-", 1)[1]
        assert diagnostic["readiness"]["checking"] is False
        app.log["checks"] = {c["id"]: c["state"] for c in diagnostic["readiness"]["checks"]}
        app.log["readiness_fields"] = sorted(diagnostic["readiness"])
        js = _read(ROOT / "scripts/opening/readiness.js", 32768)
        pin = app.release.rsplit("-", 1)[1]
        assert len(pin) == 16 and pin.isalnum()
        action = ("\nconst r=readReadiness(require('fs').readFileSync(0, 'utf8'), '" + pin +
                  "',Date.now());console.log(JSON.stringify(r));")
        result = subprocess.run(["node", "-e", js.decode() + action], input=json.dumps(diagnostic).encode(),
                                env=app.env, cwd=app.stage, capture_output=True, timeout=10)
        assert result.returncode == 0, ("diagnostic", app.log["checks"], app.log["readiness_fields"])
        verdict = json.loads(result.stdout)
        assert not verdict["passed"] and verdict["state"] == "warning", verdict["state"]
        assert {r["key"]: r["state"] for r in verdict["items"]} == app.log["checks"]
        app.log.update(operator_warning_visible=True, reader_sha256=sha256(js).hexdigest())
        probe(app, tool, "after_class")
    probe(app, tool, "stopped")
    app.backup(0, receipts=2)
    app.log.update(backup_receipts=2, stopped=True, setup_ready=True, setup_active=True)


def run(args):
    if not (__debug__ and sys.platform == "darwin" and platform.machine() == "arm64"
            and os.getuid() == os.geteuid() != 0 and sys.version_info[:2] == (3, 12)):
        raise ValueError("Dedicated Apple Silicon test host and ordinary account required.")
    with course.lab._lab(args), course.lab._interruptible():
        assert not os.path.lexists(args.output)
        stamp = course._stamp(args)
        assert args.image == offline.IMAGE
        course.RunnerImageAvailabilityChecker().check(course.normalize_runner_image(args.image))
        with kit.exclusive_rehearsal(), kit.qa_run.attempt(args.output, args.media, mac_grading=True) as (work, log):
            app = kit.Installation(work, args, log)
            assert log["source_commit"].startswith(VERSION) and log["google_available"] == (args.operator == "google")
            desk, checksum, tools = stage_tools(args.media, work)
            exercise(app, desk, args.media, checksum)
            kit.check_ports()
            assert stamp == course._stamp(args) and log["latest"] == 60 and log["previous_best"] == 100
            assert log["inspection"]["started"] == log["inspection"]["after_class"]
            log.update(passed=True, synthetic=True, real_portal=True, real_local_grading=True, production_approved=False,
                       external_provider=False, tools=tools, bytes=ops.lesson._size(work), release=VERSION,
                       entry_sha256=sha256(_read(ROOT / "scripts/opening/entry.py", 8192)).hexdigest(),
                       trial_sha256=sha256(_read(Path(__file__).resolve(), 65536)).hexdigest())
    print("verified and stopped", args.operator, flush=True)


if __name__ == "__main__":
    cli = ArgumentParser(allow_abbrev=False)
    cli.add_argument("--media", type=_cli_path, required=True)
    cli.add_argument("--operator", choices=("standard", "google"), required=True)
    cli.add_argument("--offline", type=_cli_path, required=True)
    cli.add_argument("--output", type=_cli_path, required=True)
    os.umask(0o077)
    run(cli.parse_args())
