"""Mac school shipment to loopback seats and grading. Never approve a physical inspection."""
from argparse import ArgumentParser
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import platform
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[1]), str(HERE.parents[1] / "src")]
import check_deadlines_school as matrix
from scripts import build_deadlines_lab as lab
from scripts.qa_files import _cli_path, _read

package = matrix.package
ARCHIVE = "Autograde-School-Lab-" + package.VERSION + ".zip"
PREVIOUS = "017f5817a4876ee838a24ed01e04cb386ede90bfbc74aae3cfef38b448875c71"


def handoff(media, folder):
    """The signed order and intake must use the receiver actually carried inside the lab archive."""
    assert sys.flags.no_site and sys.flags.isolated and __debug__
    reference = lab.build(media, media / ARCHIVE, check=True)
    issuer = matrix._private(matrix.ledger_supplier, "b2cbc63b730327bfb0f19d147e3b6aa816ef688c6eb38dbe69aab2a35611ef8e")
    issuer.kit, issuer.order = package.kit, package.order
    issuer.receipt, issuer.main = package.receipt, matrix.registry
    tool = folder / "tool" / package.TOOL
    folder.mkdir(mode=0o700)
    (tool.parent / "lab").mkdir(mode=0o700, parents=True)
    raw = _read(media / ARCHIVE, 1 << 20)
    assert sha256(raw).hexdigest() == reference["zip_sha256"]
    names = ("School-Intake.pyz", "START.html", "SHA256SUMS", "lab/START.html", "lab/Lab.pyz", "lab/Seat.pyz")
    with ZipFile(BytesIO(raw)) as archive:
        assert sorted(archive.namelist()) == sorted("tool/" + name for name in names)
        for name in names:
            (tool.parent / name).write_bytes(archive.read("tool/" + name))
    checks = (tool.parent / "SHA256SUMS").read_text().splitlines()
    expected = [package.digest((tool.parent / n).read_bytes()) + "  " + n for n in names if n != "SHA256SUMS"]
    assert sorted(checks) == sorted(expected)
    assert package.digest(tool.read_bytes()) == reference["intake_sha256"] == package.PIN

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
    receipt = json.loads(_read(request / "verified/classroom/receipt.json", 4096))
    assert receipt["verified_files"] == 11 and receipt["prepared_server_files"] == 505
    assert receipt["verified_signatures"] == 3 and receipt["recipient_matched"]
    assert receipt["receiver_sha256"] == reference["intake_sha256"]
    assert receipt["release"] == package.VERSION and not receipt["installed"]



def check_kit(media):
    # Packaging and signature tooling require -ISB. The installed class and Chrome need site-packages.
    return json.loads(subprocess.check_output(
        [sys.executable, "-ISB", HERE.parents[1] / "scripts/build_deadlines_lab.py", "--media", media, "--check"],
        stdin=subprocess.DEVNULL, timeout=120))


def verify_record(media, path):
    """Check a public proof without starting any service, importing Playwright or reissuing a shipment."""
    pins = lab.build(media, media / ARCHIVE, check=True)
    old = _read(HERE.parents[1] / "docs/testing/assets/grade212/class.json", 8192)
    assert sha256(old).hexdigest() == "4e5c076c3b6bccc7c5189a02e9309d174e5e4a8cf69201ac3e1da42883336a5f"
    data = _read(path, 8192)
    row = json.loads(data)
    assert data == package.receipt.encode(row)
    # All the earlier live classroom outcomes must still hold. Compare canonical
    # JSON bytes so strings or loose truthy values cannot stand in for booleans.
    expected = json.loads(old)
    assert expected["trial_sha256"] == PREVIOUS == sha256(_read(HERE / "check_deadlines_class.py", 65536)).hexdigest()
    assert pins["intake_sha256"] == expected["tool_sha256"] and pins["release"] == expected["release"]
    assert type(row["bytes"]) is int and row["bytes"] > 0 and re.fullmatch(r"[0-9]+(?:\.[0-9]+){3}", row["chrome"])
    expected.update(bytes=row["bytes"], chrome=row["chrome"], lesson_sha256=PREVIOUS,
                    lab_sha256=pins["lab_sha256"], seat_sha256=pins["seat_sha256"], zip_sha256=pins["zip_sha256"],
                    trial_sha256=sha256(_read(Path(__file__).resolve(), 65536)).hexdigest())
    if row.get("scratch_removed") is True:
        del expected["retained_empty_directories"]
        expected["scratch_removed"] = True
    else:
        count = row["retained_empty_directories"]
        assert type(count) is int and 1 <= count <= 4
        expected["retained_empty_directories"] = count
    checks = dict.fromkeys(expected["routes"][-1]["https"], "ok")
    assert len(checks) == 8
    expected["lab"] = dict(verified_order=True, seats={"A": checks, "B": checks}, different_runs=True,
                           seat_folders_removed=True, tls_rejection_and_recovery=True, server_routes_verified=True,
                           same_room=True, real_diagnostic=True, unapproved_export_blocked=True, physical_seats=False,
                           manual_checks=0, approval_exported=False, loopback_only=True, browser_network_requests=0)
    assert package.receipt.encode(expected) == data
    return dict(verified_record=True, synthetic=True, release=row["release"], production_approved=False,
                zip_sha256=row["zip_sha256"], physical_seats=False, services_started=False)


