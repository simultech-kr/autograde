"""Validate the shipped, stdlib-only handoff with synthetic web requests."""
import json
import os
from pathlib import Path
import runpy
import subprocess
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import build_ubuntu_rehearsal as pack, ubuntu_rehearsal_report as report
finally:
    sys.path.pop(0)

pytestmark = pytest.mark.skipif(os.name != "posix", reason="Institution packaging host")
sample = runpy.run_path(str(Path(__file__).with_name("test_python_capacity_review.py")))["sample"]
VERSION = "R10.46"


@pytest.fixture
def rehearsal(tmp_path):
    folder = tmp_path.resolve()
    tool = folder / "class-report.pyz"
    tool.write_bytes(pack._reporter(VERSION))
    record = sample(4, students=20)
    record.update(os="Ubuntu 24.04.5 LTS", arch="x86_64", image_platform="linux/amd64",
                  image_sha256=pack.amd.MANIFEST, kit_sha256=pack.RELEASES[VERSION][pack.KIT],
                  runner_sha256=pack.RELEASES[VERSION][pack.RUNNER])
    record["runs"][0]["checks"].update(dict.fromkeys(report.REQUIRED, True))
    return folder, record


def execute(folder, code, *, expect):
    result = subprocess.run([sys.executable, "-ISB", folder / "class-report.pyz", folder, str(code)],
                            capture_output=True, text=True, timeout=10)
    assert result.returncode == expect, result.stdout + result.stderr
    assert not result.stderr or "저장하지 못했습니다" in result.stderr
    return folder / "result.html"


@pytest.mark.parametrize("case", ["ok", "missing", "partial", "stale", "other", "personal", "time"])
def test_restore_report_requires_all_latest_files_and_both_denials(rehearsal, case):
    folder, record = rehearsal
    profile = {k: record[k] for k in (*report.capacity.HASHES, "arch", "image_platform")}
    profile.update(workers=4, require_restore=True, release="시험", guidance={})
    restored = dict(verified_latest=20, stale_denied=1, other_student_denied=1, restore_seconds=dict(p95=.18, max=.25))
    restored.update({"partial": dict(verified_latest=19), "stale": dict(stale_denied=0),
                     "other": dict(other_student_denied=False), "personal": dict(student="SECRET"),
                     "time": dict(restore_seconds=dict(p95=1, max=0))}.get(case, {}))
    if case != "missing":
        record["runs"][0]["web_capacity"]["restore"] = restored
    target = folder / "result.json"
    target.write_text(json.dumps(record))
    template = (Path(report.__file__).with_suffix(".html")).read_text()
    passed, page = report.render(target, profile, template, 0)
    assert passed == (case == "ok")
    assert "SECRET" not in page and ("20명의 최신 제출본" in page) == passed
    if passed:
        assert "0.25초" in page and "다른 학생의 답안" in page


@pytest.mark.parametrize("version", [VERSION, "R10.47", "R10.48"])
def test_summary_runs_independently_and_cannot_replace_prior_result(rehearsal, version):
    folder, record = rehearsal
    (folder / "class-report.pyz").write_bytes(pack._reporter(version))
    record.update(kit_sha256=pack.RELEASES[version][pack.KIT], runner_sha256=pack.RELEASES[version][pack.RUNNER])
    (folder / "result.json").write_text(json.dumps(record))
    target = execute(folder, 0, expect=0)
    html = target.read_text()
    assert target.stat().st_mode & 0o777 == 0o600
    for label in ("모의 수업 통과", "20명", "40건", "17.00초", "18.00초", "5회", "주간 일정", "최고점",
                  "2026.12.17 17:00 KST", version, "default-src 'none'"):
        assert label in html
    assert "sha256" not in html and "https:" not in html and "<script" not in html
    assert execute(folder, 1, expect=1).read_text() == html
    assert "class-report.pyz" not in pack._page("R10.45").decode()
    page = pack._page(version).decode()
    assert "class-report.pyz" in page and f"INSTALL-{version}.md" in page and "|| status=$?" in page


@pytest.mark.parametrize("problem", ["missing", "wrong-version", "wrong-tool", "wrong-grader", "mac", "status",
                                    "wrong-cpu", "workers", "export", "term", "bool", "time", "duplicate",
                                    "invalid", "size", "linked", "failure", "bad-stage", "not-synthetic"])
def test_no_false_success_and_no_user_input_echo(rehearsal, problem):
    folder, record = rehearsal
    raw = folder / "result.json"
    run = record["runs"][0]
    m = run["web_capacity"]
    untrusted = "<script>private-token</script>"
    if problem == "wrong-version":
        record["kit_sha256"] = pack.RELEASES["R10.45"][pack.KIT]
    if problem == "wrong-tool":
        record["runner_sha256"] = "0"*64
    if problem == "wrong-grader":
        record["image_sha256"] = "1"*64
    if problem == "mac":
        record["os"] = "Darwin"
    if problem == "wrong-cpu":
        record["arch"] = "arm64"
    if problem == "workers":
        m["workers"] = 2
    if problem == "export":
        m["verified_exports"] = 1
    if problem == "term":
        del run["checks"]["term_schedule_fresh"]
    if problem == "bool":
        m["cross_student_denials"] = True
    if problem == "time":
        m["first_visible_seconds"]["max"] = 0
    if problem in ("failure", "bad-stage"):
        record.update(passed=False, failed_stage="ports" if problem == "failure" else untrusted, guidance=untrusted)
    if problem == "not-synthetic":
        record["synthetic"] = False
    data = json.dumps(record)
    if problem == "duplicate":
        data = '{"passed":false,' + data[1:]
    if problem == "invalid":
        data = untrusted
    if problem == "size":
        data += " " * 65536
    if problem == "linked":
        other = folder / "other.json"
        other.write_text(data)
        raw.symlink_to(other)
    elif problem != "missing":
        raw.write_text(data)
    html = execute(folder, int(problem == "status"), expect=1).read_text()
    assert "확인 필요" in html and "모의 수업 통과" not in html and "40건" not in html
    assert "private-token" not in html and ("18080" in html) == (problem == "failure")


def test_summary_never_follows_destination_links(rehearsal):
    folder, record = rehearsal
    (folder / "result.json").write_text(json.dumps(record))
    other = folder / "other"
    (folder / "result.html").symlink_to(other)
    execute(folder, 0, expect=1)
    assert not other.exists()


@pytest.mark.parametrize("mode", ["active", "none", "legacy", "invalid"])
def test_handoff_attributes_retries_only_to_validated_steps(rehearsal, mode):
    folder, record = rehearsal
    m = record["runs"][0]["web_capacity"]
    if mode != "legacy":
        stages = {key: dict.fromkeys(m["retries"], 0) for key in report.capacity.WEB_RETRY_STAGES}
        m["retry_stages"] = stages
        if mode == "none":
            m["retries"] = dict.fromkeys(m["retries"], 0)
        else:
            stages["login"]["web_429"] = 3
            stages["final"]["web_busy"] = 2
        if mode == "invalid":
            stages["student-secret"] = stages["login"]
    (folder / "result.json").write_text(json.dumps(record))
    html = execute(folder, 0, expect=int(mode == "invalid")).read_text()
    assert "student-secret" not in html
    assert ("모의 수업 통과" in html) == (mode != "invalid")
    assert ("로그인·수업 열기 · 요청 제한(429) 3회" in html) == (mode == "active")
    assert ("재제출·점수 확인 · 요청 제한(429) 0회 · 제출 서버 지연 2회" in html) == (mode == "active")
    assert ("다시 보낸 단계가 없습니다" in html) == (mode == "none")
