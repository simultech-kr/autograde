"""Mac classroom boundaries using synthetic data only, without Chrome, Docker or an app."""
from base64 import b64encode
from hashlib import sha256
import io
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tarfile
from types import SimpleNamespace
from unittest.mock import Mock
from zipfile import ZipFile

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import prepare_portal_trial as prepare
    from scripts.portal_trial import trial
finally:
    sys.path.pop(0)


def download(path, name):
    return SimpleNamespace(suggested_filename=name, path=lambda: path)


@pytest.mark.parametrize("changed", [
    {"code": "python_runtime_unavailable"}, {"solution_score": 80}, {"negative_score": 20},
    {"negative_score": False}, {"tests_per_answer": 4}, {"tests_per_answer": "5"},
])
def test_installed_grading_requires_both_exact_scores_and_all_cases(changed):
    result = dict(code="ok", solution_score=100, negative_score=0, tests_per_answer=5)
    trial.verify_grading(result)
    with pytest.raises(trial.TrialError):
        trial.verify_grading(result | changed)


@pytest.mark.parametrize("reason, hint", [
    ("정답·오답 검증 실패 · sensitive_path", "임시 폴더"),
    ("정답·오답 점수 불일치", "오답 0점"),
])
def test_publisher_reports_only_fixed_grading_guidance(reason, hint):
    demo = Mock()
    demo.publish.side_effect = RuntimeError(reason)
    with pytest.raises(trial.StartupError, match=hint) as err:
        trial.publish_example(demo, 1, 2, 3, 4)
    assert err.value.issue == "grading_files" and "sensitive_path" not in str(err.value)
    demo.publish.assert_called_once_with(1, 2, 3, 4)


def test_publisher_does_not_mislabel_or_repeat_other_failures():
    demo = Mock()
    error = RuntimeError("unrelated failure")
    demo.publish.side_effect = [error, "lesson"]
    with pytest.raises(RuntimeError) as err:
        trial.publish_example(demo, 1, 2, 3, 4)
    assert err.value is error
    assert trial.publish_example(demo, 1, 2, 3, 4) == "lesson"
    assert demo.publish.call_count == 2


def test_export_separate_latest_and_best_without_overwriting(tmp_path):
    root = tmp_path.resolve()
    folder = root / "Autograde"
    source = root / "browser-blob"
    source.write_bytes(b"first" * 220000)
    item = download(source, "score.report.CSV")
    first = trial.export_file(item, folder)
    assert first == folder / "score.report.CSV"
    assert first.read_bytes() == source.read_bytes()
    source.write_bytes("최고점,100".encode())
    other = trial.export_file(item, folder)
    assert other == folder / "score.report-2.CSV"
    assert other.read_bytes() == source.read_bytes()
    assert first.read_bytes() == b"first" * 220000
    if os.name == "posix":
        assert folder.stat().st_mode & 0o077 == 0


@pytest.mark.parametrize("name", [
    "", ".hidden.txt", "..", "../grades.csv", "/tmp/file.zip", r"sub\file.py", "C:file.csv",
    "score\ncard.pdf", "학생" * 34 + ".zip", "guide.html.command", "script.js",
])
def test_export_refuses_invalid_name_before_reading(tmp_path, name):
    path = Mock(side_effect=AssertionError("must not access the browser file"))
    folder = tmp_path.resolve() / "Autograde"
    with pytest.raises(ValueError):
        trial.export_file(SimpleNamespace(suggested_filename=name, path=path), folder)
    path.assert_not_called()
    assert not folder.exists()


def test_missing_temporary_download_creates_no_empty_report(tmp_path):
    root = tmp_path.resolve()
    with pytest.raises((OSError, ValueError)):
        trial.export_file(download(root / "gone", "grades.csv"), root / "exports")
    assert not list((root / "exports").glob("*"))


@pytest.mark.skipif(os.name != "posix", reason="Mac link semantics")
def test_export_does_not_follow_folder_link_or_replace_file_link(tmp_path):
    root = tmp_path.resolve()
    external = root / "external"
    external.mkdir()
    file = external / "original"
    file.write_bytes(b"untouched")
    blob = root / "download"
    blob.write_bytes(b"practice")
    item = download(blob, "main.py")
    alias = root / "alias"
    alias.symlink_to(external, target_is_directory=True)
    with pytest.raises((OSError, ValueError)):
        trial.export_file(item, alias)
    assert not (external / "main.py").exists()
    with pytest.raises(ValueError):
        trial.export_file(item, alias / "subfolder")
    assert not (external / "subfolder").exists()
    folder = root / "exports"
    folder.mkdir()
    (folder / "main.py").symlink_to(file)
    assert trial.export_file(item, folder).read_bytes() == b"practice"
    assert (folder / "main.py").is_symlink() and file.read_bytes() == b"untouched"


