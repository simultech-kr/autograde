"""Exercise the real offline CLI and snapshots. No installed instance or real students."""
from contextlib import closing
import json
import sqlite3

import pytest

from autograde import operations_cli, recovery_report
from autograde.backup_integrity import _offline
from autograde.restore_counts import SubmissionHistoryMismatch, matching_counts
from autograde.restore_students import check_students
from test_backup_health import lesson, enabled, publish, classroom, _publish  # noqa: F401
from test_restore_submission_history import attempt, grade, copy
from test_restore_rehearsal import inventory
from test_platform_state import NOW, PlatformFixture
from autograde.platform_state import PlatformStateStore


def _render_checks(**checks):
    row = dict(reference=1, backup=1, missing=0, extra=0, changed=0)
    summary = {key: row for key in ("receipts", "results", "published")}
    payload = dict(ok=True, result=dict(submission_comparison=summary,
        checks=dict(assignments=1, material_objects=0, submission_history_compared=True, **checks)))
    return recovery_report.render(payload, "a" * 64, 1.0)


def test_rubric_totals_are_separate_and_legacy_reports_do_not_claim_coverage():
    assert "루브릭" not in _render_checks()
    html = _render_checks(rubric_versions=3, rubric_web_assessments=1234,
                          rubric_offline_assessments=2, rubric_history_compared=True,
                          rubric_title="private title", rubric_id="private.id", student_key="990001")
    assert 'class="matched"' in html and "기준·평가 이력 대조 통과" in html
    assert "평가 기준 버전 3건 · 교수자 비공개 평가 1,234건 · 오프라인 평가 2건" in html
    assert "재평가" in html and "자동채점 결과를 합산하지 않습니다" in html
    assert all(value not in html for value in ("private title", "private.id", "990001"))
    assert html.count("<section>") == 3 and html.count("<dd>1건</dd>") == 6


@pytest.mark.parametrize("confirmation", [False, None, 1, "true"])
def test_empty_rubric_counts_do_not_substitute_for_reference_comparison(confirmation):
    html = _render_checks(rubric_versions=0, rubric_web_assessments=0,
                          rubric_offline_assessments=0, rubric_history_compared=confirmation)
    assert 'class="partial"' in html and "루브릭 평가 대조 확인 필요" in html
    assert "평가 기준 버전 0건" in html and "기준·평가 이력 대조 미확인" in html
    assert "대조 통과" not in html


@pytest.mark.parametrize("key", ["rubric_versions", "rubric_web_assessments", "rubric_offline_assessments"])
@pytest.mark.parametrize("bad", [True, -1, 2**63, 1.5, None, "/private/990001/<script>"])
def test_partial_or_invalid_rubric_counts_never_pass_or_disclose(key, bad):
    values = dict(rubric_versions=1, rubric_web_assessments=1, rubric_offline_assessments=0,
                  rubric_history_compared=True)
    if bad is None:
        del values[key]
    else:
        values[key] = bad
    html = _render_checks(**values)
    assert 'class="partial"' in html and "건수 확인 불가" in html
    assert all(value not in html for value in ("대조 통과", "/private", "990001", "<script"))


def test_rubric_comparison_requires_valid_scope_and_matching_history_flags():
    assert 'class="partial"' in _render_checks(rubric_history_compared=True)
    assert 'class="partial"' in _render_checks(rubric_versions=1, rubric_web_assessments=1, rubric_offline_assessments=0)
    assert 'class="partial"' in _render_checks(rubric_versions=0, rubric_web_assessments=1, rubric_offline_assessments=0,
                                              rubric_history_compared=True)
    checks = dict(assignments=1, material_objects=0, submission_history_compared=False, rubric_history_compared=True,
                  rubric_versions=1, rubric_web_assessments=1, rubric_offline_assessments=0)
    html = recovery_report.render(dict(ok=True, result=dict(checks=checks)), "b" * 64, 1.0)
    assert 'class="partial"' in html and "기준·평가 이력 대조 미확인" in html and "대조 통과" not in html


def test_ide_checks_are_separate_from_submission_counts_and_support_legacy_reports():
    old = _render_checks()
    assert 'class="matched"' in old and "등록 VSIX" not in old and "검증한 버전" not in old
    report = _render_checks(learning_checkpoints=1234, checkpoint_history_compared=True,
        ide_extension_releases=14, ide_extensions_published=3, extension_history_compared=True,
        student_key="990001", checkpoint_path="/private/secret", extension_id="private.marker")
    assert 'class="matched"' in report
    assert "검증한 버전 1,234건" in report and "보존 버전 대조 통과" in report
    assert "공식 제출 건수와 별도로 집계" in report
    assert "등록 VSIX 14건 중 배포 승인 3건" in report and "승인·철회 이력 대조 통과" in report
    assert "학생 기기의 설치 여부" in report
    assert report.count("<section>") == 3 and report.count("<dd>1건</dd>") == 6
    assert all(value not in report for value in ("990001", "/private/", "private.marker"))


