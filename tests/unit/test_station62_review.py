"""Local criteria are explicit, pinned, and evaluated per wave after verifying both source reports."""
import json
import os
from pathlib import Path
import subprocess
import sys
from zipfile import ZipFile

import pytest

if sys.platform not in ("darwin", "linux"):
    pytest.skip("Station review requires a POSIX reader", allow_module_level=True)

from scripts import build_station62_review as release, station62_review as review
from tests.unit.test_station62_vm import fixture, TOOL_PIN

encode = review.field.encode


def setup(root, station=TOOL_PIN):
    spec, reports = fixture()
    for name, files in reports.items():
        (root / name).mkdir()
        if station != TOOL_PIN:
            row = json.loads(files["receipt.json"])
            files = review.field.outputs(row, spec, station)
        for key, data in files.items():
            (root / name / key).write_bytes(data)
    return {"arm64": dict(sha256=station, spec=spec)}


@pytest.mark.parametrize("n,count", [(1, 20), (19, 20), (20, 20), (21, 40), (40, 40)])
def test_round_to_the_required_load_and_pin(n, count):
    row = review.plan("arm64", "standard", n, 30000, 45000)
    raw = encode(row)
    assert row["students"] == count and review.read_plan(raw, review.digest(raw)) == row
    for bad in (raw + b" ", encode(dict(row, students=60-count)), encode(dict(row, enrollment=True)),
                encode(dict(row, notes="extra")), raw.replace(b'"cpu":', b'"cpu":"arm64","cpu":')):
        with pytest.raises(ValueError):
            review.read_plan(bad, review.digest(bad))
    with pytest.raises(ValueError):
        review.read_plan(raw, "a" * 64)


@pytest.mark.parametrize("n,p95,worst", [(0, 1, 1), (41, 1, 2), (True, 1, 1), (2, True, 2), (2, 0, 1),
                                         (2, 200, 199), (2, 2, 86400001), (2, 1.001, 2)])
def test_refuse_ambiguous_scope(n, p95, worst):
    with pytest.raises(ValueError):
        review.plan("amd64", "standard", n, p95, worst)


@pytest.mark.parametrize("value", ["-1", " 0.2", "NaN", "inf", "1e3", "1.0001"])
def test_invalid_seconds(value):
    with pytest.raises(ValueError):
        review.seconds(value)


@pytest.mark.parametrize("p95,worst,met", [(28693, 28810, True), (28692, 28810, False),
                                          (28693, 28809, False), (1, 2000, False)])
def test_check_each_limit_in_milliseconds(tmp_path, p95, worst, met):
    root = tmp_path.resolve()
    catalog = setup(root)
    base = review.plan("arm64", "standard", 20, p95, worst)
    row = review.compare(catalog, base, review.digest(encode(base)), root / "standard", root / "standard-load")
    assert row["within_limits"] is met and row["production_approved"] is False
    assert row["waves"] == dict(first=dict(p95=26664, max=27766), final=dict(p95=28693, max=28810))


@pytest.mark.parametrize("bad", ["edition", "size", "swapped", "station", "receipt.json", "verified.json",
                                 "summary.json", "RESULT.html", "extra", "alias", "hardlink"])
def test_no_partial_acceptance(tmp_path, bad):
    root = tmp_path.resolve()
    catalog = setup(root)
    base = review.plan("arm64", "standard", 21 if bad == "size" else 20, 10000, 15000)
    first, second = root / "standard", root / "standard-load"
    if bad == "edition":
        first = root / "google"
    elif bad == "swapped":
        first, second = second, first
    elif bad == "station":
        catalog["arm64"]["sha256"] = "f" * 64
    elif bad == "alias":
        (root / "alias").symlink_to(second, target_is_directory=True)
        second = root / "alias"
    elif bad == "hardlink":
        (root / "link").hardlink_to(first / "receipt.json")
    elif bad != "size":
        (second / bad).write_bytes(b"changed")
    with pytest.raises(ValueError, match="결과를 확인"):
        review.compare(catalog, base, review.digest(encode(base)), first, second)


def test_refuse_changed_station_before_opening_zip():
    with pytest.raises(ValueError, match="지문"):
        release.reader(b"not a zip", release.ISSUED["arm64"])


def test_standalone_offline_reviewer(tmp_path):
    media = os.environ.get("AUTOGRADE_SOURCE_TEST_KITS")
    if not media or sys.version_info[:2] != (3, 12) or not os.getuid():
        pytest.skip("Use the .62 station media and an unprivileged Python 3.12")
    root = tmp_path.resolve()
    station = Path(media) / ("Autograde-Station-" + review.RELEASE)
    tool, baseline = root / release.NAME, root / "plan.json"
    made = release.build(station, tool)
    assert release.build(station, tool, check=True) == dict(made, checked=True)
    with ZipFile(tool) as z:
        assert all(k.endswith(".py") for k in z.namelist())
        assert b"def child(" not in z.read("scripts/station62_reader.py")
    setup(root, release.ISSUED["arm64"])

    def command(mode, args, status):
        result = subprocess.run([sys.executable, "-ISB", tool, mode, *args, "--json"], cwd=root, timeout=10,
                                capture_output=True)
        assert result.returncode == status, (result.stdout, result.stderr)
        row = json.loads(result.stdout)
        assert row["ok"] is (status == 0) and row["code"] == status
        return row

    for i, (ed, n, target, status) in enumerate([("standard", 20, "28.810", 0), ("google", 21, "0.05", 3)]):
        baseline = root / f"plan-{i}.json"
        args = ["--cpu", "arm64", "--edition", ed, "--enrollment", str(n), "--p95-seconds", target,
                "--max-seconds", target, "--output", baseline]
        pin = command("plan", args, 0)["plan_sha256"]
        command("plan", args, 1)
        html = root / f"review-{i}.html"
        params = ["--plan", baseline, "--plan-sha256", pin, "--rehearsal", root / ed, "--capacity",
                  root / (ed + "-load"), "--output"]
        command("compare", [*params, root / ed / "forbidden.html"], 1)
        row = command("compare", [*params, html], status)
        assert row["evidence_verified"] and row["review"]["within_limits"] is (status == 0)
        assert review.digest(html.read_bytes()) == row["report_sha256"]
        stamp = html.stat().st_mtime_ns
        assert command("compare", [*params, html, "--check"], status)["read_only"]
        assert html.stat().st_mtime_ns == stamp
        command("compare", [*params, html], 1)
        html.write_bytes(b"changed")
        command("compare", [*params, html, "--check"], 1)
        assert html.read_bytes() == b"changed"
