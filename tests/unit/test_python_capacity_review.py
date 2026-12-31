"""Offline Python classroom planning report, independent of installed kit and student data."""
import json
from pathlib import Path
import runpy
import subprocess
import sys

import pytest


SCRIPT = Path(__file__).resolve().parents[2] / "scripts/python_capacity_review.py"
review = runpy.run_path(str(SCRIPT))
render = review["render_comparison"]


def seconds(p95, peak):
    return {"p95": p95, "max": peak}


def sample(workers, web=True, students=21):
    n = students
    more = workers > 4
    key = "web_capacity" if web else "capacity"
    metrics = dict(students=n, workers=workers, submissions=2*n, portal_results=2*n,
                   replays=2*((n+4)//5), improved=(n+1)//2, regressed=n//2, verified_exports=2,
                   previous_verified=n, verified_logouts=n, setup_seconds=seconds(2.5, 3),
                   retries=dict(web_429=1, api_429=2, api_busy=3, result=0, catalog=1))
    if web:
        metrics.update(retries=dict(web_429=3, web_busy=2), practice_downloads=n, web_submissions=2*n,
                       ide_claims=0, cross_student_denials=1, practice_seconds=seconds(.5, .7))
    phases = {}
    for wave in ("first", "final"):
        metrics[wave + "_receipt_seconds"] = seconds(.5, 1)
        metrics[wave + "_result_seconds"] = seconds(11, 12) if more else seconds(14, 16)
        if web:
            metrics[wave + "_visible_seconds"] = seconds(13, 15) if more else seconds(17, 18)
        phases[wave] = dict(
            submissions=n, receipt_to_running_seconds=seconds(7, 8) if more else seconds(12, 14),
            running_to_graded_seconds=seconds(4, 5) if more else seconds(2, 3),
            graded_to_publication_seconds=seconds(.1, .2),
            receipt_to_publication_seconds=metrics[wave + "_result_seconds"].copy())
    checks = dict.fromkeys(("runtime repeat_install css_failure api_failure readiness probe mfa export "
                            "scores backup tls_cli preview delivery phases worker_count").split(), True)
    checks[key] = True
    run = {"scenario": "fresh", "seconds": 142.5, "passed": True, "checks": checks, "phases": phases, key: metrics}
    return dict(schema="autograde.institution-rehearsal.v1", passed=True, synthetic=True,
                production_approved=False, started_utc="2026-12-17T08:00:00+00:00",
                os="Darwin", arch="arm64", python="3.12.7", image_platform="linux/arm64",
                kit_sha256="a"*64, runner_sha256="b"*64, image_sha256="c"*64, runs=[run])


@pytest.mark.parametrize("n", (20, 21, 60))
def test_show_students_visible_wait_and_the_cost_of_more_workers(n):
    doc = render(sample(4, students=n), sample(8, students=n))
    assert f"모의 학생 {n}명" in doc and f"{(95*n+99)//100}번째 기록" in doc
    assert "4.000초 단축" in doc and "5.000초 단축" in doc and "2.000초 증가" in doc
    assert "채점 대기" in doc and "과제 준비와 채점" in doc and "점수 공개 처리" in doc
    assert "실습 ZIP 받기" in doc and "수업 준비" in doc
    assert "4개에서 5회, 8개에서 5회" in doc
    assert "<script" not in doc and "https://" not in doc and "default-src 'none'" in doc


def test_only_pair_ide_with_ide_and_label_its_measurement_boundary():
    left, right = sample(4, False), sample(8, False)
    doc = render(left, right)
    assert "3.000초 단축" in doc and "IDE API" in doc and "4개에서 7회" in doc
    assert "포털 점수 확인" not in doc and "시점은 측정하지 않았습니다" in doc
    both = render(sample(4), sample(8), ide_baseline=left, ide_candidate=right)
    assert "학생 웹" in both and "IDE API" in both and both.count("<table>") == 6
    with pytest.raises(ValueError):
        render(sample(4), right)
    with pytest.raises(ValueError):
        render(sample(4), sample(8), ide_baseline=right, ide_candidate=left)
    with pytest.raises(ValueError):
        render(sample(4), sample(8), ide_baseline=left, ide_candidate=None)


@pytest.mark.parametrize("key,value", [
    ("passed", 1), ("synthetic", False), ("production_approved", True), ("started_utc", "bad"),
    ("image_sha256", "d"*64), ("kit_sha256", "d"*64), ("runner_sha256", "d"*64),
    ("arch", "x86_64"), ("image_platform", "linux/amd64"), ("python", "3.12.6"),
    ("os", "Ubuntu"), ("runs", []), ("credential", "private"),
])
def test_only_match_complete_and_comparable_runs(key, value):
    with pytest.raises(ValueError):
        render(sample(4), {**sample(8), key: value})


@pytest.mark.parametrize("mutation", [
    lambda r: r.update(scenario="upgrade"),
    lambda r: r["checks"].pop("worker_count"),
    lambda r: r["checks"].pop("phases"),
    lambda r: r["checks"].update(web_capacity=False),
    lambda r: r["checks"].update(capacity=True),
    lambda r: r["checks"].update(scores=1),
    lambda r: r.update(capacity={}),
    lambda r: r["web_capacity"].update(verified_logouts=0),
    lambda r: r["web_capacity"].update(workers=4),
    lambda r: r["web_capacity"].update(workers=True),
    lambda r: r["web_capacity"].update(workers=17),
    lambda r: r["web_capacity"].update(retries={"web_busy": 0}),
    lambda r: r["web_capacity"].update(cross_student_denials=0),
    lambda r: r["web_capacity"].update(first_visible_seconds=seconds(10, 12)),
    lambda r: r["phases"].pop("first"),
    lambda r: r["phases"]["final"].update(submissions=19),
    lambda r: r["phases"]["first"].update(receipt_to_publication_seconds=seconds(10, 12)),
    lambda r: r["phases"]["first"].update(receipt_to_running_seconds=seconds(12, 12)),
    lambda r: r["phases"]["first"].update(receipt_to_running_seconds=seconds(2, 3)),
    lambda r: r["phases"]["first"].update(receipt_to_running_seconds=seconds(8, 7)),
    lambda r: r["phases"]["first"].update(graded_to_publication_seconds=seconds(.03, float("inf"))),
    lambda r: r["phases"]["first"].update(graded_to_publication_seconds=seconds(float("nan"), 1)),
    lambda r: r["phases"]["first"].update(graded_to_publication_seconds=seconds(.1234, .2)),
    lambda r: r["phases"]["first"].update(graded_to_publication_seconds=seconds(True, 1)),
])
def test_reject_missing_invalid_or_inconsistent_aggregates(mutation):
    bad = sample(8)
    mutation(bad["runs"][0])
    with pytest.raises(ValueError):
        render(sample(4), bad)


def test_untrusted_platform_string_and_check_names_are_never_rendered():
    a, b = sample(1), sample(16)
    for report in (a, b):
        report["os"] = "<script>private</script>"
        report["runs"][0]["checks"]["<img src=private>"] = True
    assert "private" not in render(a, b)


def _clean(workers, web=True):
    report = sample(workers, web)
    metrics = report["runs"][0]["web_capacity" if web else "capacity"]
    metrics["retries"] = dict.fromkeys(metrics["retries"], 0)
    return report


def test_target_uses_worst_p95_in_either_wave_keeps_max_and_prefers_fewer_workers():
    a, b = _clean(4), _clean(8)
    assert "수업 목표" not in render(a, b)
    doc = render(b, a, target_seconds=17)
    assert "수업 목표 · 첫 제출과 재제출 모두 P95 17초 이내" in doc and "IDE" not in doc
    assert "작업자 4개로 수업용 문제" in doc and "전체 최댓값 18.000초" in doc
    assert "작업자 8개로 수업용 문제" in render(a, b, target_seconds=13)
    b["runs"][0]["web_capacity"]["final_visible_seconds"] = seconds(16, 19)
    doc = render(a, b, target_seconds=15)
    assert "웹 점수 확인 · 재제출" in doc and "두 설정 모두 추가 확인" in doc
    assert "수업용 문제를 다시 시험" not in doc


def test_target_checks_secondary_route_and_never_recommends_a_setting_with_retries():
    a, b, c, d = _clean(4), _clean(8), _clean(4, False), _clean(8, False)
    d["runs"][0]["capacity"]["retries"]["api_429"] = 1
    doc = render(a, b, ide_baseline=c, ide_candidate=d, target_seconds=15)
    assert "IDE는 서버에서 점수를 공개한 시점까지" in doc
    assert "자동 재시도 1회" in doc and "두 설정 모두 추가 확인" in doc
    assert "작업자 8개로 수업용 문제" in render(c, _clean(8, False), target_seconds=11)
    assert "수업용 문제를 다시 시험" not in render(sample(4), sample(8), target_seconds=20)
    d = _clean(8, False)
    run = d["runs"][0]
    run["phases"]["first"]["receipt_to_running_seconds"] = seconds(13, 16)
    run["phases"]["first"]["receipt_to_publication_seconds"] = seconds(17, 19)
    run["capacity"]["first_result_seconds"] = seconds(17, 19)
    doc = render(a, b, ide_baseline=c, ide_candidate=d, target_seconds=15)
    assert "IDE 서버 공개 · 첫 제출" in doc and "두 설정 모두 추가 확인" in doc


@pytest.mark.parametrize("bad", [True, 0, -1, 361, 1.2, "<script>"])
def test_invalid_targets_are_never_reflected(bad):
    with pytest.raises(ValueError, match="목표 시간"):
        render(_clean(4), _clean(8), target_seconds=bad)


def test_single_script_without_project_uses_exclusive_output_and_rejects_duplicate_json_keys(tmp_path):
    copied = tmp_path / SCRIPT.name
    copied.write_bytes(SCRIPT.read_bytes())
    args = []
    for i, data in enumerate([sample(4), sample(8), sample(4, False), sample(8, False)]):
        name = tmp_path / f"test{i}.json"
        name.write_text(json.dumps(data))
        if i >= 2:
            args.append(("--ide-baseline", "--ide-candidate")[i-2])
        args.append(name)
    command = [sys.executable, "-IB", copied, *args, "--output", "check.html"]
    result = tmp_path / "check.html"
    subprocess.run(command, cwd=tmp_path, check=True)
    doc = result.read_text()
    assert "학생 웹" in doc and "IDE API" in doc
    assert subprocess.run(command, cwd=tmp_path).returncode != 0
    assert result.read_text() == doc
    result.unlink()
    args[0].write_text('{"synthetic": "private", ' + args[0].read_text()[1:])
    run = subprocess.run(command, cwd=tmp_path, capture_output=True)
    assert run.returncode != 0 and not result.exists()
    assert b"private" not in run.stderr + run.stdout


@pytest.mark.parametrize("fault", [None, "missing", "extra", "bool", "negative", "total", "route", "busy", "ill_typed"])
def test_web_retry_stages_accept_only_complete_aggregate_counts(fault):
    runner = runpy.run_path(str(SCRIPT.with_name("check_python_institution.py")))
    assert runner["WEB_RETRY_STAGES"] == review["WEB_RETRY_STAGES"]
    data = sample(8, students=20)
    m = data["runs"][0]["web_capacity"]
    stages = {key: dict(web_429=0, web_busy=0) for key in review["WEB_RETRY_STAGES"]}
    stages["login"]["web_429"] = 3
    stages["first"]["web_busy"] = 2
    m["retry_stages"] = stages
    if fault is None:
        assert runner["validate_capacity"](m, 20, web=True, workers=8) == m
        assert review["_validate"](data)[1] == m
        return
    if fault == "missing":
        del stages["practice"]
    elif fault == "extra":
        stages["student-key"] = dict(web_429=0, web_busy=0)
    elif fault == "bool":
        stages["first"]["web_429"] = False
    elif fault == "negative":
        stages["export"]["web_429"] = -1
        stages["login"]["web_429"] += 1
    elif fault == "total":
        stages["login"]["web_429"] = 2
    elif fault == "route":
        stages["logout"]["path"] = "/private"
    elif fault == "busy":
        stages["first"]["web_busy"] = stages["login"]["web_busy"] = 1
    elif fault == "ill_typed":
        stages["first"] = None
    with pytest.raises(runner["Failure"]):
        runner["validate_capacity"](m, 20, web=True, workers=8)
    with pytest.raises(ValueError):
        review["_validate"](data)