def test_uncompared_ide_history_does_not_show_a_full_pass_even_with_zero_versions():
    report = _render_checks(learning_checkpoints=0, checkpoint_history_compared=False,
        ide_extension_releases=0, ide_extensions_published=0, extension_history_compared=False)
    assert 'class="partial"' in report and "최신 사본과 이력 대조 통과" not in report
    assert "검증한 버전 0건" in report and "보존 버전 대조 미확인" in report
    assert "등록 VSIX 0건 중 배포 승인 0건" in report and "승인·철회 이력 대조 미확인" in report


@pytest.mark.parametrize("invalid", [True, -1, 1.5, 2**63, None, "/private/990001/<script>"])
def test_ide_history_rejects_invalid_counts(invalid):
    report = _render_checks(learning_checkpoints=invalid, checkpoint_history_compared=True,
        ide_extension_releases=4, ide_extensions_published=invalid, extension_history_compared=True)
    assert 'class="partial"' in report and report.count("건수 확인 불가") == 2
    assert "/private" not in report and "990001" not in report and "<script" not in report
    assert "대조 통과" not in report


def test_ide_comparison_requires_boolean_confirmation_and_consistent_package_counts():
    report = _render_checks(learning_checkpoints=6, checkpoint_history_compared=1,
        ide_extension_releases=2, ide_extensions_published=3, extension_history_compared=True)
    assert 'class="partial"' in report and "보존 버전 대조 미확인" in report
    assert "건수 확인 불가" in report and "배포 승인 3건" not in report
    assert 'class="partial"' in _render_checks(learning_checkpoints=6)
    assert 'class="partial"' in _render_checks(ide_extension_releases=1, ide_extensions_published=1)


@pytest.mark.parametrize("code, action", [
    ("rubric_history_mismatch", "마지막 기준 등록·승인·평가 이후"),
    ("rubric_history_invalid", "수업과 루브릭 저장소를 함께 백업"),
    ("rubric_catalog_missing", "빈 저장소를 만들지 말고"),
    ("rubric_privacy_conflict", "파기 완료 후"),
    ("checkpoint_history_invalid", "Git 저장소"),
    ("checkpoint_history_mismatch", "마지막 저장·삭제 이후의 백업"),
    ("extension_history_invalid", "VSIX 원본"),
    ("extension_history_mismatch", "철회한 확장이 다시 배포되지 않도록"),
])
def test_history_failures_explain_next_steps_without_exposing_details(code, action):
    html = recovery_report.render(dict(ok=False, error=code, message="/private/990001/<script>"),
                                  "b" * 64, 0.0)
    assert 'class="stop"' in html and action in html and code in html
    assert "/private" not in html and "990001" not in html and "<script" not in html
    assert "대조 통과" not in html


def run(capsys, site, snapshot, target, *, compare=True, ok=False, pin=None):
    before = inventory(site.paths.root)
    args = ["rehearse-restore", snapshot["archive"], "--sha256", pin or snapshot["sha256"]]
    if target is not None:
        args += ["--report", str(target)]
    if compare:
        args.extend(["--compare-data-root", str(site.paths.root)])
    assert operations_cli.main(args) == (0 if ok else 1)
    encoded = capsys.readouterr().out
    response = json.loads(encoded)
    assert response["ok"] is ok
    if target and response.get("report_written"):
        assert target.stat().st_mode & 0o777 == 0o600
        assert response["rehearsal_seconds"] >= 0
        html = target.read_text(encoding="utf-8")
        assert "<script" not in html and "default-src 'none'" in html
        encoded += html
    for marker in ("990001", "come2201", "private marker", "bsub_", "result_", "assessment_path",
                   str(site.paths.root), snapshot["archive"], "never execute a backup"):
        assert marker not in encoded
    assert inventory(site.paths.root) == before
    return response


def test_rehearsal_blocks_older_copy_and_distinguishes_missing_receipts_results_and_publications(
        lesson, tmp_path, capsys):
    v1 = attempt(lesson.room, "a")
    grade(lesson.state, v1, 2)
    first = lesson.backup()
    unchanged = run(capsys, lesson, first, tmp_path / "matched.html", ok=True)
    assert "최신 사본과 이력 대조 통과" in (tmp_path / "matched.html").read_text()
    counts = unchanged["result"]["submission_comparison"]
    assert counts["receipts"] == counts["results"] == dict(backup=1, reference=1, missing=0, extra=0, changed=0)
    assert counts["published"]["reference"] == 0

    lesson.state.publish_bundle_result(v1)
    only_publication = run(capsys, lesson, first, tmp_path / "public.html")
    assert only_publication["error"] == "submission_history_mismatch"
    delta = only_publication["submission_comparison"]
    assert delta["results"] == counts["results"]
    assert delta["published"] == dict(backup=0, reference=1, missing=1, extra=0, changed=0)

    v2 = attempt(lesson.room, "b")
    grade(lesson.state, v2, 4)
    lesson.state.publish_bundle_result(v2)
    before = inventory(tmp_path)
    plain = run(capsys, lesson, first, None)
    assert before == inventory(tmp_path)
    older = run(capsys, lesson, first, tmp_path / "missing.html")
    assert older["error"] == "submission_history_mismatch"
    assert older["submission_comparison"] == plain["submission_comparison"]
    delta = older["submission_comparison"]
    assert delta["receipts"] == delta["results"] == dict(backup=1, reference=2, missing=1, extra=0, changed=0)
    assert delta["published"] == dict(backup=0, reference=2, missing=2, extra=0, changed=0)
    assert "복원 중단" in (tmp_path / "missing.html").read_text()
    latest = lesson.backup()
    run(capsys, lesson, latest, tmp_path / "latest.html", ok=True)


