"""Generate an offline comparison of four completed class runs and disclose the interrupted trial."""
from argparse import ArgumentParser
from base64 import b64encode
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts.classroom_wait_metrics import EDITION, ERROR, match, public_rows, summarize
from scripts.delivery_signature.verify import _unique
from scripts.institution_receiving.receive import _publish, _write
from scripts.portal_update import interruptions_release as release
from scripts.qa_files import _cli_path, _read, _require

ASSETS = ROOT / "docs/testing/assets/grade224"
VERSION = release.COMMITS[2][:12]
NAME = "Autograde-Classroom-Wait-" + VERSION + ".html"
TEMPLATE = ROOT / "scripts/classroom_wait.html"
INTERRUPTION = "97d731b4218967d0cdf579b279a28ad51b0fcc49133dfa095170050d2497119f"
PINS = {
    "standard": "2ca2f875a202b1fdb84d38a8cd8c7d1f7e3d0316b44cdea7171ec44050283db7",
    "google": "82a3a0696ca72ae914ac8be6e2594d68a612f89dadc6fd29e0a6c1e80b55d1e9",
    "standard-4": "c6038d545993a9dbccf68408028b77d28abde28d69a57af018e2bb04b7f52100",
    "google-4": "c96cedf381e38ff9ab49c899ff6fb2eadad315fad86bfbfd5599e3e01bf0385a",
}
FINGERPRINT = dict(standard="c38e5b5f872e84a3", google="d5faf418cde71dad")
WHEEL = "31c14f585c52bcb8583c0059941ff7e0ec1a0348b731f8931d76b5a1985e1519"
IMAGE = "docker.io/library/autograde-kit-python-312-457e0286fc132c45@sha256:457e0286fc132c4531ea071629ae6959095aa4074f172cd271aedb6950714ae6"


def _metric(row):
    _require(isinstance(row, dict) and set(row) == {"p95", "max"}
             and all(type(n) is float for n in row.values()) and 0 < row["p95"] <= row["max"] <= 360, ERROR)
    return row


def verified(row, edition, workers=2):
    _require(edition in EDITION and type(row) is dict and type(workers) is int and workers in (2, 4), ERROR)
    fingerprint = FINGERPRINT[edition]
    health = dict.fromkeys(("api", "api_route", "instructor_login", "instructor_portal", "next",
                            "student_bootstrap", "student_portal", "web"), True)
    expected = dict(archive_sha256=release.INSTALLERS[edition, 2], source_commit=release.COMMITS[2],
                    source_files=491, operator_zip=edition, platform="macos", release_id="classroom-" + fingerprint,
                    support_fingerprint=fingerprint, release_name_registered=False, wheel_sha256=WHEEL, image=IMAGE,
                    synthetic=True, passed=True, modified=False, hardware_seats=0, production_approved=False,
                    live_workers=workers, worker_count=workers, local_https=True, google_available=edition == "google",
                    routes=[dict(https=health, internal=health)] * 2, mfa=True, teacher_scoped=True,
                    privileged_status_denied=True, ttl_present=True, external_certificate_warning=True,
                    python_validation=[100, 0], worker_card="ok", unresolved=[0, 0], certificate_reason=True,
                    history_download=True, history_read_only=True, history_teacher_denied=True,
                    setup_seconds=_metric(row["setup_seconds"]), practice_seconds=_metric(row["practice_seconds"]),
                    students=40, web=20, ide=20, submissions=80, published=80, replays=8,
                    gradebook_students=40, gradebook_roundtrip=True, exports=["latest", "best"],
                    personal_deadlines=2, deadline_checks=4, replacement_restore=True, stopped=True,
                    verified_backup_receipts=80, report_revisions=6,
                    restored=dict(receipts=80, source_downloads=80, other_downloads_denied=40, totals=40,
                                  report_revisions=6, exports=["latest", "best"], web_sessions_rejected=40,
                                  ide_sessions_rejected=20, instructor_session_rejected=True, repeat_backup=True))
    if workers == 4:
        expected["grading_limit"] = 4
    if edition == "google":
        expected["google_connection"] = dict(installed_wheel=True, synthetic_provider=True,
                                             both_callback_orders=True, scoped_cookies=True,
                                             session_bound_courses=True, disconnect=True,
                                             stale_callback_rejected=True, stale_disconnect_rejected=True,
                                             student_remains_active=True, scratch_removed=True)
    overlap = row["overlap"]
    pending, outcome = overlap["ungraded"], overlap["validation"]
    _require(type(pending) is int and type(row["pending_on_board"]) is int and
             0 < pending <= row["pending_on_board"] <= 40 and type(overlap["checking_at_first_poll"]) is bool
             and outcome in ("passed", "busy"), ERROR)
    labels = ["[validation.python_passed]"] * 2
    if outcome == "busy":
        labels.insert(1, "[validation.python_busy]")
    expected.update(history_count=len(labels), validation_sequence=labels, pending_on_board=row["pending_on_board"],
                    overlap=dict(wave="second", receipts=80, ungraded=pending, validation=outcome,
                                 checking_at_first_poll=overlap["checking_at_first_poll"],
                                 passed_after_drain=outcome == "busy"))
    _require(type(row["bytes"]) is int and 0 < row["bytes"] < (1 << 34)
             and type(row["scratch_removed"]) is bool, ERROR)
    expected.update(bytes=row["bytes"], scratch_removed=row["scratch_removed"])
    if not row["scratch_removed"]:
        count = row["retained_empty_directories"]
        _require(type(count) is int and count in (4, 7), ERROR)
        expected["retained_empty_directories"] = count
    result = {}
    for name in ("first", "second"):
        result[name] = summarize(row[name], second=name == "second")
        expected[name] = row[name]
    match(row, expected)
    return result