@pytest.mark.parametrize("count,score,published,previous,latest,best", [
    (0, None, False, None, None, None),
    (1, None, False, None, None, None),
    (1, 0, True, None, 0, 0),
    (2, 100, False, 60, None, 60),
    (2, None, False, 0, None, 0),
    (2, 100, True, 60, 100, 100),
    (3, 60, True, 100, 60, 100),
    (4, 0, True, 100, 0, 100),
])
def test_scores_separate_pending_from_published_and_previous_best(count, score, published, previous, latest, best):
    state = Mock()
    state.list_bundle_dashboard_rows.return_value = [
        SimpleNamespace(student_key="990001", assignment_id="bicycle"),
        SimpleNamespace(student_key=trial.STUDENT, assignment_id="addition"),
        SimpleNamespace(student_key=trial.STUDENT, assignment_id="bicycle", submission_count=count,
                        latest_submission_id="receipt" if count else None, latest_score=score,
                        latest_published_at="2026-12-17T00:00:00Z" if published else None),
    ]
    state.get_bundle_previous_best.return_value = None if previous is None else {"score": previous}
    assert trial.score_of(state, "trial", "bicycle") == dict(attempts=count, latest=latest, best=best)
    state.list_bundle_dashboard_rows.assert_called_once_with(course_key="trial", assignment_id="bicycle")
    if count:
        state.get_bundle_previous_best.assert_called_once_with("receipt")
    else:
        state.get_bundle_previous_best.assert_not_called()


@pytest.fixture
def docker(monkeypatch):
    monkeypatch.delenv("DOCKER_HOST", raising=False)
    monkeypatch.setenv("DOCKER_CONTEXT", "before")
    command = Mock()
    monkeypatch.setattr(trial.subprocess, "check_output", command)
    return command


@pytest.mark.parametrize("endpoint,override", [
    ("tcp://example.invalid:2376", None),
    ("ssh://example.invalid", None),
    ("unix:///var/run/docker.sock", "tcp://example.invalid:2376"),
])
def test_remote_docker_never_queries_engine_or_image(docker, monkeypatch, endpoint, override):
    if override:
        monkeypatch.setenv("DOCKER_HOST", override)
    docker.side_effect = ["local", endpoint]
    with pytest.raises(trial.TrialError):
        trial.docker_check()
    assert all(c.args[0][1] == "context" for c in docker.call_args_list)


def test_local_docker_checks_pinned_image_and_architecture(docker):
    context = ["desktop-linux\n", "unix:///var/run/docker.sock", "linux"]
    docker.side_effect = [*context, "linux/amd64"]
    with pytest.raises(trial.TrialError):
        trial.docker_check()
    docker.side_effect = [*context, "linux/arm64"]
    trial.docker_check()
    assert os.environ["DOCKER_CONTEXT"] == "desktop-linux"
    assert docker.call_args.args[0][:4] == ["docker", "image", "inspect", trial.IMAGE]
    assert "@sha256:" in trial.IMAGE


def test_docker_failure_uses_presentable_message(docker):
    docker.side_effect = subprocess.TimeoutExpired(["private-value"], 12)
    with pytest.raises(trial.TrialError) as error:
        trial.docker_check()
    assert "Docker" in str(error.value) and "private-value" not in str(error.value)


def test_term_guide_distinguishes_local_restore_from_private_institution_transfer():
    html = (trial.RESOURCES / "guide.html").read_text(encoding="utf-8")
    panel = html.split('<section id="term-panel"', 1)[1].split('<div id="recovery"', 1)[0]
    local, transfer = panel.split('<details id="term-transfer">')
    assert 'id="term-save"' in local and "빈 모의 수업" in local and "일정도 유지" in local
    assert "학생 명단·제출물·점수는 제외" in local
    assert "학생에게 보내지 마세요" in transfer and "정답과 비공개 테스트" in transfer
    assert "교과목과 분반" in transfer and "이전 일정과 수강 권한은 옮겨지지" in transfer
    assert "비공개 초안" in transfer and "검증한 뒤 공개" in transfer
    actions = ["학기 ZIP 저장", "Python 학기 ZIP 가져오기", "과제 목록 확인", "선택한 과제 가져오기"]
    assert [transfer.index(step) for step in actions] == sorted(transfer.index(step) for step in actions)
    # Guidance only. Selecting or sending files belongs to the institution's authenticated UI.
    assert not re.search(r"<(?:form|input|button|script|a)\b|\b(?:href|src)=", transfer)


def test_offline_guide_csp_pins_exact_utf8_source():
    html = (trial.RESOURCES / "guide.html").read_text(encoding="utf-8")
    headers = trial.guide_headers(html)
    assert headers["Cache-Control"] == "no-store" and headers["Referrer-Policy"] == "no-referrer"
    csp = headers["Content-Security-Policy"]
    directives = dict(d.strip().split(" ", 1) for d in csp.split(";") if d.strip())
    for key in ("default-src", "base-uri", "form-action", "frame-ancestors"):
        assert directives[key] == "'none'"
    for kind in ("script", "style"):
        raw, = re.findall(fr"<{kind}>(.*?)</{kind}>", html, flags=re.S)
        if kind == "script":
            assert re.search("[가-힣]", raw)
        pin = b64encode(sha256(raw.encode("utf-8")).digest()).decode("ascii")
        assert directives[kind + "-src"] == "'sha256-" + pin + "'"
    changed = html.replace("<script>", "<script>/*한 글자*/", 1)
    assert trial.guide_headers(changed)["Content-Security-Policy"] != csp
    with pytest.raises(ValueError):
        trial.guide_headers(html + "<script>void 0</script>")


