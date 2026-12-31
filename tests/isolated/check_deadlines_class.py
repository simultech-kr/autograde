"""Receive the signed school kit and run a Python class against that copy, on loopback only."""
from argparse import ArgumentParser
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import platform
import subprocess
import sys
from unittest.mock import patch
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[1]), str(HERE.parents[1] / "src")]
import check_deadlines_school as matrix
from scripts.qa_files import _cli_path, _read

package = matrix.package
CDX = "f36a9d291c60220abcd6da5637da10505162d2bb91543424feeb78f1d2780320"


def handoff(media, folder):
    """Use a second interpreter with -ISB for the isolated OpenSSH supplier."""
    assert sys.flags.no_site and sys.flags.isolated and __debug__
    reference = package.build(media, media / package.ZIP, check=True)
    issuer = matrix._private(matrix.ledger_supplier, "b2cbc63b730327bfb0f19d147e3b6aa816ef688c6eb38dbe69aab2a35611ef8e")
    issuer.kit, issuer.order = package.kit, package.order
    issuer.receipt, issuer.main = package.receipt, matrix.registry
    tool = folder / "tool" / package.TOOL
    tool.parent.mkdir(mode=0o700, parents=True)
    raw = _read(media / package.ZIP, 1 << 20)
    assert sha256(raw).hexdigest() == reference["zip_sha256"]
    with ZipFile(BytesIO(raw)) as archive:
        for name in (package.TOOL, "START.html", "SHA256SUMS"):
            (tool.parent / name).write_bytes(archive.read("tool/" + name))
    assert package.digest(tool.read_bytes()) == reference["tool_sha256"]

    def intake(*answers):
        result = subprocess.run([sys.executable, "-ISB", tool], input="".join(s + "\n" for s in answers),
                                text=True, cwd=folder, capture_output=True, timeout=240)
        assert result.returncode == 0 and not result.stderr
        assert all(s not in result.stdout for s in (*credentials[1:], str(folder)))
        return result.stdout

    request = folder / "checks/request-000001"
    with issuer.issue(media, folder, "standard", "macos-arm64") as signer:
        credentials = ("standard", signer.institution, signer.order_id, signer.fingerprint)
        assert "request.json" in intake(*credentials) and not (request / "verified").exists()
        answer, signature = signer.proof(_read(request / "request.json", 4096), "active")
        (request / "response.json").write_bytes(answer)
        (request / "response.json.sig").write_bytes(signature)
    assert "verified/classroom/START.html" in intake("yes")
    assert json.loads(_read(request / "verified/status.json", 4096)) == json.loads(answer)
    prepared = request / "verified/classroom"
    receipt = json.loads(_read(prepared / "receipt.json", 4096))
    assert receipt["verified_files"] == 11 and receipt["prepared_server_files"] == 505
    assert receipt["verified_signatures"] == 3 and receipt["recipient_matched"]
    assert receipt["receiver_sha256"] == reference["tool_sha256"]
    assert receipt["release"] == package.VERSION and not receipt["installed"]


if __name__ == "__main__" and sys.flags.no_site:
    assert len(sys.argv) == 4 and sys.argv[1] == "--handoff"
    os.umask(0o077)
    handoff(_cli_path(sys.argv[2]), _cli_path(sys.argv[3]))
    sys.exit(0)


import check_dispatch_class as prior
import check_installed_deadlines as due
kit, live, course, progress = prior.kit, prior.live, prior.course, prior.ops.progress


def receive(app, media, reference):
    folder = app.stage / "school"
    subprocess.run([sys.executable, "-ISB", Path(__file__).resolve(), "--handoff", media, folder],
                   check=True, timeout=540)
    prepared = folder / "checks/request-000001/verified/classroom"
    receipt = json.loads(_read(prepared / "receipt.json", 4096))
    assert receipt["runner_image"] == app.log["image"]
    grader = prepared / package.receipt.grader("macos-arm64")
    result = json.loads(subprocess.check_output([sys.executable, "-ISB", grader, "--check", "--json"],
                                                cwd=prepared, timeout=120))
    assert result["status"] == "reused" and result["probe"] == "ok" and result["runner_image"] == receipt["runner_image"]
    app.log.update(signed_files=11, verified_signatures=4, recipient_matched=True, prepared_files=505,
                   tool_sha256=receipt["receiver_sha256"], zip_sha256=reference["zip_sha256"], grader_reused=True)
    print("school shipment verified", flush=True)
    return prepared