def _render(reports):
    body = _read(TEMPLATE, 256 << 10).decode()
    for placeholder in ("__TIMING_DATA__", "__DEFAULT_TIMING_DATA__", "__STYLE_SHA__", "__SCRIPT_SHA__"):
        _require(body.count(placeholder) == 1, ERROR)
    for workers, placeholder in (("2", "__TIMING_DATA__"), ("4", "__DEFAULT_TIMING_DATA__")):
        data = json.dumps(public_rows(reports[workers]), sort_keys=True, separators=(",", ":"), allow_nan=False)
        _require(not any(c in data for c in "<>&"), ERROR)
        body = body.replace(placeholder, data)
    for tag in ("style", "script"):
        text, = re.findall("<" + tag + ">(.*?)</" + tag + ">", body, re.S)
        token = b64encode(sha256(text.encode()).digest()).decode()
        body = body.replace("__" + tag.upper() + "_SHA__", token)
    return body.encode()


def check(media):
    interruption = _read(ASSETS / "interruption.json", 8192)
    _require(sha256(interruption).hexdigest() == INTERRUPTION, ERROR)
    stopped = json.loads(interruption, object_pairs_hook=_unique)
    _require(stopped["subsequent_run_sha256"] == PINS["google"] and
             stopped["archive_sha256"] == release.INSTALLERS["google", 2] and
             stopped["used_in_timings"] is stopped["passed"] is False, ERROR)
    reports, sizes, directories = {"2": {}, "4": {}}, 0, 0
    for edition in EDITION:
        source = media / ("Autograde-Portal-Review-" + VERSION) / "candidate/portal"
        raw = _read(source / f"Autograde-Portal-{edition}.zip", 34 << 20)
        _require(sha256(raw).hexdigest() == release.INSTALLERS[edition, 2], ERROR)
        for workers in (2, 4):
            name = edition if workers == 2 else edition + "-4"
            evidence = _read(ASSETS / (name + ".json"), 65536)
            _require(sha256(evidence).hexdigest() == PINS[name], ERROR)
            row = json.loads(evidence, object_pairs_hook=_unique)
            reports[str(workers)][edition] = verified(row, edition, workers)
            sizes += row["bytes"]
            directories += row.get("retained_empty_directories", 0)
    return reports, dict(recorded_temporary_bytes=sizes, retained_empty_directories=directories,
                         version=VERSION, class_size=40, editions=list(EDITION), installed_now=False,
                         production_approved=False, physical_seats=0, restored_submissions=320, replays=32,
                         completed_runs=4, interrupted_before_submission=1, cause_confirmed=False)


def build(media, output, *, verify):
    _require(output.name == NAME and output.parent.resolve(strict=True) == output.parent, ERROR)
    reports, info = check(media)
    page = _render(reports)
    if not verify:
        with TemporaryDirectory(dir=output.parent) as folder:
            pending = Path(folder) / NAME
            _write(pending, page)
            _require(_read(pending, 1 << 20) == page and check(media) == (reports, info), ERROR)
            _publish(pending, output)
    _require(_read(output, 1 << 20) == page, ERROR)
    return dict(info, file=NAME, sha256=sha256(page).hexdigest(), bytes=len(page), timings=reports)


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--media", required=True, type=_cli_path)
    cli.add_argument("--output", required=True, type=_cli_path)
    cli.add_argument("--verify", action="store_true", help="대조만 수행하고 기존 화면을 유지합니다.")
    args = cli.parse_args()
    os.umask(0o077)
    try:
        result = build(args.media, args.output, verify=args.verify)
    except (OSError, ValueError, KeyError, TypeError, RuntimeError):
        cli.error(ERROR)
    print(json.dumps(result, sort_keys=True, indent=2))