@pytest.mark.parametrize("bad", [prepare.KIT, prepare.TOOLS])
def test_bad_kit_or_acceptance_runner_stops_before_extraction(tmp_path, monkeypatch, bad):
    root = tmp_path.resolve()
    target = root / "runtime"
    for name, const in ((prepare.KIT, "KIT_PIN"), (prepare.TOOLS, "TOOLS_PIN")):
        raw = ("synthetic " + name).encode()
        monkeypatch.setattr(prepare, const, sha256(raw).hexdigest())
        (root / name).write_bytes(raw + (b"changed" if bad == name else b""))
    with pytest.raises(ValueError) as error:
        prepare.extract(root, target)
    assert bad in str(error.value) and not target.exists()


@pytest.mark.parametrize("stale", ["manifest", "helper", "file", None])
def test_mac_packaging_checks_launcher_pins_before_building_the_web_portal(tmp_path, monkeypatch, stale):
    root = tmp_path.resolve()
    manifest_name = ".autograde-source-manifest.json"
    module = b"print('demo')"

    def digest(raw):
        return sha256(raw).hexdigest()

    manifest = json.dumps({"demo.py": digest(module)}).encode()
    with tarfile.open(root / prepare.KIT, "w:gz") as archive:
        for name, raw in ((manifest_name, manifest), ("demo.py", b"changed" if stale == "file" else module)):
            entry = tarfile.TarInfo(str(prepare.SERVER / name))
            entry.size = len(raw)
            archive.addfile(entry, io.BytesIO(raw))
    pins = {manifest_name: digest(b"old" if stale == "manifest" else manifest)}
    with ZipFile(root / prepare.TOOLS, "w") as runner:
        for name in prepare.HELPERS:
            runner.writestr(name, name.encode())
            pins[name] = digest(b"old" if stale == "helper" else name.encode())
    monkeypatch.setattr(trial, "PINS", pins)
    monkeypatch.setattr(prepare, "KIT_PIN", digest((root / prepare.KIT).read_bytes()))
    monkeypatch.setattr(prepare, "TOOLS_PIN", digest((root / prepare.TOOLS).read_bytes()))
    if stale:
        with pytest.raises(trial.TrialError, match="수업 파일"):
            prepare.extract(root, root / "runtime")
    else:
        source = prepare.extract(root, root / "runtime")
        with pytest.raises(trial.TrialError, match="포털 빌드"):
            trial.verify_source(source)
        build_id = source / "web/.next/BUILD_ID"
        build_id.parent.mkdir(parents=True)
        build_id.write_text("synthetic")
        trial.verify_source(source)


NOW = "2026-12-17T00:00:00Z"
SAMPLES = {"partial": "partial code", "solution": "solution code"}


def exercise(key, **changes):
    return dict(assignment_id=key, title="두 수의 합", practice_zip=True, web_submission_revision="private",
                environment_package="python-3.12", due_at=None) | changes


def receipt(key, **changes):
    return dict(assignment_id=key, version=2, score=60, max_score=100, published_at=NOW, previous_best_score=100,
                previous_best_max_score=100, state="published", submission_id="private") | changes


@pytest.mark.parametrize("changes,ready", [
    ({}, True), ({"previous_best_score": 20}, False), ({"previous_best_max_score": None}, False),
    ({"published_at": None}, False), ({"score": 60}, False), ({"version": 1}, False),
    ({"state": "queued"}, False), ({"state": "infra_failed"}, False),
])
def test_recommended_third_example_only_after_two_matching_public_results(changes, ready):
    picker = trial.AssignmentPicker("bicycle")
    before = receipt("bicycle", version=1, submission_id="bsub_first", score=60)
    current = receipt("bicycle", submission_id="bsub_next", score=100, previous_best_score=60) | changes
    state = dict(assignments=[exercise("bicycle")], latest=[current], history=[before, current])
    sample = picker.project(state, NOW, SAMPLES)
    assert sample["thirdExample"] is ready
    assert sample["partial"] == "partial code" + ("\n# 세 번째 제출\n" if ready else "")
    assert SAMPLES == {"partial": "partial code", "solution": "solution code"}
    state["history"] = []
    assert not picker.project(state, NOW, SAMPLES)["thirdExample"]


def test_picker_keeps_server_numbers_instead_of_renumbering_filtered_choices():
    picker = trial.AssignmentPicker("bicycle")
    tasks = [exercise("bicycle", title_context="과제 37 · 마감일 미설정"),
             exercise("addition", title_context="과제 101 · 마감일 미설정")]
    start = picker.project(dict(assignments=tasks, latest=[]), NOW, SAMPLES)
    assert {row["title"] for row in start["assignments"]} == {
        "과제 37 · 두 수의 합 · 마감일 미설정", "과제 101 · 두 수의 합 · 마감일 미설정"}


