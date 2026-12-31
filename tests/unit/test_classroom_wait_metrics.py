"""Synthetic classroom timings and report projection. No student account, server or installation."""
from base64 import b64encode
from decimal import Decimal, ROUND_CEILING
from hashlib import sha256
import json
import re
import sys

import pytest

if sys.platform not in ("linux", "darwin"):
    pytest.skip("Institutional delivery runs on Linux and macOS", allow_module_level=True)

from scripts import build_classroom_wait as build
from scripts import classroom_wait_metrics as metrics

WAVES = ("first", "second")
PRIVATE = "private-test-marker"


@pytest.fixture
def row():
    raw = (build.ASSETS / "standard.json").read_bytes()
    assert sha256(raw).hexdigest() == build.PINS["standard"]
    return json.loads(raw)


def _upper_ms(value):
    return float((Decimal(value) / 1_000_000).quantize(Decimal("0.001"), rounding=ROUND_CEILING))


def test_archived_two_worker_timings_and_deadlines(row):
    result = build.verified(row, "standard", 2)
    assert set(result) == set(WAVES)
    for wave in WAVES:
        whole = row[wave]["samples"]
        assert set(result[wave]) == {"all", "web", "ide", "finish"}
        for route, rank in (("all", 38), ("web", 19), ("ide", 19)):
            group = [r for r in whole if route == "all" or r["route"] == route]
            assert len(group) == (40 if route == "all" else 20)
            for phase in ("receipt", "visible", "published", "wait", "grade", "release", "read"):
                values = sorted(r[phase] for r in group)
                assert result[wave][route][phase] == {
                    "p95": _upper_ms(values[rank - 1]), "max": _upper_ms(values[-1])}
        margins = [s["margin"] for s in whole]
        assert result[wave]["finish"] == dict(
            min_margin_us=min(margins), max_margin_us=max(margins),
            published_after_deadline=sum(s["published"] > s["margin"] for s in whole),
            visible_after_deadline=sum(s["published"] + s["read"] > s["margin"] for s in whole))


@pytest.mark.parametrize("count,rank", [(20, 19), (40, 38)])
def test_nearest_rank_rounds_up_without_expanding_exact_milliseconds(count, rank):
    rows = [{"receipt": i * 1000 + (1 if i == rank else 0)} for i in range(count, 0, -1)]
    assert metrics._rank(rows, "receipt") == dict(p95=(rank + 1) / 1000, max=count / 1000)
    assert metrics._rank(rows, "receipt", ceiling=False) == dict(p95=rank / 1000, max=count / 1000)


def test_deadline_equality_is_not_late_and_student_read_can_follow_publication(row):
    wave = row["first"]
    entry = wave["samples"][0]
    published = entry["published"]
    visible = published + entry["read"]
    assert 0 < published < visible < 100_000_000
    def late(margin):
        entry["margin"] = margin
        finish = metrics.summarize(wave, second=False)["finish"]
        return finish["published_after_deadline"], finish["visible_after_deadline"]

    previous, seen = late(visible)
    assert late(visible - 1) == late(published) == (previous, seen + 1)
    assert late(published - 1) == (previous + 1, seen + 1)


@pytest.mark.parametrize("field,value", [
    ("archive_sha256", "0" * 64), ("source_commit", "0" * 40), ("wheel_sha256", "0" * 64),
    ("platform", "ubuntu"), ("image", "other"), ("operator_zip", "google"), ("synthetic", 1),
    ("passed", False), ("production_approved", 0), ("hardware_seats", 40), ("local_https", False),
    ("worker_count", 2.0), ("live_workers", 4), ("grading_limit", 4), ("unresolved", [0, 1]),
    ("students", 40.0), ("published", 79), ("deadline_checks", 3), ("personal_deadlines", 1),
    ("restored.source_downloads", 79), ("restored.other_downloads_denied", 39),
    ("restored.repeat_backup", False), ("restored.report_revisions", 5),
    ("restored.instructor_session_rejected", 1), ("restored.ide_sessions_rejected", 19),
    ("routes.1.https.student_portal", False), ("routes.0.internal.api", 1),
    ("history_teacher_denied", False), ("overlap.checking_at_first_poll", 1),
    ("overlap.ungraded", 0), ("overlap.validation", "unknown"), ("overlap.passed_after_drain", False),
    ("pending_on_board", 39), ("pending_on_board", 41), ("setup_seconds.p95", True),
    ("practice_seconds.p95", 0.0), ("practice_seconds.max", 361.0), ("setup_seconds.max", 0.1),
    ("practice_seconds.max", float("inf")), ("bytes", True), ("retained_empty_directories", 2),
    ("scratch_removed", 0), ("student_id", PRIVATE), ("first.samples.0.student", PRIVATE),
    ("second.server.receipt_to_publication_seconds.extra", PRIVATE), ("first.server.submissions", 40.0),
    ("first.server.receipt_to_running_seconds.p95", 0.0), ("first.server.running_to_graded_seconds.max", 0),
    ("first.samples.0.route", "unrecorded"), ("first.samples.0.slow", 0), ("first.samples.0.replay", 1),
    ("first.samples.0.grade", 0), ("first.samples.0.receipt", 0), ("first.samples.0.wait", -1),
    ("first.samples.0.read", 600_000_001), ("first.samples.0.release", True),
    ("first.samples.0.visible", 1), ("first.samples.0.published", 1), ("first.samples.0.margin", 0),
    ("first.samples.0.margin", 100_000_001), ("second.samples.0.margin", 25_100_001),
    ("second.samples.0.margin", 1.0), ("second.samples.0.replay", True),
])
def test_reject_altered_or_identifying_record(row, field, value):
    destination = row
    *parts, final = field.split(".")
    for key in parts:
        destination = destination[int(key) if key.isdigit() else key]
    destination[final] = value
    with pytest.raises(ValueError) as error:
        build.verified(row, "standard", 2)
    assert PRIVATE not in str(error.value)


