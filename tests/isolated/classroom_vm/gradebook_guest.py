"""Compose the isolated Ubuntu lesson from the reviewed Mac gradebook exercise.

Only the host imports this module. The guest receives seat_lesson.py and the
two additional driver modules from helpers(), without the Mac CLI or launcher.
"""
import ast
from hashlib import sha256
from pathlib import Path

from scripts.portal_installer.rehearsal import IMAGE
from scripts.qa_files import _read, _require


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
CANDIDATE = "08de10c0aa15965f1fcb8092a6f759c74c8388e0c5c91cfe898ac84d922bfffb"
PINS = {
    "check_first_class_install.py": "14d71b96a56aab1ba5efbf6a03b515d740771aaa15244a85d9a3a9944bd7a722",
    "check_gradebook_install.py": "c3a0d15d3c9edc47d0025368de9681ad5166dbb1b7fc2504ec4e12db4582c8b5",
    "check_seat_update.py": "387ae36a1efb08a377250f0e4362424ae82c66bc0d44e6942310d94131080891",
    "installed_gradebook.py": "85618e139d04ef4c043f6da83781f53c1e452c056647640d6882d5f9039372ac",
    "gradebook_release.py": "1561e3b9c96e938a9b16acfbcd1d4160e31c5fa9442d433c1c346cbff2b07c0c",
}
ERROR = "성적표 설치판과 검증한 수업 시험 코드를 확인하세요."


def _source(path):
    data = _read(path, 128 << 10)
    _require(sha256(data).hexdigest() == PINS[path.name], ERROR)
    return data


def helpers():
    return {path.name: _source(path) for path in (
        HERE.parent / "installed_gradebook.py",
        ROOT / "scripts/portal_update/gradebook_release.py",
    )}


def _functions(file, *names):
    text = _source(HERE.parent / file).decode()
    functions = [node for node in ast.parse(text, filename=file).body
                 if isinstance(node, ast.FunctionDef) and node.name in names]
    _require(tuple(node.name for node in functions) == names, ERROR)
    return "\n\n".join(ast.get_source_segment(text, node) for node in functions)


# No launchd log on Ubuntu. Check both the in-place recovery path and the
# actual update CLI before an administrator exists, without starting a service.
_SETUP = '''
def premature_start(app):
    assert app.invoke("recover-upgrade") == {"status": "no-pending-upgrade", "started": False}
    assert update._invoke(app, app._gradebook_args, "recover-upgrade")["status"] == "no-pending-upgrade"
    for verb in ("start", "proxy-start"):
        process = subprocess.run([*app.entry, verb, "--profile", app.profile], cwd=app.source,
                                 env=app.env, capture_output=True, timeout=120)
        assert process.returncode == 1 and "setup-status" in json.loads(process.stderr)["message"]
    assert not (app.root / "run/supervisor.lock").exists()
    verify_status(app, "create")
    app.log.update(premature_start_blocked=True, no_spurious_lock=True)


setup = SimpleNamespace(verify_status=verify_status, premature_start=premature_start)
'''


def lesson():
    """Preserve the shared submissions, disclosure checks, backup and rollback assertions."""
    imports = f"""from contextlib import closing
from hashlib import sha256
import json
import os
import runpy
import secrets
import sqlite3
import subprocess
import sys
from types import SimpleNamespace

import check_progress_upgrade as update
import check_rubric_installation as kit
import connection_update_ide as device
import installed_google_connection
import installed_gradebook as grades
import institution_capacity as ide
import seat_publications
import seat_transfer_records as records
from scripts.portal_update import gradebook_release as connection_release

ROOT = kit.ROOT
IMAGE = {IMAGE!r}
STUDENTS = grades.STUDENTS
"""
    entry = f"""
def exercise(app, args):
    assert __debug__ and sys.platform == "linux" and app.log["platform"] == "ubuntu"
    assert app.log["source_commit"] == connection_release.COMMITS[1]
    assert app.log["google_available"] is (args.operator == "google")
    assert args.sha256 == connection_release.INSTALLERS[args.operator, 1]
    args.mode = "upgrade"
    app._gradebook_args = args
    classroom(app, args)
    app.log.update(mode=args.mode, candidate_sha256={CANDIDATE!r})
"""
    text = "\n\n".join((
        imports,
        _functions("check_first_class_install.py", "verify_status"),
        _SETUP,
        _functions("check_seat_update.py", "fingerprint", "transition"),
        _functions("check_gradebook_install.py", "_private_snapshot", "_replacement", "_refuse_rollback", "classroom"),
        entry,
    ))
    compile(text, "seat_lesson.py", "exec")
    return text.encode()