def test_switch_is_by_release_never_by_title_or_course_order():
    picker = trial.AssignmentPicker("bicycle")
    tasks = [exercise(key, title_context="마감일 미설정 · 과제 구분 " + key)
             for key in ("bicycle", "addition")]
    overview = dict(assignments=tasks, latest=[receipt("bicycle")])
    start = picker.project(overview, NOW, SAMPLES)
    first, second = start["assignments"]
    assert first["title"] != second["title"] and start["selected"] == first["token"]
    assert start["partial"] == SAMPLES["partial"] and start["latest"] == 60 and start["best"] == 100
    assert not any(value in repr(start) for value in ("private", "bicycle", "addition"))
    tasks.reverse()
    changed = picker.project(overview, NOW, SAMPLES, select=second["token"])
    assert changed["assignments"] == start["assignments"]
    assert changed["solution"] == changed["partial"] == ""
    assert changed["attempts"] == 0 and changed["latest"] is changed["best"] is None
    for action in SAMPLES:
        with pytest.raises(trial.TrialError):
            picker.require(action)
    assert picker.require("student") == "addition"
    overview["latest"].append(receipt("addition", score=0, previous_best_score=None))
    assert picker.project(overview, NOW, SAMPLES)["best"] == 0
    tasks.pop(0)
    for token in (None, second["token"], "bicycle", "../downloads"):
        removed = picker.project(overview, NOW, SAMPLES, select=token)
        assert removed["selected"] is removed["latest"] is removed["best"] is None
        assert removed["solution"] == ""
        for action in ("teacher", "student", "downloads", "partial", "solution"):
            with pytest.raises(trial.TrialError):
                picker.require(action)


@pytest.mark.parametrize("block", [{"due_at": NOW}, {"practice_zip": False}, {"web_submission_revision": None}])
def test_revocation_blocks_existing_student_tab_and_sample_injection(block):
    picker = trial.AssignmentPicker("bicycle")
    task = exercise("bicycle")
    overview = dict(assignments=[task, exercise("cpp", environment_package="cpp"), exercise("../not-a-task")], latest=[])
    before = picker.project(overview, NOW, SAMPLES)
    assert picker.require("student") == "bicycle"
    task.update(block)
    after = picker.project(overview, NOW, SAMPLES, select=before["selected"])
    item, = after["assignments"]
    assert not item["ready"] and after["partial"] == after["solution"] == ""
    assert picker.require("downloads") == picker.require("teacher") == "bicycle"
    for action in ("student", "solution", "partial"):
        with pytest.raises(trial.TrialError):
            picker.require(action)


@pytest.mark.parametrize("state,label,fast", [
    ("received", "제출 접수", True), ("accepted", "제출 접수", True),
    ("queued", "채점 대기", True), ("running", "채점 중", True),
    ("graded", "채점 완료 · 공개 대기", False), ("result_pending", "채점 완료 · 공개 대기", False),
    ("infra_failed", "서버 처리 오류", False), ("assessment_failed", "채점 설정 확인 필요", False),
    ("failed", "처리 오류", False), ("rejected", "제출 확인 필요", False),
    ("private-state", "결과 확인 필요", False),
])
def test_only_active_submissions_poll_fast_and_no_unreleased_scores_are_projected(state, label, fast):
    # Even a stale timestamp or residual score on an unready row cannot disclose the latest mark.
    pending = receipt("bicycle", state=state, previous_best_score=0, max_score=123, failure_code="private")
    result = trial.public_score(pending)
    assert result["gradeLabel"] == label and result["grading"] is fast
    assert result["attempts"] == 2 and result["latest"] is None
    assert result["best"] == 0 and result["maxScore"] == 100
    assert result["resultHint"] and "private" not in repr(result)


def test_interrupted_grade_keeps_official_receipt_and_no_automatic_retry_promise():
    result = trial.public_score(receipt("bicycle", published_at=None, state="infra_failed", grading_interrupted=True))
    assert result["gradeLabel"] == "채점 중단 · 접수 유지"
    assert "자동으로 재개되지 않습니다" in result["resultHint"]
    assert result["latest"] is None and not result["grading"]


@pytest.mark.parametrize("invalid", [
    dict(published_at=None), dict(score=None), dict(score=-1), dict(score=101),
    dict(score=True), dict(score=float("nan")), dict(max_score=float("inf")),
])
def test_unavailable_score_never_shown_as_published_or_in_progress(invalid):
    result = trial.public_score(receipt("addition", previous_best_score=105, **invalid))
    assert result["latest"] is result["best"] is result["maxScore"] is None
    assert result["gradeLabel"] == "결과 확인 필요" and not result["grading"]


def test_score_only_results_and_task_switches_reset_all_public_guidance():
    picker = trial.AssignmentPicker("bicycle")
    overview = dict(assignments=[exercise("bicycle"), exercise("addition")],
                    latest=[receipt("bicycle", score=0, feedback_policy="score_only")])
    result = picker.project(overview, NOW, SAMPLES)
    assert result["latest"] == 0 and result["best"] == 100
    assert result["gradeLabel"] == "결과 공개" and "점수만 공개" in result["resultHint"]
    assert not result["grading"]
    overview["latest"][0]["feedback_policy"] = "details_allowed"
    assert not picker.project(overview, NOW, SAMPLES)["resultHint"]
    blank = picker.project(overview, NOW, SAMPLES, select=result["assignments"][1]["token"])
    assert blank["gradeLabel"] == blank["resultHint"] == "" and blank["attempts"] == 0
    assert blank["latest"] is blank["best"] is None and not blank["grading"]