@pytest.mark.parametrize("change, metric, kind", [
    ("UPDATE bundle_submission_results SET score=0", "results", "changed"),
    ("UPDATE bundle_submission_results SET diagnostics_json='private marker'", "results", "changed"),
    ("UPDATE bundle_submission_results SET published_at=NULL", "published", "extra"),
    ("UPDATE bundle_submission_results SET published_at='2026-01-01T00:00:00Z'", "published", "changed"),
    ("UPDATE bundle_submission_requests SET source_digest='private marker'", None, None),
])
def test_no_false_pass_with_equal_counts(lesson, capsys, tmp_path, change, metric, kind):
    sid = attempt(lesson.room, "a")
    grade(lesson.state, sid, 2)
    lesson.state.publish_bundle_result(sid)
    snapshot = lesson.backup()
    with closing(sqlite3.connect(lesson.paths.database)) as db, db:
        db.execute(change)
    target = tmp_path / "changed.html"
    actual = run(capsys, lesson, snapshot, target)
    assert actual["error"] == "submission_history_mismatch"
    for name, row in actual["submission_comparison"].items():
        for field in ("missing", "extra", "changed"):
            assert row[field] == int(metric == name and field == kind)
    assert "0건이어도" in target.read_text()


def test_repository_history_matches_by_submission(tmp_path):
    state = PlatformStateStore(tmp_path / "repo.sqlite3")
    fixture = PlatformFixture(state)
    fixture.session()
    fixture.assignment()
    key = fixture.accepted().request.submission_id
    state.transition_submission(key, "queued", at=NOW)
    state.transition_submission(key, "running", at=NOW)
    state.record_graded_result(key, result_id="result", score=8, max_score=10, at=NOW)
    old = copy(state.database, tmp_path / "old")
    with closing(sqlite3.connect(state.database)) as db, db:
        db.execute("UPDATE submission_results SET score=9")
    with _offline(old) as left, _offline(state.database) as right:
        assert matching_counts(left)["results"]["backup"] == 1
        with pytest.raises(SubmissionHistoryMismatch) as e:
            check_students(left, right)
        assert e.value.summary["results"]["changed"] == 1


def test_missing_reference_or_mismatched_digest_has_no_counts(lesson, tmp_path, capsys):
    snapshot = lesson.backup()
    partial = tmp_path / "partial.html"
    receipt = run(capsys, lesson, snapshot, partial, compare=False, ok=True)
    assert receipt["result"]["submission_comparison"] is None
    assert "최신 제출 이력 확인 필요" in partial.read_text()
    report = tmp_path / "digest.html"
    error = run(capsys, lesson, snapshot, report, pin="0" * 64)
    assert error["error"] == "backup_digest_mismatch"
    assert "submission_comparison" not in error
    assert "누락 0건으로 해석할 수 없습니다" in report.read_text()


def test_only_new_reports_outside_the_reference_tree(lesson, tmp_path, capsys):
    snapshot = lesson.backup()
    output = tmp_path / "keep.html"
    output.write_text("untouched")
    pointer = tmp_path / "shortcut"
    pointer.symlink_to(lesson.paths.root, target_is_directory=True)
    for unsafe in (lesson.paths.root / "inside.html", pointer / "inside.html", output, tmp_path / "file.csv"):
        assert run(capsys, lesson, snapshot, unsafe)["error"] == "rehearsal_report_path"
    assert output.read_text() == "untouched"


def test_failure_to_write_is_not_a_success_or_a_lost_diagnosis(lesson, capsys, tmp_path, monkeypatch):
    snapshot = lesson.backup()
    def full(_):
        raise OSError("private marker")
    monkeypatch.setattr(operations_cli, "credential_output", full)
    target = tmp_path / "report.html"
    assert run(capsys, lesson, snapshot, target)["error"] == "rehearsal_report_write"
    attempt(lesson.room, "b")
    e = run(capsys, lesson, snapshot, target)
    assert not e["report_written"] and e["error"] == "submission_history_mismatch"
    assert e["submission_comparison"]["receipts"]["missing"] == 1
    assert not target.exists()