if __name__ == "__main__" and "--verify" in sys.argv[1:]:
    parser = ArgumentParser(allow_abbrev=False)
    parser.add_argument("--media", required=True, type=_cli_path)
    parser.add_argument("--verify", required=True, type=_cli_path)
    inputs = parser.parse_args()
    if not (__debug__ and sys.flags.no_site and sys.flags.isolated):
        parser.error("Use Python 3.12 -ISB to verify a recorded trial.")
    print(json.dumps(verify_record(inputs.media, inputs.verify), sort_keys=True))
    sys.exit(0)


if __name__ == "__main__" and sys.flags.no_site:
    assert len(sys.argv) == 4 and sys.argv[1] == "--handoff"
    os.umask(0o077)
    handoff(_cli_path(sys.argv[2]), _cli_path(sys.argv[3]))
    sys.exit(0)


import check_deadlines_class as lesson
from playwright.sync_api import expect
from scripts.classroom_accept.seat import LABELS
kit, live, course = lesson.kit, lesson.live, lesson.course


def upload(page, field, source, *, good=True):
    area = page.locator("#" + field)
    area.locator("input[type=file]").set_input_files(source)
    expect(area.locator("p")).to_have_attribute("data-tone", "ok" if good else "bad")


def server(page, app, prepared, tools):
    page.goto((tools.parent / "START.html").as_uri())
    page.locator("a[href='lab/START.html']").click()
    assert page.url == (tools / "START.html").as_uri()
    for name in ("Lab", "Seat"):
        pin = sha256(_read(tools / (name + ".pyz"), 1 << 20)).hexdigest()
        assert page.locator("#" + name.lower() + "Pin").text_content() == pin
    upload(page, "statusIn", prepared.parent / "status.json")
    upload(page, "receiptIn", prepared / "receipt.json")
    page.locator("#prepare").click()
    expect(page.locator("#lesson")).to_be_visible()
    assert page.locator("#practice input").count() > 0
    expect(page.locator("#practice input:checked")).to_have_count(0)
    page.locator("#lessonNext").click()
    line = page.locator("#serverCmd code").text_content()
    match = re.fullmatch(r"python3\.12 -ISB Lab\.pyz --expect standard --target macos-arm64 "
                         r"--ticket ([a-f0-9]{32}) --save", line)
    assert match
    dest = app.stage / "seat-report"
    run = subprocess.run([sys.executable, *line.split()[1:]], cwd=tools, env=app.env, timeout=470,
                         input=f"{app.root}\n{dest}\n".encode(), capture_output=True)
    assert run.returncode == 0 and run.stdout == _read(dest / "report.json", 4096)
    report = json.loads(run.stdout)
    assert report["ok"] and report["ticket"] == match[1] and report["scope"] == "live"
    assert report["installation"] == report["packages"] == "verified" and report["routes"] == "passed"
    assert report["internal"] == report["https"] == [] and report["portal"] == "ok"
    assert report["target"] == "macos-arm64" and report["edition"] == "standard"
    assert not report["production_approved"] and report["release"] == package.VERSION
    assert sha256(_read(dest / "installed.cdx.json", 2 << 20)).hexdigest() == lesson.CDX
    request = _read(dest / "room.json", 4096)
    assert sha256(request).hexdigest() == report["room"]
    room = json.loads(request)
    assert all(room[k] == report[k] for k in ("ticket", "edition", "target", "release", "checked_at"))
    for role in ("web", "api"):
        url = room[role + "_url"]
        assert url == getattr(app, role).public_base_url and re.fullmatch(r"https://127\.0\.0\.1:[1-9]\d{0,4}", url)
        assert url not in run.stdout.decode()
    upload(page, "reportIn", dest / "report.json")
    page.locator("#goSeats").click()
    return request