def test_receipt_shortcuts_use_the_adjacent_release_attempt_not_best_or_order():
    ui = trial.Portals.__new__(trial.Portals)
    ui.picker = trial.AssignmentPicker("bicycle")
    base = "https://127.0.0.1/courses/py101/instructor"
    ui.room = dict(base=base)
    current = receipt("bicycle", version=3, submission_id="bsub_latest", previous_best_id="bsub_best",
                      feedback_policy="score_only", code_version="same")
    before = receipt("bicycle", submission_id="bsub_second", code_version="same", score=0)
    history = [receipt("addition", submission_id="bsub_other"), current,
               receipt("bicycle", version=1, submission_id="bsub_best", score=100), before]
    overview = dict(assignments=[exercise("bicycle"), exercise("addition")], latest=[current], history=history)
    page = ui.picker.project(overview, NOW, SAMPLES)
    assert page["canReview"] and page["canCompare"] and "bsub_" not in repr(page)
    assert ui.destination("review-latest") == (base + "/submissions/bsub_latest", "bicycle")
    assert ui.destination("review-compare") == (base + "/submissions/bsub_latest/compare/bsub_second", "bicycle")
    history.pop()
    truncated = ui.picker.project(overview, NOW, SAMPLES)
    assert truncated["canReview"] and not truncated["canCompare"]
    switched = ui.picker.project(overview, NOW, SAMPLES, select=page["assignments"][1]["token"])
    assert not switched["canReview"] and not switched["canCompare"]
    for action in trial.RECEIPT_ACTIONS:
        with pytest.raises(trial.TrialError):
            ui.destination(action)


@pytest.mark.parametrize("bad", [
    {"published_at": None}, {"state": "graded"}, {"state": "running"}, {"score": 101},
    {"submission_id": "bsub_../x"}, {"submission_id": "bsub_wrong/target"}, {"version": True},
])
def test_invalid_or_nonpublic_receipts_never_enable_review(bad):
    first = receipt("bike", version=1, submission_id="bsub_one")
    second = receipt("bike", submission_id="bsub_two")
    assert not trial.review_paths(second | bad, [first])
    assert "review-compare" not in trial.review_paths(second, [first | bad])


def test_cafe_guide_does_not_transfer_samples_to_another_task_or_recommend_a_third_attempt():
    picker = trial.AssignmentPicker("bike")
    original = exercise("original")
    other = exercise("other")
    state = dict(assignments=[exercise("bike"), original, other],
                 latest=[receipt("original", score=100, previous_best_score=60, submission_id="bsub_current")],
                 history=[receipt("original", version=1, submission_id="bsub_last")])
    examples = dict(preset="python-cafe-01-functions", starter="starter", partial="attempt", solution="revised")
    resolve = Mock(side_effect=lambda key: examples if key == "original" else None)

    def show(token=None):
        return picker.project(state, NOW, SAMPLES, select=token, resolve_cafe=resolve)

    _, first, second = show()["assignments"]
    resolve.assert_not_called()
    selected = show(first["token"])
    assert selected["cafe"] == examples["preset"] and selected["solution"] == "revised"
    assert selected["canCompare"] and not selected["thirdExample"] and selected["partial"] == "attempt"
    assert picker.require("solution") == "original"
    for name in ("starter", "preset"):
        assert name not in selected
    for row in selected["assignments"]:
        assert "solution" not in row and "partial" not in row
    assert not show(second["token"])["solution"]
    with pytest.raises(trial.TrialError):
        picker.require("partial")
    show(first["token"])
    original["practice_zip"] = False
    resolve.reset_mock()
    revoked = show()
    assert revoked["cafe"] is None and not revoked["solution"] and not revoked["partial"]
    resolve.assert_not_called()
    with pytest.raises(trial.TrialError):
        picker.require("solution")


@pytest.mark.parametrize("change", ["student", "result", "permissions", "selection"])
def test_example_click_bound_to_viewed_assignment_attempt_and_fresh_faculty_access(change):
    ui = trial.Portals.__new__(trial.Portals)
    ui.picker = trial.AssignmentPicker("bike")
    task = exercise("cafe")
    overview = dict(assignments=[exercise("bike"), task], latest=[])
    ui.room = dict(view=lambda: (overview, NOW), samples=SAMPLES)
    ui.guide_url = "https://127.0.0.1/local-class-guide"
    ui.guide = Mock(url=ui.guide_url, main_frame=object(), is_closed=Mock(return_value=False))
    ui.display, ui.catalog_error = dict(stage="ready"), ""
    ui.commands = trial.queue.SimpleQueue()
    ui.profiles = dict(guide=SimpleNamespace(pages=[ui.guide]))
    ui.example, ui.open_guide = Mock(), Mock()
    ui.resolve_cafe = Mock(return_value=dict(preset="python-cafe-02-validation", starter="x", **SAMPLES))
    ui.refresh()
    token = ui.picker.tokens["cafe"]
    ui.refresh(select=token)
    source = {"page": ui.guide, "frame": ui.guide.main_frame}
    for invalid in (None, "cafe", ["cafe", 0], [token, 1], [token, False], [token, "print(1)"]):
        with pytest.raises(ValueError):
            ui.action(source, "solution", invalid)
    ui.action(source, "solution", [token, 0])
    if change == "student":
        task["web_submission_revision"] = None
    elif change == "result":
        overview["latest"].append(receipt("cafe", version=1))
    elif change == "selection":
        ui.refresh(select=ui.picker.tokens["bike"])
    else:
        ui.resolve_cafe.return_value = None
    assert ui.step() and ui.display["message"]
    ui.example.assert_not_called()


