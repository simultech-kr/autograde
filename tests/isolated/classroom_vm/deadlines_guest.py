"""Compose offline Ubuntu lessons for the 28 → 29 upgrade and a separate fresh install."""
import ast

from check_field_trial import _private_module
from scripts.qa_files import _require

history = _private_module("history_guest")
source = history.source
SCENARIO = "check_installed_deadlines.py"
source.PINS.update({
    SCENARIO: "48e135bbfa542ba6dec5cf087933e4b8823231b4eea2d41017a76496b6404e4e",
    "deadlines_release.py": "e3fe130e7389f7278556d8dd31cf627dc29b97061a7b685b584aab57b1d16889",
})


def helpers():
    return {path.name: source._source(path) for path in (
        history.HERE.parent / "installed_gradebook.py",
        history.ROOT / "scripts/portal_update/deadlines_release.py",
    )}


def _shared():
    """Keep the history probes and fresh lesson without the old rollback driver."""
    text = history.lesson().decode()
    tree = ast.parse(text)
    omit = {"transition", "run", "exercise"}
    kept = []
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and node.name in omit:
            omit.remove(node.name)
            continue
        if isinstance(node, ast.Assign) and ast.unparse(node.targets[0]) in {"trial", "reviewed", "tool"}:
            continue
        if isinstance(node, ast.ImportFrom) and node.module == "scripts.portal_update":
            kept.append("from scripts.portal_update import deadlines_release as connection_release")
            continue
        if isinstance(node, ast.Import) and node.names[0].name == "connection_update_ide":
            continue
        kept.append(ast.get_source_segment(text, node))
    _require(not omit, source.ERROR)
    return "\n\n".join(kept)


def lesson():
    # Both scenarios resolve _history at call time so the Ubuntu driver can
    # also verify the installed CLI. Keep the migration checks identical to Mac.
    scenario = source._functions(SCENARIO, "_database", "_backup", "_upgrade", "_extend",
                                 "_deadlines", "_classroom")
    _require(scenario.count("def _classroom(") == scenario.count("operations._history(") == 1,
             source.ERROR)
    scenario = scenario.replace("def _classroom(", "def _deadline_classroom(")
    scenario = scenario.replace("operations._history(", "_history(")
    parts = [
        _shared(),
        """from datetime import datetime, timedelta, timezone
from autograde.domain import utc_iso
release = connection_release
trial = SimpleNamespace(
    ROOT=ROOT, update=update, _owner_enrollment=_owner_enrollment, seat_publications=seat_publications,
    records=records, _private_snapshot=_private_snapshot, ide=ide, grades=grades,
    installed_google_connection=installed_google_connection, _teacher=_teacher, readiness=lesson)
classroom = SimpleNamespace(_assignment=_assignment, _submissions=_submissions)
""",
        history._assignments(SCENARIO, "KST", "NOTE", "MIGRATION"),
        scenario,
        """def exercise(app, args):
    assert __debug__ and sys.platform == "linux" and app.log["platform"] == "ubuntu"
    assert app.log["source_commit"] == release.COMMITS[1]
    assert args.sha256 == app.log["archive_sha256"] == release.INSTALLERS[args.operator, 1]
    assert app.log["google_available"] is (args.operator == "google")
    _deadline_classroom(app, args)
""",
    ]
    raw = "\n\n".join(parts).encode()
    compile(raw, "seat_lesson.py", "exec")
    return raw