def exercise(app, prepared):
    # Adapt only the test driver. Use the received installer, portal, grader and inspector unmodified.
    baseline = app.stage / "cdx.json"
    baseline.write_text(json.dumps({"cyclonedx": {"document_sha256": {"standard.cdx.json": CDX}}}))
    students = progress.AUTHOR, progress.PEER
    attempts = {s: [] for s in students}
    common = datetime.now(timezone.utc).replace(second=0, microsecond=0) + timedelta(days=1)
    personal = common + timedelta(minutes=45)
    check, enroll = progress.check, kit.enroll_one
    tasks, pins = [], {}

    def lesson(instance, demo, admin, teacher, base, key):
        assert instance is app

        def register(driver, instructor, course_key, student):
            pins[student] = enroll(driver, instructor, course_key, student)
            return pins[student]

        def publish(*args):
            tasks.append(demo["publish"](*args, due_at=common.isoformat()))
            return tasks[0]

        def submit(client, task, store, source):
            assert tasks == [task]
            sid, result = demo["submit"](client, task, store, source)
            attempts[progress.AUTHOR].append((sid,))
            if len(attempts[progress.AUTHOR]) == 1:
                due._extend(demo, teacher, base, task, personal)
            return sid, result

        with patch.object(kit, "enroll_one", register):
            result = check(app, dict(demo, publish=publish, submit=submit), admin, teacher, base, key)
        assert set(pins) == set(students) and len(attempts[progress.AUTHOR]) == 2
        due._deadlines(demo, app, key, tasks[0], pins, common, personal)
        return result

    with patch.object(live.trial, "VERSION", package.VERSION), patch.object(live.trial, "CDX", baseline), \
            patch.object(progress, "check", lesson), patch.object(due, "STUDENTS", students):
        prior.exercise(app, prepared)
        assert due._database(app, 29, tasks[0], attempts, common, personal)
    app.log.update(schema=29, first_receipt_unchanged=True, extension_minutes=45, deadline_reason_private=True,
                   portal_and_ide_api_deadlines=True, peer_unchanged=True, cdx_sha256=CDX)


def run(args):
    if not (__debug__ and sys.platform == "darwin" and platform.machine() == "arm64"
            and os.getuid() == os.geteuid() != 0 and sys.version_info[:2] == (3, 12)):
        raise ValueError("Dedicated Apple Silicon test host and ordinary account required.")
    with course.lab._lab(args), course.lab._interruptible():
        assert not os.path.lexists(args.output)
        archive = args.media / package.ZIP
        reference = package.build(args.media, archive, check=True)
        catalog = package.order.intake
        args.archive = args.media / catalog.PORTAL / catalog.server(args.operator)
        args.sha256 = package.order.original.INSTALLERS[args.operator, 2]
        assert sha256(_read(args.archive, 16 << 20)).hexdigest() == args.sha256
        args.image = live.trial.offline.IMAGE
        assert args.image == package.kit.school_grader.IMAGES["arm64"]
        course.RunnerImageAvailabilityChecker().check(course.normalize_runner_image(args.image))
        with kit.exclusive_rehearsal(), kit.qa_run.attempt(args.output, args.media, mac_grading=True) as (work, log):
            with patch.object(kit, "_certificate", live._trial_tls):
                app = kit.Installation(work, args, log)
            assert log["source_commit"].startswith(package.VERSION) and not log["google_available"]
            prepared = receive(app, args.media, reference)
            exercise(app, prepared)
            assert reference == package.build(args.media, archive, check=True)
            log.update(passed=True, synthetic=True, real_portal=True, real_local_grading=True, production_approved=False,
                       external_provider=False, bytes=prior.ops.lesson._size(work), release=package.VERSION,
                       trial_sha256=sha256(_read(Path(__file__).resolve(), 65536)).hexdigest())
    print("verified and stopped", flush=True)


if __name__ == "__main__":
    cli = ArgumentParser(allow_abbrev=False)
    cli.add_argument("--media", type=_cli_path, required=True)
    cli.add_argument("--offline", type=_cli_path, required=True)
    cli.add_argument("--output", type=_cli_path, required=True)
    cli.set_defaults(operator="standard")
    os.umask(0o077)
    run(cli.parse_args())
