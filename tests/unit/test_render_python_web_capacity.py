"""Render one verified classroom run, keeping web and IDE evidence distinct."""
from hashlib import sha256
import json
from pathlib import Path
import runpy
from types import SimpleNamespace

import pytest


SCRIPT = Path(__file__).resolve().parents[2] / "scripts/render_python_capacity.py"
report = SimpleNamespace(**runpy.run_path(str(SCRIPT)))
REVIEWED_KIT = "1119bc3b3adc24de60a84ca15d13cf90d173510f9a9bee15bfca2dc6816d5cdb"
REVIEWED_RUNNER = "0802da57b0238ff78f0080a4ca8f8bf1e8657ba6f92a5f86ac5af6c51b775580"
CHECKS = """runtime repeat_install css_failure api_failure readiness probe mfa export scores backup
    tls_cli teaching practice case_resolved table_authoring precheck_lesson portal_practice web_submission
    receipt_feedback grading_progress workshop_catalog web_results_scope preview delivery direct_claim_route
    grade_withdrawn access_review tls_portal student_attempts""".split()


def rehearsal(*, web=True):
    key = "web_capacity" if web else "capacity"
    metrics = dict(students=21, workers=4, submissions=42, replays=10, improved=11, regressed=10,
                   verified_exports=2, portal_results=42, previous_verified=21, verified_logouts=21,
                   retries=dict(web_429=1, api_429=0, api_busy=0, result=0, catalog=0))
    for name in ("setup", "first_receipt", "first_result", "final_receipt", "final_result"):
        metrics[name + "_seconds"] = dict(p95=1, max=2)
    if web:
        metrics.update(practice_downloads=21, web_submissions=42, ide_claims=0, cross_student_denials=1,
                       practice_seconds=dict(p95=3.01, max=4), first_visible_seconds=dict(p95=7.125, max=8),
                       final_visible_seconds=dict(p95=9.875, max=10), retries=dict(web_429=2, web_busy=1))
    run = {"scenario": "fresh", "passed": True, "seconds": 124.2, key: metrics,
           "checks": dict.fromkeys([*CHECKS, key], True)}
    return dict(schema="autograde.institution-rehearsal.v1", synthetic=True, production_approved=False,
                started_utc="2026-12-16T09:24:01.241150+00:00", os="Darwin", arch="arm64", python="3.12.7",
                passed=True, runs=[run], kit_sha256="a" * 64, runner_sha256="b" * 64,
                image_platform="linux/arm64", image_sha256="c" * 64)


def render(record):
    return report.render(json.dumps(record).encode(), record["kit_sha256"], record["runner_sha256"]).decode()


def test_web_report_distinguishes_publication_from_portal_observation_and_bounds_claims():
    page = render(rehearsal())
    assert "웹 전용 동시 제출 시험" in page and "개별 시험" in page
    assert "모의 학생 21명" in page and "웹 제출 42건" in page
    assert "연습 ZIP 21건" in page and "IDE 수령은 0건" in page and "1건 차단" in page
    assert "HTTPS" in page and "실제 브라우저" in page and "화면을 그리는 시간은 측정하지 않았습니다" in page
    assert "자동 재시도 3회" in page and "웹 요청 제한 2회" in page and "제출 서버 응답 지연 1회" in page
    assert "웹과 IDE API" not in page and "API 요청 제한" not in page and "${" not in page
    assert page.count('<th scope="row">') == 8 and page.count("<span>포털에서 점수 확인</span>") == 2
    assert "P95" in page and "3.010초" in page and "7.125초" in page and "9.875초" in page
    assert page.index("7.125초") < page.index("9.875초")
    assert "주기적인 조회 간격" in page and "운영 승인은 별도" in page


def test_renewal_release_requires_matching_browser_checks_and_verifier():
    record = rehearsal()
    record.update(kit_sha256="fc83b6f71e2f02a74695dba2d2e2e3472f7a5f31f279ad86402ad849d66f7fd6",
                  runner_sha256="9d64e3f75341d304730240bebcca96f6455c1b56900c4f6c9ec6702aeaf4e629")
    with pytest.raises(ValueError):
        render(record)
    record["runs"][0]["checks"]["browser_practice"] = True
    assert "R10.33" in render(record)
    record["runner_sha256"] = REVIEWED_RUNNER
    with pytest.raises(ValueError):
        render(record)


