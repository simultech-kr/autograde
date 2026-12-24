"""Ensure developer logs cannot leak into the offline faculty comparison."""
import json
from pathlib import Path
import runpy
import subprocess
import sys

import pytest


SCRIPT = Path(__file__).resolve().parents[2] / "scripts/compare_python_trials.py"
COMPARE = runpy.run_path(str(SCRIPT))
PINS = COMPARE["PINS"]


def trial(release, *, receipt=0.52, result=50, retries=0):
    metrics = dict(students=60, workers=4, submissions=120, replays=24, improved=30, regressed=30,
                   verified_exports=2, portal_results=120, previous_verified=60, verified_logouts=60,
                   setup_seconds={"p95": 6, "max": 7},
                   retries=dict(web_429=0, api_429=0, api_busy=0, result=retries, catalog=0))
    lines = ["Trial archive " + PINS[release], "<script>USER_SECRET</script>", "CLASS_STAGE enroll",
             "CLASS_STAGE login"]
    for i, wave in enumerate(("first", "final")):
        metrics[wave + "_receipt_seconds"] = dict(p95=receipt, max=1)
        total = metrics[wave + "_result_seconds"] = dict(p95=result + i, max=result + i + 1)
        timing = dict(submissions=60, receipt_to_running_seconds=dict(p95=result + i - 3, max=result + i - 2),
                      running_to_graded_seconds=dict(p95=3, max=4),
                      graded_to_publication_seconds=dict(p95=0.013, max=0.024),
                      receipt_to_publication_seconds=total)
        lines.extend(["CLASS_STAGE " + wave, "CLASS_TIMING " + wave + " " + json.dumps(timing)])
    return "\n".join(lines + ["CLASS_STAGE export", "CLASS_STAGE logout", "CLASS_METRICS " + json.dumps(metrics),
                              ".", "1 passed in 191.26s (0:03:11)"]) + "\n"


def test_independent_waves_show_regressions_and_retries_without_log_content(tmp_path):
    a, b = tmp_path / "before.log", tmp_path / "after.log"
    a.write_text(trial("R9.5"))
    b.write_text(trial("R9.6", receipt=.75, result=35, retries=2))
    page = COMPARE["render"](a, b)
    for text in ("35.000초", "36.000초", "15.000초 단축", "0.230초 증가", "R9.6에서 2회",
                 "0.013", "0.024", "default-src 'none'", *PINS.values()):
        assert text in page
    assert page.count("<table") == 2
    for text in ("<script", "USER_SECRET", "https://", "http://", str(tmp_path), "CLASS_METRICS"):
        assert text not in page
    with pytest.raises(ValueError):
        COMPARE["render"](b, a)


@pytest.mark.parametrize("old,new", [
    ("1 passed", "2 passed"), ("1 passed", "1 failed"), ("1 passed", "ERROR\n1 passed"),
    ("1 passed", "1 passed in 0.03s\n1 passed"),
    ("1 passed in 191.26s (0:03:11)", ""), ("1 passed", "CLASS_STAGE enroll\n1 passed"),
    (PINS["R9.6"], "a" * 64), ("CLASS_STAGE login", "CLASS_STAGE logout"),
    ("CLASS_TIMING final", "CLASS_TIMING first"), ("CLASS_METRICS", "CLASS_UNKNOWN"),
    ('"workers": 4', '"workers": 8'), ('"workers": 4', '"workers": 4, "student": "private"'),
    ('"submissions": 60', '"submissions": 60, "submissions": 60'),
    ('"submissions": 60', '"submissions": 60.0'), ('"submissions": 60', '"submissions": 59'),
    ('"max": 0.024', '"max": 0.001'), ('"max": 0.024', '"max": true'),
    ('"max": 0.024', '"max": 0.024, "pin": "secret"'),
    ('"max": 0.024', '"max": Infinity'), ('"max": 0.024', '"max": 300'),
    ('"p95": 0.013', '"p95": -0.1'), ('"p95": 0.013', '"p95": 0.00001'),
    ('"p95": 50', '"p95": 49'), ('"p95": 0.52', '"p95": NaN'),
    ('"max": 48', '"max": 46'), ('"max": 4}', '"max": 2}'),
])
def test_rejects_partial_wrong_or_inconsistent_measurements(tmp_path, old, new):
    path = tmp_path / "report"
    log = trial("R9.6")
    assert old in log
    path.write_text(log.replace(old, new, 1))
    with pytest.raises(ValueError):
        COMPARE["read"](path, "R9.6")


def test_cli_does_not_overwrite_or_emit_failed_report(tmp_path):
    a, b, out = (tmp_path / n for n in ("a", "b", "report.html"))
    args = [sys.executable, "-IB", SCRIPT, "--before", a, "--after", b, "--output", out]
    a.write_text(trial("R9.5"))
    b.write_text(trial("R9.6") * 2)
    assert subprocess.run(args, capture_output=True).returncode and not out.exists()
    b.write_text(trial("R9.6"))
    subprocess.run(args, check=True)
    assert "동일" in out.read_text(encoding="utf-8")
    out.write_bytes(b"existing")
    assert subprocess.run(args, capture_output=True).returncode and out.read_bytes() == b"existing"
