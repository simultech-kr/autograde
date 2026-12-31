"""The faculty handoff must never combine trial evidence from unlike installations."""
import json
from pathlib import Path
import runpy

import pytest

root = Path(__file__).resolve().parents[2]
delivery = runpy.run_path(str(root / "scripts/build_feedback_delivery.py"))


@pytest.fixture
def pins(tmp_path):
    tool = runpy.run_path(str(root / "scripts/build_feedback_check.py"))["build"](tmp_path / "Check.pyz")
    return delivery["policy"](tool)


def original(pins, ed="standard"):
    return dict(schema="autograde.batch-feedback-check.v1", release="R10.49.15", edition=ed,
                started_utc="2026-06-01T12:00:00+00:00", image_platform="linux/amd64",
                image_sha256=pins["images"]["linux/amd64"], kit_sha256=pins["kits"][ed],
                runner_sha256=pins["runner"], tool_sha256=pins["tool"], test_sha256=pins["test"],
                metrics=pins["metrics"], passed=True, synthetic=True, production_approved=False,
                mode="run", workers=8)


def encoded(value):
    return (json.dumps(value, sort_keys=True) + "\n").encode()


def test_offline_policy_is_bound_to_current_tool(pins):
    for ed in ("standard", "google"):
        data = encoded(original(pins, ed))
        assert delivery["evidence"](data, ed, pins) == data
    html = delivery["start"](pins)
    assert "__POLICY__" not in html and "<!-- SCRIPT -->" not in html
    assert html.count(pins["tool"]) == 1
    assert all(pin in html for pin in pins["kits"].values())
    assert all("faculty/" + path in html for path in delivery["FACULTY"])
    assert all(path in html for path in delivery["COMPONENTS"])
    assert "default-src 'none'" in html and "form-action 'none'" in html


def test_only_exact_synthetic_success_allowed(pins):
    full = original(pins)
    for changes in [
        {"passed": 1}, {"workers": 4}, {"edition": "google"}, {"mode": "verify-only"},
        {"production_approved": True}, {"test_sha256": "0" * 64}, {"synthetic": False},
        {"student_id": "private"}, {"started_utc": "2026-01-10"}, {"release": "R10.49.14"},
        {"metrics": {**full["metrics"], "acknowledgements": 19}},
        {"metrics": {**full["metrics"], "pending_after": False}},
    ]:
        with pytest.raises(ValueError):
            delivery["evidence"](encoded({**full, **changes}), "standard", pins)
    raw = encoded(full)
    for invalid in (raw.replace(b'"passed": true', b'"passed": false, "passed": true'),
                    b" " * 8193, raw[:10], b"[]", encoded(original(pins, "google"))):
        with pytest.raises(ValueError):
            delivery["evidence"](invalid, "standard", pins)


def test_missing_or_swapped_inputs_never_publish(tmp_path, pins):
    source = tmp_path / "evidence"
    source.write_bytes(encoded(original(pins)))
    dest = tmp_path / "handoff"
    before = set(tmp_path.iterdir())
    args = dict(components=tmp_path, faculty=tmp_path, walkthrough=tmp_path,
                standard=source, google=source, output=dest)
    with pytest.raises(ValueError, match="google"):
        delivery["build"](**args)
    assert set(tmp_path.iterdir()) == before
    dest.mkdir()
    (dest / "keep").write_text("keep")
    with pytest.raises(ValueError, match="new output"):
        delivery["build"](**args)
    assert (dest / "keep").read_text() == "keep"
    alias = tmp_path / "link"
    alias.symlink_to(source)
    with pytest.raises(ValueError):
        delivery["regular"](alias)
    with pytest.raises(ValueError):
        delivery["gallery"](source)

def test_followup_does_not_reuse_older_or_incomplete_evidence(tmp_path, pins):
    build = runpy.run_path(str(root / "scripts/build_feedback_check.py"))["build"]
    current = delivery["policy"](build(tmp_path / "Follow.pyz", release="R10.49.16"))
    assert current["schema"] == "autograde.batch-feedback-check.v2"
    expected = original(current)
    expected.update(schema=current["schema"], release="R10.49.16")
    assert delivery["evidence"](encoded(expected), "standard", current) == encoded(expected)
    for ed, policy, item in (("standard", pins, expected), ("standard", current, original(pins)),
                             ("google", current, expected),
                             ("standard", current, dict(expected, schema=pins["schema"]))):
        with pytest.raises(ValueError):
            delivery["evidence"](encoded(item), ed, policy)
    for name in ("followup_retries", "followup_improved", "followup_compared", "followup_confirmed",
                 "followup_private_denials"):
        assert expected["metrics"][name] == 20
        for value in (None, 19, "20", True):
            with pytest.raises(ValueError):
                delivery["evidence"](encoded(dict(expected, metrics={**expected["metrics"], name: value})),
                                     "standard", current)
    for instructor_only in (True, False):
        page = delivery["start"](current, instructor_only=instructor_only)
        assert "피드백 이후 변화" in page and "수업 화면 7장" in page and "R10.49.15" not in page
        assert page.index("시험 분반에서 피드백 보내기") < page.index("공통 피드백 작성")
        assert "모의 채점에서는 학생에게 메시지가 전송되지 않습니다" in page
        assert ("Autograde 교수자용" in page) == instructor_only
        assert "@INTRO@" not in page and "@TRIAL@" not in page
        assert ("operations/" in page) != instructor_only
        assert (current["schema"] in page) != instructor_only
    assert "피드백 이후 변화" not in delivery["start"](pins)


def test_guided_and_followup_require_distinct_installations_and_checks(tmp_path):
    build = runpy.run_path(str(root / "scripts/build_feedback_check.py"))["build"]
    old = delivery["policy"](build(tmp_path / "Previous.pyz", release=delivery["FOLLOWUP"]))
    current = delivery["policy"](build(tmp_path / "Guided.pyz", release=delivery["GUIDED"]))
    assert current["schema"] == old["schema"]
    assert current["tool"] != old["tool"]
    for edition in ("google", "standard"):
        assert current["kits"][edition] != old["kits"][edition]
        for target, other in ((current, old), (old, current)):
            result = dict(original(target, edition), schema=target["schema"], release=target["release"])
            assert delivery["evidence"](encoded(result), edition, target) == encoded(result)
            for changes in ({"release": other["release"]}, {"kit_sha256": other["kits"][edition]},
                            {"tool_sha256": other["tool"]}):
                with pytest.raises(ValueError):
                    delivery["evidence"](encoded({**result, **changes}), edition, target)
    for instructor_only in (True, False):
        html = delivery["start"](current, instructor_only=instructor_only)
        assert 'class="action primary" href="faculty/workshop.html"' in html
        assert html.count('class="action primary"') == 1
        assert "수업 화면 9장" in html and "입력 비교" in html
        assert "faculty/workshop.html" not in delivery["start"](old, instructor_only=instructor_only)
        assert ("check-files.html" in html) != instructor_only
        assert ("operations/" in html) != instructor_only
        assert "@PRACTICE_" not in html
    guide = delivery["_text"]("md", current["release"])
    assert "3분 수업 체험 시작" in guide and "학생 A → 확인했어요" in guide
    assert "@PRACTICE_" not in guide and "R10.49.16" in guide
