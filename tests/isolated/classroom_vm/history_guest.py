"""Assemble the isolated Ubuntu ARM64 lesson from the two reviewed Mac scenarios."""
import ast
from inspect import getsource
from pathlib import Path

from check_field_trial import _private_module
from scripts.qa_files import _require

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
source = _private_module("gradebook_guest")
source.PINS.update({
    "operations_history_release.py": "d826d2cd7408d55b5dfc2fc8bcd505372452316a557ab528f103816aafea9e6b",
    "check_installed_operations.py": "e9192cfdb00c83b6cedeebfe5bdd0a57de50d3d09ba80f4eae3e7650ea31f735",
    "installed_operations_switch.py": "fa4f6a8318bcdf56ff0f1da0e1937930b8a55993be0a6ea0df09453286477122",
    "installed_report_progress.py": "7369125916246e2ff4aa1c171993c8195885880e1ce389814f5e187d6c1759ec",
    "check_course_readiness_install.py": "048d6a7e95e725378ed576fe8041f15dbd96a1d64329389c0a8eb02f89dfc6f7",
    "relocation_class.py": "0b611e5ad4d57b32a6a112a35bc80e73540dad1b48660a8ad9137c1e60370d33",
    "recovered_python_class.py": "ca2ddd7dd1639449458b888d477dbcef9e235af99aaa00fa372e2dba27b91887",
})


def helpers():
    return {path.name: source._source(path) for path in (
        HERE.parent / "installed_gradebook.py",
        ROOT / "scripts/portal_update/operations_history_release.py",
    )}


def _assignments(filename, *names):
    """Retain the exact synthetic identifiers and support reason codes used on Mac."""
    text = source._source(HERE.parent / filename).decode()
    nodes = [node for node in ast.parse(text, filename=filename).body
             if isinstance(node, ast.Assign) and ast.unparse(node.targets[0]) in names]
    _require(tuple(ast.unparse(node.targets[0]) for node in nodes) == names, source.ERROR)
    return "\n".join(ast.get_source_segment(text, node) for node in nodes)


def _failed_cards(checks):
    """Emit only fixed labels. Never copy addresses, account names or free text."""
    portal = ("instructor_portal", "student_portal", "instructor_login", "student_bootstrap",
              "javascript", "stylesheet")
    network = ("timeout", "connection_error", "connection_refused", "wrong_page",
               "wrong_content", "invalid_response", "not_found", "service_unavailable",
               "tls_error", "stale_bundle", "missing_asset", "api_mismatch")
    allowed = {
        "workers": ("observation_failed", "services", "pool", "records", "storage", "delay",
                    "timing", "engine.cli_missing", "engine.permission_denied", "engine.timeout",
                    "engine.unavailable", "engine.unexpected_platform"),
        "next": network,
        "portal": tuple(f"{target}.{reason}" for target in portal for reason in network),
        "validation": ("worker_unavailable", "worker_mismatch", "isolation_disabled", "engine_unavailable",
                       "runner_image_invalid_reference", "runner_image_missing", "runner_image_digest_mismatch",
                       "runner_image_platform_mismatch", "runner_image_inspect_timeout", "runner_image_inspect_failed",
                       "python_runtime_unavailable", "python_check_failed", "python_score_mismatch", "python_busy",
                       "python_check_disabled", "python_previous_failure"),
        "exports": ("export_cache_path", "export_cache_permissions", "export_cache_space",
                    "export_cache_busy", "export_cache_unavailable"),
    }
    for key, labels in allowed.items():
        row = checks.get(key)
        if not isinstance(row, dict):
            print("[trial] readiness", key, "missing", flush=True)
            continue
        state = next((s for s in ("error", "warning", "unknown", "checking", "ok")
                      if row.get("state") == s), "invalid")
        if state != "ok":
            reasons = row.get("reasons")
            matched = [code for code in labels if isinstance(reasons, list) and code in reasons]
            print("[trial] readiness", key, state, ",".join(matched[:8]) or "unclassified", flush=True)


def lesson():
    # The guest loads only the offline checker drivers. Mac argument parsing,
    # filesystem guards and candidate publication modules stay on the host.
    imports = f"""from base64 import urlsafe_b64encode
from contextlib import closing
from datetime import date
from hashlib import sha256
from html import unescape
import json, os, re, runpy, secrets, sqlite3, subprocess, sys, time
from types import SimpleNamespace
import check_progress_upgrade as update
import check_rubric_installation as kit
import connection_update_ide as device
import installed_google_connection
import installed_gradebook as grades
import institution_capacity as ide
import seat_publications
import seat_transfer_records as records
from scripts.portal_update import operations_history_release as connection_release

ROOT, STUDENTS, IMAGE = kit.ROOT, grades.STUDENTS, {source.IMAGE!r}
_course, totp = update._course, kit.totp
tool = SimpleNamespace(release=connection_release)
reviewed = SimpleNamespace(PREVIOUS=SimpleNamespace(revision=connection_release.COMMITS[1]))
"""
    get = source._functions
    parts = [
        imports,
        getsource(_failed_cards),
        get("check_seat_update.py", "fingerprint", "transition"),
        get("check_gradebook_install.py", "_private_snapshot"),
        get("relocation_class.py", "_owner_enrollment"),
        get("recovered_python_class.py", "_teacher"),
        _assignments("check_course_readiness_install.py", "STATUS"),
        get("check_course_readiness_install.py", "_section", "_notice", "_check"),
        "lesson = SimpleNamespace(STATUS=STATUS, _section=_section, _check=_check)",
        _assignments("installed_report_progress.py", "(AUTHOR, PEER)", "TITLE", "DRAFT"),
        get("installed_report_progress.py", "_enable", "_roster", "_report", "_save", "_review", "_peer", "check"),
        "reports = progress = SimpleNamespace(DRAFT=DRAFT, TITLE=TITLE, _roster=_roster, check=check)",
        _assignments("check_installed_operations.py", "BOARD", "HISTORY", "EXPIRY", "EXAMPLE", "BASIC"),
        get("check_installed_operations.py", "_history", "_basic", "_classroom"),
        """trial = SimpleNamespace(
    ROOT=ROOT, update=update, _owner_enrollment=_owner_enrollment, seat_publications=seat_publications,
    records=records, _private_snapshot=_private_snapshot, transition=transition, device=device,
    installed_google_connection=installed_google_connection, _teacher=_teacher, readiness=lesson)
""",
        get("installed_operations_switch.py", "_assignment", "_submissions", "run"),
        """def exercise(app, args):
    assert __debug__ and sys.platform == "linux" and app.log["platform"] == "ubuntu"
    assert args.sha256 == connection_release.INSTALLERS[args.operator, 1]
    assert app.log["google_available"] is (args.operator == "google")
    run(app, args, app.log, _history)


def _lesson(app):
    assert __debug__ and sys.platform == "linux" and app.log["platform"] == "ubuntu"
    assert app.log["source_commit"] == connection_release.COMMITS[2]
    assert app.log["archive_sha256"] == connection_release.INSTALLERS[app.log["operator_zip"], 2]
    assert app.log["google_available"] is (app.log["operator_zip"] == "google")
    _classroom(app)
""",
    ]
    program = "\n\n".join(parts)
    # Diagnose both probes just before the original, unchanged assertions.
    marker = "    assert all(checks["
    _require(program.count(marker) == 2, source.ERROR)
    raw = program.replace(marker, "    _failed_cards(checks)\n" + marker).encode()
    compile(raw, "seat_lesson.py", "exec")
    return raw
