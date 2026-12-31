"""Consecutive classroom updates, release isolation and first-class handoff."""
from dataclasses import replace
from hashlib import sha256
from io import BytesIO
import sys
import tarfile
from types import SimpleNamespace
from zipfile import ZipFile

import pytest

if sys.platform == "win32":
    pytest.skip("The institutional server updater runs on POSIX", allow_module_level=True)

import test_fast_update_recovery as recovery
import test_ops_transaction_recovery as transactions
from test_account_update import _issued
from test_portal_ux_update import class_bytes, populated, verify_class
from scripts.build_operations_update import PORTAL_56, PORTAL_57, PORTAL_58, PORTAL_59, PORTAL_60, PORTAL_61, PORTAL_62, UPDATES
from scripts.portal_update import field_guide, refresh_guide, session_guide, start_guide, start_release


CONSECUTIVE = (PORTAL_56, PORTAL_57, PORTAL_58, PORTAL_59, PORTAL_60, PORTAL_61, PORTAL_62)


def test_field_handoff_includes_seat_change_but_only_operators_get_recovery_steps():
    for name in ("START.html", "README.md", "handoff.html"):
        page = field_guide.render(name)
        assert "R10.49.59 → R10.49.60" in page and "R10.49.58" not in page
        assert page.count(field_guide.MENU) == 1 and "두 모의 학생" in page
        if name == "handoff.html":
            assert "maintain.py" not in page and field_guide.PROBE not in page
        else:
            assert page.count(field_guide.PROBE) == 1 and field_guide.ARCHIVE in page
            assert "갱신 중에는 R10.49.59, 복귀 중에는 R10.49.60" in page
    assert ".59 백업을 .60에 직접 복원하지 마세요." in field_guide.render("README.md")


def test_refresh_update_keeps_student_controls_separate_from_recovery_instructions():
    for name in ("START.html", "README.md", "handoff.html"):
        page = refresh_guide.render(name)
        assert "R10.49.58 → R10.49.59" in page and "R10.49.57" not in page
        assert page.count(refresh_guide.MENU) == 1 and "공개 전까지" in page
        if name == "handoff.html":
            assert "maintain.py" not in page and refresh_guide.PROBE not in page
        else:
            assert page.count(refresh_guide.PROBE) == 1 and refresh_guide.ARCHIVE in page
            assert "갱신 중에는 R10.49.58, 복귀 중에는 R10.49.59" in page
    assert ".58 백업을 .59에 직접 복원하지 마세요." in refresh_guide.render("README.md")


def test_faculty_turnover_check_reaches_handoff_and_operator():
    for name in ("START.html", "README.md", "handoff.html"):
        page = session_guide.render(name)
        assert "R10.49.56 → R10.49.57" in page and "R10.49.55" not in page
        assert page.count(session_guide.MENU) == 1
        if name != "handoff.html":
            assert session_guide.PROBE in page and session_guide.ARCHIVE in page


def test_first_course_handoff_distinguishes_receipts_from_overview_count():
    for name in ("START.html", "README.md", "handoff.html"):
        page = start_guide.render(name)
        assert "R10.49.55 → R10.49.56" in page and "R10.49.54" not in page
        assert page.count(start_guide.MENU) == 1
        if name == "handoff.html":
            assert "maintain.py" not in page and "제출 접수에는 재제출도 포함" in page
        else:
            assert start_guide.ARCHIVE in page and start_guide.PROBE in page
            assert "갱신 중에는 R10.49.55, 복귀 중에는 R10.49.56" in page
        if name.endswith(".html"):
            assert start_guide.RESUBMISSION in page and "접수 한 건만 늘고" not in page
    assert ".55 백업을 .56에 직접 복원하지 마세요." in start_guide.render("README.md")


@pytest.mark.parametrize("field", ["ARCHIVES", "RELEASES", "PAYLOADS", "EXAMPLES"])
@pytest.mark.parametrize("builder", CONSECUTIVE)
def test_reject_second_source_alias_or_changed_predecessor_before_building(field, builder):
    altered = SimpleNamespace(**vars(builder.release))
    data = dict(getattr(builder.release, field))
    if field == "ARCHIVES":
        data.pop("standard")
    elif field == "RELEASES":
        data["0" * 64] = ("google", builder.start)
    else:
        data["google", builder.start] = "0" * 64
    setattr(altered, field, data)
    with pytest.raises(ValueError):
        replace(builder, release=altered)