@pytest.mark.parametrize("edition,workers", [
    ("google", 2), ("other", 2), ("standard", "2"), ("standard", True), ("standard", 8)])
def test_edition_and_worker_identity_cannot_be_relabelled(row, edition, workers):
    with pytest.raises(ValueError):
        build.verified(row, edition, workers)


def test_four_workers_must_also_have_an_explicit_grading_limit(row):
    row.update(live_workers=4, worker_count=4)
    assert "grading_limit" not in row
    with pytest.raises(ValueError):
        build.verified(row, "standard", 4)


@pytest.mark.parametrize("change", ["missing", "extra", "missing_margin", "order", "read_clock",
                                    "skew_replay", "skew_slow", "skew_route"])
def test_reject_incomplete_or_inconsistent_samples_even_when_counts_still_match(row, change):
    rows = row["first"]["samples"]
    if change == "missing":
        rows.pop()
    elif change == "extra":
        rows.append(rows[-1])
    elif change == "missing_margin":
        del rows[0]["margin"]
    elif change == "order":
        rows.reverse()
    elif change == "read_clock":
        rows[0]["read"] = rows[0]["visible"] - rows[0]["published"] + 1001
    elif change == "skew_route":
        rows[19]["route"] = "web"
        rows.sort(key=lambda r: (r["route"], r["visible"], r["receipt"]))
    else:
        flag = change.removeprefix("skew_")
        next(r for r in rows if r["route"] == "web" and r[flag])[flag] = False
        next(r for r in rows if r["route"] == "ide" and not r[flag])[flag] = True
    with pytest.raises(ValueError):
        build.verified(row, "standard", 2)


@pytest.fixture
def example():
    # Intentionally unrelated to the preserved measurements for either edition.
    def entry(n):
        return {wave: {route: {phase: {"p95": n + i + 0.01, "max": n + i + 0.99}
                               for i, phase in enumerate(metrics.PHASES)}
                       for route in metrics.ROUTES} for wave in WAVES}

    return {str(n): {"standard": entry(n), "google": entry(n * 10)} for n in (2, 4)}


def test_only_the_public_projection_is_embedded_and_csp_covers_the_final_bytes(example):
    for bundle in example.values():
        for report in bundle.values():
            report["first"]["finish"] = {"private_note": PRIVATE}
            report["second"]["web"]["read"] = PRIVATE
    body = build._render(example)
    assert "연습 ZIP을 받다가 중단돼 재시험 값을 사용했습니다." in body.decode()
    assert PRIVATE.encode() not in body
    assert not re.search(rb"__[A-Z_]+__", body)
    policy, = re.findall(rb'http-equiv="Content-Security-Policy" content="([^"]+)"', body)
    assert b"default-src 'none'" in policy and b"base-uri 'none'" in policy and b"form-action 'none'" in policy
    assert b"unsafe-inline" not in policy and b"unsafe-eval" not in policy
    for tag in (b"style", b"script"):
        content, = re.findall(b"<" + tag + b">(.*?)</" + tag + b">", body, re.S)
        token = b64encode(sha256(content).digest())
        assert tag + b"-src 'sha256-" + token + b"'" in policy
    for count, token in (("2", b"DATA"), ("4", b"DEFAULT_DATA")):
        raw, = re.findall(rb"const " + token + rb" = ([^\n]+);", body)
        visible = json.loads(raw)
        assert set(visible) == {"standard", "google"}
        for edition, report in visible.items():
            assert set(report) == set(WAVES)
            for wave, groups in report.items():
                assert set(groups) == {"web", "ide", "all"}
                for route, phases in groups.items():
                    assert set(phases) == {"receipt", "published", "visible"}
                    for key, value in phases.items():
                        assert value == example[count][edition][wave][route][key]


@pytest.mark.parametrize("value", ["<", ">", "&", float("nan")])
def test_reject_non_embeddable_projection(example, value):
    example["4"]["google"]["second"]["web"]["visible"]["p95"] = value
    with pytest.raises(ValueError):
        build._render(example)


def test_publication_is_exclusive_verification_is_read_only(example, tmp_path, monkeypatch):
    parent = tmp_path.resolve()
    dest = parent / build.NAME
    monkeypatch.setattr(build, "check", lambda media: (example, {"production_approved": False}))
    summary = build.build(parent, dest, verify=False)
    original = dest.read_bytes()
    assert summary["sha256"] == sha256(original).hexdigest()
    assert build.build(parent, dest, verify=True) == summary
    with pytest.raises((ValueError, FileExistsError)):
        build.build(parent, dest, verify=False)
    assert dest.read_bytes() == original
    dest.write_bytes(b"local notes")
    with pytest.raises(ValueError):
        build.build(parent, dest, verify=True)
    assert dest.read_bytes() == b"local notes" and list(parent.iterdir()) == [dest]


def test_changed_inputs_do_not_publish_partial_output(example, tmp_path, monkeypatch):
    parent = tmp_path.resolve()
    checks = iter(((example, {"size": 1}), (example, {"size": 2})))
    monkeypatch.setattr(build, "check", lambda media: next(checks))
    with pytest.raises(ValueError):
        build.build(parent, parent / build.NAME, verify=False)
    assert not list(parent.iterdir())
