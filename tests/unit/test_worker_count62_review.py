"""The developer sizing study never changes which reports are valid field trials."""
import json
import os
from pathlib import Path
import sys

import pytest

if os.name != "posix":
    pytest.skip("Ubuntu VM host tests require POSIX file paths", allow_module_level=True)

ROOT = Path(__file__).resolve().parents[2]
original = sys.path[:]
sys.path.insert(0, str(ROOT / "tests/isolated/classroom_vm"))
try:
    from practice import worker_count62_review as check
finally:
    sys.path[:] = original


def sample(workers):
    # Structural fixture only. This is never published as an eight-worker measurement.
    result = json.loads((ROOT / "docs/testing/assets/station80-arm/google-load/receipt.json").read_bytes())
    result["workers"] = result["metrics"]["workers"] = workers
    return dict(schema="autograde.worker-study.v1", workers=workers, grading_limit=workers, synthetic=True,
                capacity=result, production_approved=False, scratch_removed=True)


@pytest.mark.parametrize("workers", [4, 8])
def test_owner_selects_pool_size_and_release(workers):
    data = sample(workers)
    before = json.dumps(data)
    check.validate(data, workers)
    assert before == json.dumps(data)
    with pytest.raises(ValueError):
        check.validate(data, 12-workers)


@pytest.mark.parametrize("path, bad", [
    ("grading_limit", 4), ("workers", 4), ("workers", True), ("scratch_removed", False),
    ("production_approved", True), ("private", "unexpected"),
    ("capacity.workers", 4), ("capacity.metrics.workers", 4), ("capacity.metrics.previous_verified", 39),
    ("capacity.refresh.samples", 79), ("capacity.verified", True), ("capacity.clean_stop", False),
    ("capacity.server_sha256", "a"*64), ("capacity.compact_sha256", "d"*64), ("capacity.edition", "standard"),
    ("capacity.students", 20), ("capacity.metrics.final_visible_seconds.p95", 0.1),
    ("capacity.waves.first.running_peak", 9), ("capacity.waves.first.submissions", 41),
])
def test_reject_incomparable_evidence(path, bad):
    data = sample(8)
    dest = data
    for key in path.split(".")[:-1]:
        dest = dest[key]
    dest[path.split(".")[-1]] = bad
    with pytest.raises(ValueError):
        check.validate(data, 8)


def readings(i, workers):
    return dict(index=i, workers=workers, cpu_count=8, memory_available_min_kib=1024,
                memory_total_kib=8000000, memory_available_start_kib=6600000, memory_available_end_kib=6200000,
                cpu_busy_pct=50, cpu_iowait_pct=10, oom_kills=0, start_monotonic_ms=300000*i,
                end_monotonic_ms=300000*i+240000, duration_ms=240000, interval_ms=1000, samples=241,
                peak_runnable=4, cpu_pressure_some_us=1000, memory_pressure_some_us=None,
                memory_pressure_full_us=None)


@pytest.mark.parametrize("key, value", [
    ("index", True), ("oom_kills", False), ("oom_kills", 1), ("samples", 1),
    ("interval_ms", 1), ("memory_available_start_kib", 0), ("memory_available_min_kib", 6500000),
    ("cpu_busy_pct", float("nan")), ("cpu_iowait_pct", 60), ("memory_pressure_full_us", "private"),
    ("extra", True), ("duration_ms", 1),
])
def test_inconsistent_resource_evidence_rejected(key, value):
    with pytest.raises(ValueError):
        check.check_resources(dict(readings(1, 4), **{key: value}), 1, 4, 233.7, None)


def test_ordered_samples_and_separate_waves(tmp_path):
    directory = tmp_path.resolve()
    for i, (name, workers) in enumerate(zip(check.FILES, check.SEQUENCE, strict=True), 1):
        resource = readings(i, workers)
        (directory/(name+".json")).write_text(json.dumps(sample(workers)))
        (directory/(name+".resources.json")).write_text(json.dumps(resource))
    report = check.summarize(directory)
    assert report["field_acceptance"] is report["production_approved"] is False
    assert report["median_of_two"]["8"]["first"]["visible_p95"] == 56.384
    assert report["median_of_two"]["4"]["final"]["visible_p95"] == 53.695
    resource.update(start_monotonic_ms=1000000, end_monotonic_ms=1240000)
    (directory/(name+".resources.json")).write_text(json.dumps(resource))
    with pytest.raises(ValueError):
        check.summarize(directory)