def test_one_step_in_both_directions_requires_current_backup(tmp_path, monkeypatch):
    assert UPDATES[56] is PORTAL_56
    kit = tmp_path.resolve() / "kit"
    PORTAL_56.install_tool(kit)
    launch, _, policy = recovery._load(kit, monkeypatch)
    assert launch["MANIFESTS"] == policy.RELEASES == start_release.RELEASES
    assert set(policy.RELEASES.values()) == {(e, n) for e in ("standard", "google") for n in (55, 56)}
    assert policy.PAYLOADS == start_release.PAYLOADS
    for version, action in ((55, "upgrade"), (56, "rollback")):
        launch["check_route"](version, 56, action + "-plan", False)
        with pytest.raises(ValueError, match="--backup"):
            launch["check_route"](version, 56, action, False)
        launch["check_route"](version, 56, action, True)
    for start, target, action in ((54, 56, "upgrade"), (55, 55, "upgrade"), (55, 56, "rollback")):
        with pytest.raises(ValueError):
            launch["check_route"](start, target, action, True)


@pytest.mark.parametrize("interrupted", ["upgrade", "rollback"])
@pytest.mark.parametrize("builder", CONSECUTIVE)
def test_interrupted_move_keeps_grades_and_class_data(tmp_path, monkeypatch, populated, interrupted, builder):
    # Synthetic source fingerprints, runtime builds and backup evidence. Filesystem
    # moves, commit markers, staged manifest checks and SQLite are real.
    trial = recovery._campus(tmp_path, monkeypatch, builder)
    for source, version in ((trial.root / "source", builder.start), (trial.root.parent / "new-release", builder.end)):
        pin = trial.ops._manifest_digest(trial.ops._wheel_payload(source))
        monkeypatch.setitem(trial.policy.PAYLOADS, ("standard", version), pin)
    if builder.end in (61, 62):
        # Verify rollback against each real predecessor's recipe.
        from autograde.fixed_stdio_grader import RECIPE
        from test_fixed_stdio_grader import R104960_RECIPE
        from test_upgrade_recipe_guard import _assessment
        scratch = tmp_path.resolve() / "classroom"
        scratch.mkdir()
        recipe = R104960_RECIPE if builder.start == 60 else RECIPE
        populated = class_bytes(scratch, assessment=_assessment(trial.root, recipe))
    (trial.root / "data/state.sqlite3").write_bytes(populated)
    trial.original = recovery._private(trial.root)

    for action, before, after in (("upgrade", builder.start, builder.end), ("rollback", builder.end, builder.start)):
        assert trial.run(action + "-plan")["backup_required"]
        if action == interrupted:
            move = trial.ops._move

            def pause(source, destination):
                move(source, destination)
                if destination == trial.root / "source":
                    raise InterruptedError("after replacing source")

            def pause_recovery(*_):
                raise InterruptedError("before automatic recovery")

            # Leave the journal for the independent recovery command.
            with monkeypatch.context() as patch:
                patch.setattr(trial.ops, "_move", pause)
                patch.setattr(trial.ops, "_recover", pause_recovery)
                with pytest.raises(RuntimeError, match="recover-upgrade"):
                    trial.run(action)
            assert (trial.root / trial.ops.JOURNAL).is_file()
            assert trial.run("recover-upgrade")["status"] == "previous-restored"
            assert trial.installed(trial.root, "upgrade-plan") == ("standard", before)
            assert trial.run("recover-upgrade")["status"] == "no-pending-upgrade"
            verify_class(trial)
        switched = trial.run(action)
        assert switched["status"] == ("upgraded" if action == "upgrade" else "rolled-back")
        assert switched["schema_verification"]["data_changed"] is False
        assert trial.installed(trial.root, "upgrade-plan") == ("standard", after)
        if action == "upgrade":
            transactions._save_new_work(trial)
        else:
            assert not switched["data_restored"]
            transactions._verify_new_work(trial)


@pytest.mark.parametrize("builder", CONSECUTIVE)
def test_update_is_reproducible_and_rejects_swapped_editions(tmp_path, builder):
    work = tmp_path.resolve()
    release = builder.release
    issued = _issued(release)
    with ZipFile(BytesIO(issued)) as z:
        paths = {}
        for edition in ("standard", "google"):
            paths[edition] = work / f"Autograde-Operations-{edition}-trial.tar.gz"
            paths[edition].write_bytes(z.read(f"server/{edition}.tar.gz"))
    result = work / release.UPDATE
    assert builder.build(work, result) == release.DELIVERIES[release.UPDATE]
    assert result.read_bytes() == issued
    paths["standard"].write_bytes(paths["google"].read_bytes())
    with pytest.raises(ValueError):
        builder.build(work, work / "wrong.zip")
    assert not (work / "wrong.zip").exists()