def test_r1034_web_class_of_sixty_requires_exact_kit_runner_and_browser_evidence():
    record = rehearsal()
    record.update(kit_sha256="eb33d4385a05abd1831bcbed01c1a385857abedb263d504c2fdd2101d76227a9",
                  runner_sha256="5e3e24b15fe2c928ada8d155326e55e4827a8bd50580b0e2493691ba672244f4")
    trial = record["runs"][0]
    trial["web_capacity"].update(students=60, submissions=120, replays=24, improved=30, regressed=30,
                                 portal_results=120, previous_verified=60, verified_logouts=60,
                                 practice_downloads=60, web_submissions=120)
    with pytest.raises(ValueError):
        render(record)
    trial["checks"]["browser_practice"] = True
    page = render(record)
    assert "기관 평가판 · R10.34" in page and "웹 전용 동시 제출 시험" in page
    assert "모의 학생 60명" in page and "웹 제출 120건" in page and "31개 항목 통과" in page
    with pytest.raises(ValueError):
        render(dict(record, runner_sha256="9d64e3f75341d304730240bebcca96f6455c1b56900c4f6c9ec6702aeaf4e629"))
    with pytest.raises(ValueError):
        render(dict(record, kit_sha256="f" * 64))


def test_current_ide_checks_use_only_reviewed_version_labels_and_original_timings():
    record = rehearsal(web=False)
    assert "개별 시험" in render(record)
    record.update(kit_sha256=REVIEWED_KIT, runner_sha256=REVIEWED_RUNNER)
    page = render(record)
    assert "R10.30" in page and "웹과 IDE API" in page and "웹 요청 제한 1회" in page
    assert page.count('<th scope="row">') == 5 and "포털에서 점수 확인" not in page and "${" not in page
    record["runner_sha256"] = "d" * 64
    with pytest.raises(ValueError):
        render(record)


@pytest.mark.parametrize("web", [True, False])
def test_browser_release_requires_matching_runner_and_live_frame_check(web):
    record = rehearsal(web=web)
    record.update(kit_sha256="7d2c12db8f0af030da37e2b9d77adc82e7ecd1b98a8f7051f7b25d20886106e5",
                  runner_sha256="b818e1d22ed680d855df693b8d5b315619e46bf4f7a5894bd5d84bd61808a611")
    with pytest.raises(ValueError):
        render(record)
    record["runs"][0]["checks"]["browser_practice"] = True
    assert "R10.32" in render(record)
    record.update(kit_sha256=REVIEWED_KIT, runner_sha256=REVIEWED_RUNNER)
    with pytest.raises(ValueError):
        render(record)


def test_prior_renderer_and_ide_output_are_byte_exact():
    legacy = report.legacy_renderer(SCRIPT.read_bytes())
    assert sha256(legacy).hexdigest() == "0ec201e6f6f8fbea0e953b72a42de9226646dfca6fa1b466a92ec29d2b124cb8"
    record = rehearsal(web=False)
    record["runs"][0]["checks"] = dict.fromkeys(sorted(report.CHECKS), True)
    assert sha256(render(record).encode()).hexdigest() == "11efe382dc6c49fe601c617e4670d173a428d42a131f6a3e78f0ca089ba3305e"


@pytest.mark.parametrize("fault", [
    "mixed", "ide_check", "ide_pair", "ide_runner", "unknown_check", "missing_check", "failed_check",
    "missing_timing", "invalid_timing", "wrong_retries", "ide_claim", "no_denial", "private_data",
])
def test_web_report_rejects_incomplete_mixed_or_mislabeled_evidence(fault):
    record = rehearsal()
    run = record["runs"][0]
    checks, metrics = run["checks"], run["web_capacity"]
    if fault == "mixed":
        run["capacity"] = rehearsal(web=False)["runs"][0]["capacity"]
    elif fault == "ide_check":
        checks["capacity"] = checks.pop("web_capacity")
    elif fault == "ide_pair":
        record.update(kit_sha256=REVIEWED_KIT, runner_sha256=REVIEWED_RUNNER)
    elif fault == "ide_runner":
        record["runner_sha256"] = REVIEWED_RUNNER
    elif fault == "unknown_check":
        checks["other"] = True
    elif fault == "missing_check":
        del checks["web_submission"]
    elif fault == "failed_check":
        checks["web_capacity"] = False
    elif fault == "missing_timing":
        del metrics["first_visible_seconds"]
    elif fault == "invalid_timing":
        metrics["final_visible_seconds"]["p95"] = 11
    elif fault == "wrong_retries":
        metrics["retries"]["api_429"] = 0
    elif fault == "ide_claim":
        metrics["ide_claims"] = 1
    elif fault == "no_denial":
        metrics["cross_student_denials"] = 0
    elif fault == "private_data":
        metrics["student_key"] = "synthetic"
    with pytest.raises(ValueError):
        render(record)


def test_web_class_release_matches_both_verified_files():
    record = rehearsal()
    kit, runner = next((kit, pin) for kit, (version, pin) in report.RELEASES.items() if version == "R10.31")
    record.update(kit_sha256=kit, runner_sha256=runner)
    html = render(record)
    assert "기관 평가판 · R10.31" in html and "웹 전용 동시 제출 시험" in html
    record["runner_sha256"] = "f" * 64
    with pytest.raises(ValueError):
        render(record)
