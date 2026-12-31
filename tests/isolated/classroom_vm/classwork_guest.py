"""Build the Ubuntu lesson from the two reviewed schema-29 installation scenarios.

The host verifies each source before selecting functions. Keep CLI entry points,
host path checks and private machine configuration out of the guest driver.
"""
import ast
from textwrap import indent

from check_field_trial import _private_module
from scripts.qa_files import _require

prior = _private_module("deadlines_guest")
history, source = prior.history, prior.source
source.PINS.update({
    "check_installed_classwork.py": "ded0b5b0e2813b63baf7c74dbf93f50f100affccba25cbc38989bc5d7ad6338e",
    "check_classwork_update.py": "cda6ef869470ddae439eaf789d23a961c3ae699bb8bc8d1b8118f1eccc40bbe2",
    "classwork_course.py": "4d45e0999ebd44d8ad8066498f5327564637cf9a8c64ba13abd1feaec0ce9e04",
    "restore_class.py": "7262eb7d44ec719db23b42628f33ecd6ac2534244929ce0a0ac515df4d0128f1",
    "classwork_release.py": "4824f152e9883a437eaa5cba966ac3daf7d6e38ecb5e2ecf35844348f6a1774b",
})


def helpers():
    return {path.name: source._source(path) for path in (
        history.HERE.parent / "installed_gradebook.py",
        history.ROOT / "scripts/portal_update/classwork_release.py",
    )}


def _shared():
    text = prior._shared()
    functions = {"_failed_cards", "fingerprint", "_owner_enrollment", "_teacher", "_notice", "_check",
                 "_roster", "_report", "_assignment", "_submissions"}
    assignments = {"(ROOT, STUDENTS, IMAGE)", "(_course, totp)", "STATUS", "(AUTHOR, PEER)", "DRAFT"}
    parts = []
    for node in ast.parse(text).body:
        if isinstance(node, ast.FunctionDef) and node.name in functions:
            functions.remove(node.name)
        elif isinstance(node, ast.Assign) and ast.unparse(node.targets[0]) in assignments:
            assignments.remove(ast.unparse(node.targets[0]))
        elif isinstance(node, ast.ImportFrom) and node.module == "scripts.portal_update":
            parts.append("from scripts.portal_update import classwork_release as connection_release")
            continue
        elif not isinstance(node, (ast.ImportFrom, ast.Import)):
            continue
        parts.append(ast.get_source_segment(text, node))
    _require(not functions and not assignments, source.ERROR)
    return "\n\n".join(parts)


def lesson():
    """Keep per-module constants local to avoid mixing two report drafts or deadline reasons."""
    get = source._functions
    scenario = "classwork_course.py"
    course = "\n\n".join((
        history._assignments(scenario, "NOTE", "DRAFT"),
        get(scenario, "_guard", "before", "_peer", "_instructor", "_verify", "_monitor", "after", "_finish",
            "finish", "restored", "stopped"),
        "return SimpleNamespace(before=before, after=after, finish=finish, restored=restored, stopped=stopped)",
    ))
    runner = get("check_installed_classwork.py", "backup", "program", "refuse", "replace", "recover_copy", "classroom")
    for old, new in (
        ("    from restore_class import _replace\n", ""),
        ("    import classwork_course as course\n", ""),
        ("def classroom(app, args):", "def _run_classroom(app, args):"),
    ):
        _require(runner.count(old) == 1, source.ERROR)
        runner = runner.replace(old, new)
    parts = [
        _shared(),
        """from datetime import datetime, timedelta, timezone
from autograde.domain import utc_iso
release, switch = connection_release, update
reports = SimpleNamespace(_roster=_roster, _report=_report)
classroom = SimpleNamespace(_assignment=_assignment, _submissions=_submissions, reports=reports)
trial = SimpleNamespace(update=update, _owner_enrollment=_owner_enrollment, seat_publications=seat_publications,
                        records=records, ide=ide, grades=grades, _teacher=_teacher,
                        readiness=SimpleNamespace(STATUS=STATUS, _check=_check))
""",
        history._assignments("check_classwork_update.py", "SCHEMA"),
        history._assignments(prior.SCENARIO, "KST", "NOTE"),
        get(prior.SCENARIO, "_extend", "_deadlines"),
        "previous = SimpleNamespace(KST=KST, NOTE=NOTE, _extend=_extend, _deadlines=_deadlines)",
        "def _bind_course():\n" + indent(course, "    ") + "\n\ncourse = _bind_course()",
        get("restore_class.py", "_pending", "_replace"),
        runner,
        """def exercise(app, args):
    assert __debug__ and sys.platform == "linux" and app.log["platform"] == "ubuntu"
    assert app.log["source_commit"] == release.COMMITS[1]
    assert args.sha256 == app.log["archive_sha256"] == release.INSTALLERS[args.operator, 1]
    assert app.log["google_available"] is (args.operator == "google")
    assert STUDENTS == (AUTHOR, PEER)
    _run_classroom(app, args)
""",
    ]
    raw = "\n\n".join(parts).encode()
    compile(raw, "seat_lesson.py", "exec")
    return raw
