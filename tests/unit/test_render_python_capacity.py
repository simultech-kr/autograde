"""Aggregate-only classroom results, independent of live hosts and local release artifacts."""
from hashlib import sha256
import json
from pathlib import Path
import runpy
import subprocess
import sys

import pytest


SCRIPT = Path(__file__).resolve().parents[2] / "scripts/render_python_capacity.py"
build = runpy.run_path(str(SCRIPT))["build"]
KIT, RUNNER = "a" * 64, "b" * 64
CHECKS = ("runtime repeat_install css_failure api_failure readiness probe mfa export scores backup "
          "preview delivery tls_cli tls_portal grade_withdrawn access_review capacity")


def synthetic(n=21):
    capacity = dict(
        students=n, workers=4, submissions=2*n, replays=2*((n+4)//5), improved=(n+1)//2, regressed=n//2,
        verified_exports=2, portal_results=2*n, previous_verified=n, verified_logouts=n,
        retries=dict(web_429=3, api_429=0, api_busy=1, result=0, catalog=2),
        setup_seconds=dict(p95=3.756, max=5.132),
        first_receipt_seconds=dict(p95=.6, max=.762), first_result_seconds=dict(p95=23.3, max=24),
        final_receipt_seconds=dict(p95=.987, max=1), final_result_seconds=dict(p95=26, max=28.141),
    )
    trial = dict(scenario="fresh", passed=True, checks=dict.fromkeys(CHECKS.split(), True),
                 seconds=164.2, capacity=capacity)
    return dict(schema="autograde.institution-rehearsal.v1", synthetic=True, production_approved=False,
                started_utc="2026-12-15T18:29:00.156478+00:00", os="Darwin", arch="arm64",
                python="3.12.7", passed=True, kit_sha256=KIT, runner_sha256=RUNNER,
                image_platform="linux/arm64", image_sha256="c" * 64, runs=[trial])


def test_release_label_is_bound_to_reviewed_pair_and_release_checks():
    renderer = runpy.run_path(str(SCRIPT))
    for kit, (release, runner) in renderer["RELEASES"].items():
        data = dict(synthetic(), kit_sha256=kit, runner_sha256=runner)
        checks = data["runs"][0]["checks"]
        version = tuple(map(int, release[1:].split(".")))
        if version >= (8, 6):
            checks["teaching"] = True
        if version >= (8, 9):
            checks["direct_claim_route"] = True
        if version >= (9, 0):
            checks["practice"] = True
        if version >= (9, 5):
            checks.update(case_resolved=True, grading_progress=True, workshop_catalog=True, receipt_feedback=True)
            assert len(checks) == 24
        if version >= (9, 8):
            checks["web_results_scope"] = True
        if version >= (10, 4):
            checks["portal_practice"] = True
            assert len(checks) == 26
        if version >= (10, 8):
            checks["precheck_lesson"] = True
            assert len(checks) == 27
        if version >= (10, 10):
            checks["table_authoring"] = True
            assert len(checks) == 28
        if version >= (10, 30):
            checks.update(student_attempts=True, web_submission=True)
            assert len(checks) == 30
        if version >= (10, 32):
            checks["browser_practice"] = True
            assert len(checks) == 31
        html = renderer["render"](json.dumps(data).encode(), kit, runner).decode()
        assert f"기관 평가판 · {release}" in html and f"{len(checks)}개 항목 통과" in html
        assert ("연습 ZIP" in html) is (version >= (10, 4))
        assert ("문법 점검" in html) is (version >= (10, 8))
        wrong_runner = dict(data, runner_sha256="f" * 64)
        with pytest.raises(ValueError):
            renderer["validate"](json.dumps(wrong_runner).encode(), kit, wrong_runner["runner_sha256"])
        for key in ("direct_claim_route", "teaching", "practice", "case_resolved",
                    "grading_progress", "workshop_catalog", "receipt_feedback", "web_results_scope",
                    "portal_practice", "precheck_lesson", "table_authoring", "student_attempts", "web_submission",
                    "browser_practice"):
            altered = checks.copy()
            if key in altered:
                del altered[key]
            else:
                altered[key] = True
            data["runs"][0]["checks"] = altered
            with pytest.raises(ValueError):
                renderer["validate"](json.dumps(data).encode(), kit, runner)


def test_legacy_r108_renderer_must_reproduce_exact_approved_source():
    renderer = runpy.run_path(str(SCRIPT))
    source = SCRIPT.read_bytes()
    legacy = renderer["legacy_renderer"](source)
    assert sha256(legacy).hexdigest() == "0ec201e6f6f8fbea0e953b72a42de9226646dfca6fa1b466a92ec29d2b124cb8"
    assert b"R10.10" not in legacy and b"table_authoring" not in legacy
    for altered in (source + b" ", source.replace(b"# BEGIN R10.10", b"# bad"), legacy):
        with pytest.raises(ValueError):
            renderer["legacy_renderer"](altered)


def test_isolated_cli_matches_reproducible_offline_report_and_will_not_replace_files(tmp_path):
    source = tmp_path / "private-classroom.json"
    source.write_text(json.dumps(synthetic()))
    output = tmp_path / "시험 자료" / "결과.html"
    cmd = [sys.executable, "-ISB", SCRIPT, "--report", source, "--output", output,
           "--kit-sha256", KIT, "--runner-sha256", RUNNER]
    process = subprocess.run(cmd, cwd=tmp_path, capture_output=True, check=True, timeout=10)
    assert not process.stderr
    page = output.read_text(encoding="utf-8")
    receipt = json.loads(process.stdout)
    assert receipt == {"sha256": sha256(page.encode()).hexdigest(), "production_approved": False}
    assert receipt == build(source, tmp_path / "second.html", KIT, RUNNER)
    for term in ("개별 시험", "17개 항목 통과", "모의 학생 21명", "제출 42건", "점수 상승 · 11명", "점수 하락 · 10명",
                 "이전 최고점", "60점", "100점", "10번 다시", "CSV", "ZIP", "HTTP 202", "95% 이상", "P95",
                 "3.756초", "0.600초", "23.300초", "0.987초", "28.141초", "자동 재시도 6회",
                 "웹 요청 제한 3회", "API 처리 지연 1회", "과제 목록 조회 2회",
                 "2026. 12. 16. 03:29", "macOS (arm64)", "예비 시험 1명", "HTTPS 루프백", "보장하지",
                 "default-src 'none'", "@media print", "viewport", KIT, RUNNER, sha256(source.read_bytes()).hexdigest()):
        assert term in page
    for forbidden in ("private-classroom", str(tmp_path), "https://", "http://", "<script", " src=", " href=", "url("):
        assert forbidden not in page
    result = subprocess.run(cmd, cwd=tmp_path, capture_output=True, timeout=10)
    assert result.returncode == 2 and not result.stdout and b"private-classroom" not in result.stderr
    assert output.read_bytes() == page.encode()


@pytest.mark.parametrize("n,arch,platform", [(20, "x86_64", "amd64"), (60, "aarch64", "arm64")])
def test_supported_ubuntu_engines_and_zero_timing_or_retries(tmp_path, n, arch, platform):
    data = synthetic(n)
    data.update(os="Ubuntu 24.04.5 LTS", arch=arch, image_platform="linux/" + platform)
    metrics = data["runs"][0]["capacity"]
    for item in metrics.values():
        if isinstance(item, dict):
            item.update(dict.fromkeys(item, 0))
    source, output = tmp_path / "input.json", tmp_path / "out.html"
    source.write_text(json.dumps(data))
    build(source, output, KIT, RUNNER)
    page = output.read_text(encoding="utf-8")
    assert f"모의 학생 {n}명" in page and f"Ubuntu 24.04.5 LTS ({arch})" in page
    assert "자동 재시도 0회" in page and 'class="retry"' not in page
    assert page.count("0.000초") == 10


@pytest.mark.parametrize("change", [
    lambda d, t, m: d.update(student_key="private"),
    lambda d, t, m: d.update(synthetic=False),
    lambda d, t, m: d.update(production_approved=0),
    lambda d, t, m: d.update(passed=False),
    lambda d, t, m: d.update(os="<script>private</script>"),
    lambda d, t, m: d.update(image_platform="linux/amd64"),
    lambda d, t, m: d.update(image_sha256="invalid"),
    lambda d, t, m: d.update(kit_sha256="c"*64),
    lambda d, t, m: d.update(runner_sha256="d"*64),
    lambda d, t, m: d.update(started_utc="2026-02-30T10:00:00Z"),
    lambda d, t, m: d["runs"].append(t),
    lambda d, t, m: t.update(scenario="upgrade"),
    lambda d, t, m: t.update(passed=1),
    lambda d, t, m: t.update(seconds=float("inf")),
    lambda d, t, m: t["checks"].pop("grade_withdrawn"),
    lambda d, t, m: t["checks"].update(capacity=False),
    lambda d, t, m: t["checks"].update(extra=True),
    lambda d, t, m: t.pop("capacity"),
    lambda d, t, m: m.update(students=19),
    lambda d, t, m: m.update(portal_results=40),
    lambda d, t, m: m.update(replays=8),
    lambda d, t, m: m.update(verified_logouts=True),
    lambda d, t, m: m.update(previous_verified=20),
    lambda d, t, m: m.update(improved=10, regressed=11),
    lambda d, t, m: m.update(private="identity"),
    lambda d, t, m: m["final_result_seconds"].update(max=float("inf")),
    lambda d, t, m: m["setup_seconds"].update(p95=float("nan")),
    lambda d, t, m: m["first_receipt_seconds"].update(max=.1),
    lambda d, t, m: m["final_receipt_seconds"].update(p95=-1),
    lambda d, t, m: m["retries"].update(catalog=2101),
    lambda d, t, m: m["retries"].update(token="private"),
    lambda d, t, m: m.pop("retries"),
])
def test_no_output_for_failed_incomplete_or_identifiable_records(tmp_path, change):
    data = synthetic()
    trial = data["runs"][0]
    change(data, trial, trial["capacity"])
    source = tmp_path / "failed.json"
    source.write_text(json.dumps(data))
    with pytest.raises(ValueError):
        build(source, tmp_path / "new" / "report.html", KIT, RUNNER)
    assert list(tmp_path.iterdir()) == [source]


def test_duplicate_fields_oversized_or_deeply_nested_data_cannot_pass(tmp_path):
    source = tmp_path / "invalid.json"
    raw = json.dumps(synthetic()).replace('"workers": 4', '"workers": 3, "workers": 4')
    for data in (raw, " " * 32768 + json.dumps(synthetic()), "[" * 16000):
        source.write_text(data)
        with pytest.raises(ValueError):
            build(source, tmp_path / "report.html", KIT, RUNNER)
    assert list(tmp_path.iterdir()) == [source]