def station(page, app, tools, request, seat, *, trusted):
    """Only Seat.pyz and room.json enter each seat. Supply the test CA only through this subprocess."""
    row_hash = sha256(request).hexdigest()
    line = page.locator("#cmd" + seat + " code").text_content()
    assert line == "python3.12 -ISB Seat.pyz " + seat + " --match " + row_hash
    with TemporaryDirectory(prefix="seat-" + seat + "-", dir=app.stage) as tmp:
        folder = Path(tmp)
        (folder / "room.json").write_bytes(request)
        (folder / "Seat.pyz").write_bytes(_read(tools / "Seat.pyz", 1 << 20))
        env = dict(PATH="/usr/bin:/bin", HOME=str(folder))
        if trusted:
            env["SSL_CERT_FILE"] = str(app.stage / "ca.pem")
        run = subprocess.run([sys.executable, *line.split()[1:]], cwd=folder, stdin=subprocess.DEVNULL, env=env,
                             timeout=130, capture_output=True)
        assert run.returncode == int(not trusted)
        row = json.loads(run.stdout)
        assert set(row) == {"schema", "run", "room", "seat", "checked_at", "os", "checks", "ok", "production_approved"}
        assert row["seat"] == seat and row["room"] == row_hash and row["os"] == "macos"
        assert row["schema"] == "autograde.seat-result.v1" and re.fullmatch(r"[a-f0-9]{32}", row["run"])
        assert row["ok"] is trusted and row["production_approved"] is False
        assert len(LABELS) == 8 and row["checks"] == dict.fromkeys(LABELS, "ok" if trusted else "tls")
        result = folder / ("seat-" + seat + "-" + row["run"] + ".json")
        assert _read(result, 4096) == run.stdout and not result.stat().st_mode & 0o077
        assert set(os.listdir(folder)) == {"Seat.pyz", "room.json", result.name}
        upload(page, "in" + seat, result, good=trusted)
    assert not folder.exists()
    return row


def exercise(app, prepared):
    verify = live.verify_live

    def connected(first, instance, demo, admin, teacher, base, ticket):
        assert app is instance
        errors = []
        tools = app.stage / "school/tool/lab"
        page = first.context.browser.new_page(offline=True, service_workers="block", locale="ko-KR")
        page.set_default_timeout(7500)
        page.on("pageerror", lambda _: errors.append("script"))
        page.on("request", lambda r: errors.append("network") if r.url.startswith(("http:", "https:")) else None)
        page.on("download", lambda _: errors.append("download"))
        request = server(page, app, prepared, tools)
        a = station(page, app, tools, request, "A", trusted=True)
        bad = station(page, app, tools, request, "B", trusted=False)
        expect(page.locator("#goReview")).to_be_disabled()
        expect(page.locator("#inB p")).to_contain_text("인증서")
        b = station(page, app, tools, request, "B", trusted=True)
        assert len({a["run"], b["run"], bad["run"]}) == 3
        print("both loopback seats verified, TLS failure and recovery confirmed", flush=True)
        page.locator("#goReview").click()
        expect(page.locator("#download")).to_be_disabled()
        page.locator("#begin").click()
        verify(first, app, demo, admin, teacher, base, ticket)
        diagnostic = admin.request(lesson.prior.ops.BOARD + "/diagnostics.json")
        upload(page, "opsIn", dict(name="operations.json", mimeType="application/json",
                                   buffer=json.dumps(diagnostic, ensure_ascii=False).encode()))
        expect(page.locator("#opsIn p")).to_contain_text("7/7")
        expect(page.locator("input[type=checkbox]:checked")).to_have_count(0)
        expect(page.locator("#download")).to_be_disabled()
        assert not errors
        page.close()
        app.log["lab"] = dict(verified_order=True, seats={"A": a["checks"], "B": b["checks"]},
                              different_runs=True, seat_folders_removed=True, tls_rejection_and_recovery=True,
                              server_routes_verified=True, same_room=True, real_diagnostic=True, unapproved_export_blocked=True,
                              physical_seats=False, manual_checks=0, approval_exported=False,
                              loopback_only=True, browser_network_requests=0)

    with patch.object(live, "verify_live", connected):
        lesson.exercise(app, prepared)
    assert "lab" in app.log and not app.log["manual_acceptance"]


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


def run(args):
    if not (__debug__ and sys.platform == "darwin" and platform.machine() == "arm64"
            and os.getuid() == os.geteuid() != 0 and sys.version_info[:2] == (3, 12)):
        raise ValueError("Dedicated Apple Silicon test host and ordinary account required.")
    with course.lab._lab(args), course.lab._interruptible():
        assert not os.path.lexists(args.output)
        assert sha256(_read(HERE / "check_deadlines_class.py", 65536)).hexdigest() == PREVIOUS
        reference = check_kit(args.media)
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
            assert reference == check_kit(args.media)
            log.update(lesson_sha256=PREVIOUS, lab_sha256=reference["lab_sha256"], seat_sha256=reference["seat_sha256"],
                       passed=True, synthetic=True, real_portal=True, real_local_grading=True, production_approved=False,
                       external_provider=False, bytes=lesson.prior.ops.lesson._size(work), release=package.VERSION,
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
