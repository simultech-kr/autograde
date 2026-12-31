"""Timing and CLI guards for the manual Docker deadline drill."""
from datetime import datetime, timedelta, timezone
import json
import sys

import pytest

import check_mixed_course_load as drill
import mixed_course_view


def sample(index, seconds):
    start = datetime(2026, 1, 1, tzinfo=timezone.utc)
    return dict(begin=start, ack=start, received=start, dispatch=start, running=start,
                graded=start + timedelta(seconds=1), due=start + timedelta(seconds=2),
                published=start + timedelta(seconds=2), visible=start + timedelta(seconds=seconds),
                polls=3, score=60, position=index)


def test_target_counts_slowest_even_when_p95_met_and_counts_scheduled_wait():
    rows = [sample(i, 3 if i < 20 else 3.000001) for i in range(1, 21)]
    summary = drill.summarize(rows, 3)
    assert summary["durations_seconds"]["received_to_visible"] == dict(min=3, p95=3, max=3.000001)
    assert summary["over_target"] == 1
    assert drill.summarize(rows, 3.000001)["over_target"] == 0
    assert drill.summarize(rows, None)["over_target"] is None
    assert summary["graded_before_cutoff"] == 20
    assert summary["published_before_cutoff"] == 0


def test_changing_clock_cannot_make_the_drill_pass():
    row = sample(1, 3)
    row["published"] = row["received"]
    with pytest.raises(AssertionError, match="Nonmonotonic"):
        drill.summarize([row], 10)


@pytest.mark.parametrize("argument", ["0", "-1", "nan", "inf", "existing", "mutable", "html", "same"])
def test_invalid_inputs_stop_before_docker(tmp_path, monkeypatch, argument):
    target = tmp_path / "results.json"
    target.write_text("existing")
    image = "local/image@sha256:" + "0" * 64
    if argument == "existing":
        options = ["--output", str(target)]
    elif argument == "html":
        options = ["--html", str(target)]
    elif argument == "same":
        target = tmp_path / "new.html"
        options = ["--html", str(target), "--output", str(target)]
    elif argument == "mutable":
        image, options = "local/image:latest", []
    else:
        options = ["--target-seconds", argument]
    monkeypatch.setattr(sys, "argv", ["drill", "--image", image, *options])
    monkeypatch.setattr(drill.subprocess, "run", lambda *a, **k: pytest.fail("Docker called"))
    with pytest.raises(SystemExit) as failure:
        drill.main()
    assert failure.value.code == 2 and (tmp_path / "results.json").read_text() == "existing"
    assert not (tmp_path / "new.html").exists()


@pytest.mark.parametrize("name,verdict", [
    ("mixed-asgi", "목표 시간 미지정"),
    ("example-target-met-asgi", "목표 충족"),
    ("example-target-exceeded-pilot", "목표 초과"),
])
def test_offline_field_report_includes_policies_and_exact_verdict(name, verdict):
    sample = drill.ROOT / "docs/testing/assets/field-load" / (name + ".json")
    data = json.loads(sample.read_text(encoding="utf-8"))
    data["docker"]["version"] = "<script>alert('bad')</script>"
    text = mixed_course_view.render(data)
    assert verdict in text and "<script" not in text
    assert "Python · 마감 후 공개" in text and "C · 즉시 공개" in text
    assert text.count('<i aria-hidden="true"') == 10
    assert "마감 전 공개 0건" in text
    data["synthetic"] = False
    with pytest.raises(ValueError):
        mixed_course_view.render(data)