@pytest.mark.parametrize("edition,other", [("standard", "google"), ("google", "standard")])
@pytest.mark.parametrize("builder", CONSECUTIVE)
def test_issued_trees_bind_the_portal_and_api_to_the_same_edition(tmp_path, monkeypatch, edition, other, builder):
    release = builder.release
    root = tmp_path.resolve()
    kit = root / "kit"
    with ZipFile(BytesIO(_issued(release.previous))) as z:
        raw = z.read(f"server/{edition}.tar.gz")
        assert sha256(raw).hexdigest() == release.previous.ARCHIVES[edition]
        with tarfile.open(fileobj=BytesIO(raw), mode="r:gz") as archive:
            archive.extractall(root / "old", filter="data")
    old = root / "old/Autograde-Institution-Python/source"
    with ZipFile(BytesIO(_issued(release))) as z:
        z.extractall(kit)
    launch, _, policy = recovery._load(kit, monkeypatch)
    _, new, version = launch["stage"](kit, edition, root / "new")
    _, wrong, _ = launch["stage"](kit, other, root / "other")
    assert version == builder.end
    for a, b, command, label in ((old, new, "upgrade", release.TRANSITION),
                                (new, old, "rollback", release.REVERSE)):
        result = policy.check_compatibility(a, b, command)
        assert result["reviewed_transition"] == label
        assert result["source_platform_schema"] == result["platform_schema"] == 28
        assert result["rollback_supported"] == (command == "upgrade")
        assert result["migration_required"] is False
    for a, b, command in ((old, wrong, "upgrade"), (wrong, old, "rollback"),
                          (old, new, "rollback"), (new, old, "upgrade")):
        with pytest.raises(ValueError):
            policy.check_compatibility(a, b, command)
    markers = {
        56: (
            ("src/autograde/instructor_assignment_catalog.py", b"def _open_progress("),
            ("src/autograde/student_membership_api.py", b"activation_status_changed"),
            ("web/src/features/student/StudentPortal.tsx", b"enrollmentGuide"),
        ),
        57: (
            ("src/autograde/instructor_account_web.py", b"/instructor/session/status"),
            ("src/autograde/instructor_seat.js", b"watchFacultySeat"),
            ("web/src/app/page.tsx", b"useFacultySession"),
            ("web/src/app/classroom/page.tsx", b"useFacultySession"),
        ),
        58: (
            ("src/autograde/operations_live_view.py", "채점 현황".encode()),
            ("src/autograde/operations_live_browser.py", b"data-ops-group"),
        ),
        59: (
            ("src/autograde/operations_live_view.py", b"def _grading_flow("),
            ("src/autograde/student_portal_data.py", b"publication_wait"),
            ("web/src/features/student/useLearningHome.ts", b"verifyEnrollmentRefresh"),
            ("web/src/features/student/scoreboard.ts", b"activeGradingSeconds = 120"),
            ("web/src/features/student/student.module.css", b".courseActions"),
        ),
        60: (
            ("src/autograde/backup_reports.py", b"def inspect_reports("),
            ("src/autograde/recovery_report.py", b"def destination("),
            ("src/autograde/restore_counts.py", b"def mismatch_error("),
            ("src/autograde/course_runtime.py", b"from collections import deque"),
            ("src/autograde/student_portal.py", b"def course_recovery_page("),
            ("web/src/components/InstructorUI.tsx", b"principal.caption?.trim()"),
            ("web/src/features/student/LabReport.tsx", b"const atRisk = dirty"),
            ("web/src/features/student/seat.ts", b'Promise<boolean | "unknown">'),
        ),
        61: (
            ("src/autograde/backup_ide_health.py", b"def ide_stamp("),
            ("src/autograde/backup_checkpoints.py", b"def _empty_owner("),
            ("src/autograde/backup_extensions.py", b"def compare_extensions("),
            ("src/autograde/instructor_course_opening.py", b"def panel("),
            ("web/src/features/student/LabReport.tsx", b"onListReport(assignment)"),
        ),
        62: (
            ("src/autograde/asgi_server.py", b"_SUBMISSION_PENDING_SECONDS"),
            ("src/autograde/platform_http.py", b"def submission_event("),
            ("src/autograde/operations_live_browser.py", b"data-ops-submissions"),
            ("web/src/features/student/StudentPortal.tsx", b"const automaticCheck = useRef"),
        ),
    }[version]
    for file_name, marker in markers:
        path = new / file_name
        data = path.read_bytes()
        previous = (old / file_name).read_bytes() if (old / file_name).exists() else b""
        assert marker in data and marker not in previous
        path.write_bytes(previous)
        with pytest.raises(ValueError):
            policy.check_compatibility(old, new, "upgrade-plan")
        with pytest.raises(ValueError):
            policy.check_compatibility(new, old, "rollback-plan")
        path.write_bytes(data)