def test_receipt_bridge_rechecks_selection_version_and_identity_before_navigation():
    ui = trial.Portals.__new__(trial.Portals)
    ui.picker = trial.AssignmentPicker("bike")
    current = receipt("bike", version=2, submission_id="bsub_two")
    prior = receipt("bike", version=1, submission_id="bsub_one")
    overview = dict(assignments=[exercise("bike")], latest=[current], history=[prior, current])
    ui.room = dict(view=lambda: (overview, NOW), samples=SAMPLES)
    ui.guide_url = "https://127.0.0.1/local-class-guide"
    ui.guide = Mock(url=ui.guide_url, main_frame=object(), is_closed=Mock(return_value=False))
    ui.display, ui.catalog_error = dict(stage="ready"), ""
    ui.commands = trial.queue.SimpleQueue()
    ui.profiles = dict(guide=SimpleNamespace(pages=[ui.guide]))
    ui.open_role, ui.open_guide = Mock(), Mock()
    ui.refresh()
    source = {"page": ui.guide, "frame": ui.guide.main_frame}
    token = ui.display["selected"]
    for invalid in (None, "bsub_two", ["bike", 2], [token, 1], [token, 2.0]):
        with pytest.raises(ValueError):
            ui.action(source, "review-compare", invalid)
    ui.action(source, "review-compare", [token, 2])
    assert ui.step()
    ui.open_role.assert_called_once_with("review-compare")
    ui.action(source, "review-latest", [token, 2])
    current.update(version=3, submission_id="bsub_three")
    assert ui.step() and "바뀌었습니다" in ui.display["message"]
    assert ui.open_role.call_count == 1 and "bsub_" not in repr(ui.display)


@pytest.fixture
def class_session(monkeypatch):
    ui = trial.Portals.__new__(trial.Portals)
    ui.picker = trial.AssignmentPicker("bike")
    overview = dict(assignments=[exercise("bike"), exercise("other")], latest=[])
    cohort = Mock()
    cohort.snapshot.return_value = {"stage": "idle"}
    ui.room = dict(view=lambda: (overview, NOW), assignment="bike", samples=SAMPLES,
                   base="https://127.0.0.1:1234/base", cohort=cohort)
    ui.guide_url = "https://127.0.0.1:1234/local-class-guide"
    ui.guide = Mock(url=ui.guide_url, main_frame=object(), is_closed=Mock(return_value=False))
    ui.display, ui.catalog_error = dict(stage="ready"), ""
    ui.commands = trial.queue.SimpleQueue()
    ui.profiles = dict(guide=SimpleNamespace(pages=[ui.guide]))
    ui.open_role, ui.open_guide = Mock(), Mock()
    ui.faculty_context = Mock(return_value=({}, []))
    ui.shelf = Mock()
    summary = Mock(return_value=dict(focus=3, teachable=True))
    monkeypatch.setattr(trial, "class_summary", summary)
    ui.refresh()
    return ui, overview, summary, {"page": ui.guide, "frame": ui.guide.main_frame}


def test_class_bridge_rejects_non_guide_frames_and_wrong_focus(class_session):
    ui, _, _, source = class_session
    token = ui.display["selected"]
    for invalid in (None, "bike", ["bike", 3], [token, 2], [token, 3.0], [token, True], [token, "3"]):
        with pytest.raises(ValueError):
            ui.action(source, "class-lesson", invalid)
    with pytest.raises(ValueError):
        ui.action({**source, "frame": object()}, "class-start", [token, None])
    assert ui.commands.empty()
    assert ui.destination("class-lesson")[0].endswith("/bike/teach/3")


def test_class_queued_focus_does_not_open_a_different_topic(class_session):
    ui, _, summary, source = class_session
    ui.action(source, "class-lesson", [ui.display["selected"], 3])
    summary.return_value = dict(focus=0, teachable=True)
    assert ui.step() and "바뀌었습니다" in ui.display["message"]
    ui.open_role.assert_not_called()
    assert ui.destination("class-lesson")[0].endswith("/bike/teach/precheck")


