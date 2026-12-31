"""Run the offline readiness reader inside the same strict closure as the desk."""
from datetime import datetime
import json
from pathlib import Path
import shutil
import subprocess

import pytest

from autograde.operations_readiness import _card
from autograde.operations_readiness_view import CHECK_IDS


NODE = shutil.which("node")
pytestmark = pytest.mark.skipif(NODE is None, reason="Node.js required for the offline reader")
SOURCE = Path(__file__).resolve().parents[2] / "scripts/opening/readiness.js"
STAMP = "2026-09-14T03:04:05.123456Z"
CHECKED = int(datetime.fromisoformat(STAMP).timestamp() * 1000)
PIN = "f0123456789abcde"
PRIVATE = '<a href="https://secret.invalid">private: 9988776655</a> } {'


def example():
    cards = [_card(key, PRIVATE, "ok", PRIVATE, details=[PRIVATE], actions=[PRIVATE], checked_at=STAMP,
                   reasons=["python_passed"] if key == "validation" else []) for key in CHECK_IDS]
    return dict(schema="autograde-operations-v1", observed_at=STAMP, diagnostic_id=PRIVATE,
                installation=dict(state="matched", fingerprint=PIN, release=None, edition=None),
                readiness=dict(schema="autograde-classroom-readiness-v1", state="ready", checked_at=STAMP,
                               python_available=True, checking=False, stale=False, retry_after_seconds=25,
                               fresh_for_seconds=295, checks=cards))


def read(*reports, pin=PIN, age=5000):
    script = '(() => { "use strict";\n' + SOURCE.read_text(encoding="utf-8") + """
    const cases = JSON.parse(require("fs").readFileSync(0, "utf8"));
    const results = cases.map(args => {
      try { return readReadiness(...args); }
      catch (error) { return {error: error.message}; }
    });
    process.stdout.write(JSON.stringify(results));
    })();
    """
    cases = [[row if isinstance(row, str) else json.dumps(row), pin, CHECKED + age] for row in reports]
    response = subprocess.run([NODE, "-e", script], text=True, input=json.dumps(cases), timeout=10,
                              capture_output=True, check=True)
    assert not response.stderr
    assert all(secret not in response.stdout for secret in ("secret", "private", "9988776655", "<", PIN))
    return json.loads(response.stdout)


def test_ready_only_after_all_checks_and_python_passed():
    report = example()
    report["readiness"]["checks"].reverse()
    result, = read(report, age=299999)
    assert result == dict(passed=True, checkedAt="2026-09-14T03:04:05.123Z", state="ok", items=result["items"])
    assert [item["key"] for item in result["items"]] == list(CHECK_IDS)
    for item in result["items"]:
        assert set(item) == {"key", "label", "advice", "state"}
        assert item["state"] == "ok" and item["label"] and item["advice"]


def test_image_only_disabled_missing_and_mixed_reasons_do_not_prove_python():
    reports = []
    for reasons in (["image_only"], ["python_disabled"], [], ["python_passed", PRIVATE], ["python_passed"]):
        report = example()
        data = report["readiness"]
        data["python_available"] = reasons != ["python_passed"]
        data["checks"][CHECK_IDS.index("validation")]["reasons"] = reasons
        reports.append(report)
    for result in read(*reports):
        assert not result["passed"] and result["state"] == "warning"
        validation = result["items"][CHECK_IDS.index("validation")]
        assert validation["state"] == "unknown" and "예제 채점" in validation["advice"]


def test_each_check_can_independently_block_and_uses_only_local_advice():
    reports = []
    for key in CHECK_IDS:
        report = example()
        data = report["readiness"]
        data["state"] = "attention"
        status = {"external": "warning", "backup": "unknown"}.get(key, "error")
        reason = "certificate_expiring" if key == "external" else PRIVATE
        data["checks"][CHECK_IDS.index(key)].update(state=status, reasons=[reason])
        reports.append(report)
    for index, result in enumerate(read(*reports)):
        item = result["items"][index]
        assert not result["passed"]
        assert item["state"] == reports[index]["readiness"]["checks"][index]["state"]
        assert result["state"] == ("error" if item["state"] == "error" else "warning")
        assert item["advice"] and item["label"]
        if item["key"] == "external":
            assert "인증서" in item["advice"] and "임박" in item["advice"]


def test_checking_and_unchecked_and_expired_are_distinct_even_with_old_success():
    pending, checking, stale = example(), example(), example()
    pending["readiness"].update(state="not_checked", checked_at=None, fresh_for_seconds=0)
    checking["readiness"].update(state="checking", checking=True)
    checking["readiness"]["checks"][0].update(state="checking", checked_at=None)
    stale["readiness"].update(state="stale", stale=True, fresh_for_seconds=0)
    results = read(pending, checking, stale) + read(example(), age=300000)
    assert [row["state"] for row in results] == ["pending", "pending", "expired", "expired"]
    assert results[0]["checkedAt"] is None
    for result in results:
        assert not result["passed"]
        assert all(item["state"] == "unknown" for item in result["items"])


def test_invalid_documents_use_controlled_errors():
    invalid = [PRIVATE, "[" + json.dumps(example()) + "]", "null", json.dumps(example()).replace(
        '"schema":', '"sche\\u006da": "wrong", "schema":', 1)]
    for update in ({"schema": PRIVATE}, {"checked_at": "2026-02-30T00:00:00Z"},
                   {"fresh_for_seconds": False}, {"checking": True}, {"stale": True}):
        row = example()
        row["readiness"].update(update)
        invalid.append(row)
    for update in ({"id": "portal"}, {"id": PRIVATE}, {"checked_at": None}, {"state": PRIVATE},
                   {"checked_at": "2026-09-13T00:00:00Z"}, {"reasons": PRIVATE}):
        row = example()
        row["readiness"]["checks"][0].update(update)
        invalid.append(row)
    row = example()
    row["readiness"]["checks"].pop()
    invalid.append(row)
    for result in read(*invalid):
        assert set(result) == {"error"} and "진단 JSON" in result["error"]
    assert "시계" in read(example(), age=-1)[0]["error"]
    other = example()
    other["installation"]["state"] = "untracked"
    assert "지문" in read(other)[0]["error"]
    assert "지문" in read(example(), pin="1" * 16)[0]["error"]
