"""No example timing data may stand in for a real four-run observation."""
from base64 import b64encode
from hashlib import sha256
import os
from pathlib import Path
import sys

import pytest

if os.name != "posix":
    pytest.skip("POSIX developer test", allow_module_level=True)

original = sys.path[:]
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests/isolated/classroom_vm"))
try:
    from practice import engine_report83 as report
finally:
    sys.path[:] = original


def model():
    rows = []
    for i, name in enumerate(report.engine83.ROUNDS):
        wave = dict(visible_p95=45, visible_max=60, queue_p95=25, grading_p95=10)
        waves = dict(first=dict(wave, visible_max=61 if i == 0 else 60),
                     final=dict(wave, visible_p95=45.001 if i == 1 else 45))
        rows.append(dict(name=name, waves=waves, portal_results=80, previous_verified=40,
                         verified_latest=40, data_fs="tmpfs" if "ram" in name else "ext4"))
    return dict(measurements=rows, median_of_two={"tmpfs": rows[2]["waves"], "ext4": rows[3]["waves"]})


def service():
    return report.engine_unit83.replay(ROOT / "docs/testing/assets/engine-unit83-arm")


def test_displays_all_eight_waves_with_independent_limit_and_offline_script():
    data = report.render(model(), service()).decode()
    assert data.count("tr data-p95=") == 8
    assert "45초 · 6 / 8회 이내" in data
    assert data.count('class="late">최장 초과') == data.count('class="late">P95 초과') == 1
    assert 'src="' not in data and 'href="' not in data and "default-src 'none'" in data
    assert "sha256-" + b64encode(sha256(report.SCRIPT.encode()).digest()).decode() in data
    assert "@SCRIPT@" not in data


@pytest.mark.parametrize("fault", ("missing", "order", "reported", "last", "best", "binary", "residue"))
def test_never_infer_success_for_missing_or_unverified_results(fault):
    study, unit = model(), service()
    rows = study["measurements"]
    if fault == "missing":
        rows.pop()
    if fault == "order":
        rows.reverse()
    if fault == "reported":
        rows[0]["portal_results"] = 79
    if fault == "last":
        rows[1]["verified_latest"] = 39
    if fault == "best":
        rows[-1]["previous_verified"] = 39
    if fault == "binary":
        unit["observed"]["inputs"][report.engine_unit83.TOOL] = "c" * 64
    if fault == "residue":
        unit["observed"]["residual_mounts"] = 1
    with pytest.raises(ValueError):
        report.render(study, unit)