@pytest.mark.parametrize("change", ["revoked", "withdrawn", "closed", "switched", "started"])
def test_class_start_revalidates_before_submitting(class_session, change):
    ui, overview, summary, source = class_session
    ui.action(source, "class-start", [ui.display["selected"], None])
    if change == "revoked":
        summary.return_value = None
    elif change == "withdrawn":
        overview["assignments"].pop(0)
    elif change == "closed":
        overview["assignments"][0].update(due_at=NOW)
    elif change == "switched":
        ui.refresh(select=ui.picker.tokens["other"])
    else:
        ui.room["cohort"].snapshot.return_value = dict(stage="running")
    assert ui.step()
    ui.room["cohort"].start.assert_not_called()
    if change in ("revoked", "withdrawn"):
        assert ui.display["classSummary"] is None and ui.display["cohortStage"] is None
    if change == "switched":
        with pytest.raises(trial.TrialError):
            ui.action(source, "class-start", [ui.display["selected"], None])


def test_trial_read_failure_clears_scores_code_and_authorization_without_internal_error():
    view = Mock(return_value=(dict(assignments=[exercise("bicycle")], latest=[receipt("bicycle")]), NOW))
    ui = trial.Portals.__new__(trial.Portals)
    ui.room = dict(view=view, samples=SAMPLES, base="https://127.0.0.1/instructor")
    ui.guide, ui.catalog_error, ui.display = None, "", {}
    ui.profiles = {}
    ui.picker = trial.AssignmentPicker("bicycle")
    ui.refresh()
    assert ui.display["latest"] == 60 and ui.display["solution"]
    view.side_effect = RuntimeError("private")
    ui.refresh()
    assert "private" not in str(ui.display)
    assert ui.display["assignments"] == [] and ui.display["selected"] is None
    assert ui.display["latest"] is ui.display["best"] is None and ui.display["solution"] == ""
    with pytest.raises(trial.TrialError):
        ui.destination("student")
    view.side_effect = None
    ui.refresh(announce=True)
    assert len(ui.display["assignments"]) == 1 and ui.display["selected"] is None


def test_expiry_does_not_auto_login_or_reuse_editor_bound_to_old_session():
    ui = trial.Portals.__new__(trial.Portals)
    ui.picker = trial.AssignmentPicker("bicycle")
    valid = {"assignments": [exercise("bicycle")], "latest": [receipt("bicycle")]}, NOW
    view = Mock(side_effect=[valid, trial.TrialLoginExpired("expired"), trial.TrialLoginExpired("expired"), valid])
    login = Mock(return_value="synthetic=fresh")
    ui.room = dict(view=view, samples=SAMPLES, login={"student": login}, origin="https://127.0.0.1")
    ui.guide, ui.catalog_error, ui.display = None, "", {}
    ui.profiles = {}
    ui.profiles["student"] = Mock()
    old = Mock()
    ui.tabs = {("student", "bicycle"): old, ("teacher", "bicycle"): Mock()}
    ui.refresh()
    ui.refresh()
    login.assert_not_called()
    assert ui.display["assignments"] == [] and ui.display["latest"] is None
    ui.refresh(announce=True)
    login.assert_called_once_with()
    ui.profiles["student"].add_cookies.assert_called_once()
    assert "synthetic" not in str(ui.display)
    assert ui.display["assignments"] and ui.display["selected"] is None
    assert list(ui.tabs) == [("teacher", "bicycle")]
    old.close.assert_not_called()


def test_selection_bridge_rejects_raw_identifiers_unlisted_values_and_foreign_frames():
    ui = trial.Portals.__new__(trial.Portals)
    ui.guide_url = "https://127.0.0.1/local-class-guide"
    ui.guide = SimpleNamespace(url=ui.guide_url, main_frame=object())
    ui.commands = trial.queue.SimpleQueue()
    ui.display = dict(assignments=[dict(token="shown")])
    source = {"page": ui.guide, "frame": ui.guide.main_frame}
    for sender, event, token in [
        (source, "select", "bicycle"), (source, "select", "unknown"), (source, "select", None),
        (source, "teacher", "shown"), (source, "launch", None),
        (source | {"frame": object()}, "select", "shown"), (source | {"page": object()}, "student", None),
    ]:
        with pytest.raises(ValueError):
            ui.action(sender, event, token)
    assert ui.commands.empty()
    ui.action(source, "select", "shown")
    assert ui.commands.get_nowait() == ("select", "shown")


@pytest.mark.parametrize("outputs, issue", [
    ([FileNotFoundError("unsafe-details")], "docker_cli"),
    (["bad context"], "docker_context"),
    (["desktop-linux", "ssh://remote.invalid"], "docker_context"),
    (["desktop-linux", "unix:///local", subprocess.TimeoutExpired(["unsafe-details"], 12)], "docker_engine"),
    (["desktop-linux", "unix:///local", "windows"], "docker_context"),
    (["desktop-linux", "unix:///local", "linux", subprocess.CalledProcessError(1, "unsafe-details")], "docker_image"),
    (["desktop-linux", "unix:///local", "linux", "linux/amd64"], "docker_arch"),
])
def test_recovery_distinguishes_engine_from_image_without_mutation(docker, outputs, issue):
    docker.side_effect = outputs
    with pytest.raises(trial.StartupError) as error:
        trial.docker_check()
    assert error.value.issue == issue
    assert "unsafe-details" not in str(error.value)
    for call in docker.call_args_list:
        assert call.args[0][1] in ("info", "context", "image")
        if call.args[0][1] == "image":
            assert call.args[0][2:4] == ["inspect", trial.IMAGE]
        assert 0 < call.kwargs["timeout"] <= 12
        assert call.kwargs["stdin"] == subprocess.DEVNULL


@pytest.mark.parametrize("version, allowed", [
    ("v24.14.9", False), ("v24.15.0", True), ("v25.1.0", False),
    ("v26.0.0", True), ("v26.13.1", True), ("v27.0.0", False), ("v26.4.2-preview", False),
])
def test_portal_startup_checks_the_pinned_node_ranges_without_installing(monkeypatch, version, allowed):
    command = Mock(side_effect=[version, "nginx"])
    monkeypatch.setattr(trial.subprocess, "check_output", command)
    if allowed:
        trial.check_tools()
        assert [x.args[0] for x in command.call_args_list] == [
            ["node", "--version"], ["nginx", "-v"]]
    else:
        with pytest.raises(trial.StartupError) as error:
            trial.check_tools()
        assert error.value.issue == "node" and command.call_count == 1


@pytest.mark.parametrize("index, issue", [(0, "node"), (1, "nginx")])
def test_unavailable_tool_identified_without_leaking_output(monkeypatch, index, issue):
    monkeypatch.setattr(trial.subprocess, "check_output", Mock(
        side_effect=["v26.13.1", "nginx"][:index] + [OSError("private-path")]))
    with pytest.raises(trial.StartupError) as failure:
        trial.check_tools()
    assert failure.value.issue == issue and "private-path" not in str(failure.value)


def test_offline_path_refuses_symlinks_and_unverified_bytes_before_unpacking(tmp_path, monkeypatch):
    import zipfile
    monkeypatch.setattr(zipfile, "ZipFile", Mock(side_effect=AssertionError("not verified")))
    source = tmp_path.resolve()
    archive = source / "release/Autograde-Python-Lab.zip"
    archive.parent.mkdir()
    outside = source / "other.zip"
    outside.write_bytes(b"PK incomplete")
    for mode in ("missing", "link", "corrupt"):
        if mode == "link":
            archive.symlink_to(outside)
        if mode == "corrupt":
            archive.unlink()
            archive.write_bytes(outside.read_bytes())
        with pytest.raises(trial.StartupError) as error:
            trial.offline_page(source)
        assert error.value.issue == "practice_files"
        assert str(source) not in str(error.value)
    zipfile.ZipFile.assert_not_called()


def test_command_reader_handles_parent_exit_and_normal_commands(monkeypatch):
    for incoming, expected in [(b"", ["finish"]), (b"show\nfinish\nshow\n", ["show", "finish"]),
                               (b"review-exit\nshow-guide\n", ["review-exit", "show-guide", "finish"]),
                               (b"ignore\nshow\n", ["show", "finish"])]:
        read, write = os.pipe()
        with os.fdopen(read, "rb") as pipe:
            monkeypatch.setattr(sys, "stdin", pipe)
            with os.fdopen(write, "wb") as out:
                out.write(incoming)
            commands = trial.queue.SimpleQueue()
            trial.command_reader(commands)
            assert [commands.get_nowait() for _ in expected] == expected
            assert commands.empty() and not pipe.closed


@pytest.mark.parametrize("command,should_reconnect", [("show", True), ("finish", False)])
def test_reopen_requires_a_new_explicit_action_and_keeps_original_deadline(monkeypatch, command, should_reconnect):
    events = []
    commands = trial.queue.SimpleQueue()
    for event in ("show-guide", "review-exit", ("finish-guide", None), ("term", "restore"), command):
        commands.put(event)
    monkeypatch.setattr(trial, "time", SimpleNamespace(monotonic=lambda: 125, time=lambda: 920))
    monkeypatch.setattr(trial, "report", events.append)
    assert trial.wait_for_reopen(commands, (10, 800), failed=True) is should_reconnect
    assert events == ["RESUME_FAILED 180"] and commands.empty()


@pytest.mark.parametrize("monotonic,wall", [(301, 0), (0, 301), (301, -50), (0, 300)])
def test_elapsed_recovery_cannot_reopen_after_sleep_or_clock_change(monkeypatch, monotonic, wall):
    commands = trial.queue.SimpleQueue()
    commands.put("show")
    monkeypatch.setattr(trial, "time", SimpleNamespace(monotonic=lambda: monotonic, time=lambda: wall))
    assert not trial.wait_for_reopen(commands, (0, 0), failed=False)


def test_expiry_during_a_wait_still_prevents_reopening(monkeypatch):
    commands = trial.queue.SimpleQueue()
    commands.put("show")
    ticks = iter((299.9,))
    monkeypatch.setattr(trial, "time", SimpleNamespace(monotonic=lambda: next(ticks, 300.1), time=lambda: 299))
    assert not trial.wait_for_reopen(commands, (0, 0), failed=False)
