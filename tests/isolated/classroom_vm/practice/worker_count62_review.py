"""Developer benchmark only. Keep the four-worker .62 field contract and its receipts unchanged."""
from functools import lru_cache
import json
from pathlib import Path
from statistics import median
import sys
from types import ModuleType, SimpleNamespace

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT))
from scripts.delivery_signature.verify import _unique, _require
from scripts.qa_files import _read
from scripts.station61_validate import _consistent, _shape, packed_rules
from scripts.portal_update import receipt_install as release

CLASSROOM = "2773dc999b097cd1d772f9394329ad42101d6d956f84088cad321b2d7fbae275"
COMPACT = "fd67b7fd360c600706fdedbe6a6fb096f1eea2861d3be590a0d66bffb7a80f20"
INVALID = "Inconsistent .62 worker-count measurement"
SEQUENCE = (4, 8, 8, 4)
FILES = tuple(f"{i:02d}-w{n}" for i, n in enumerate(SEQUENCE, start=1))


@lru_cache(maxsize=2)
def _rules(workers):
    # Only the reviewed local verifier is compiled, never a module supplied by a guest.
    _require(type(workers) is int and workers in SEQUENCE, INVALID)
    base = ROOT / "tests/isolated"
    raw = packed_rules(_read(base / "capacity_report.py", 64 << 10),
                       _read(base / "classroom_vm/first_class_verify.py", 64 << 10))
    _require(raw.count(b'"workers": 4,') == 2 and raw.count(b"running <= 4)") == 1, INVALID)
    raw = raw.replace(b'"workers": 4,', b'"workers": TRIAL_WORKERS,')
    raw = raw.replace(b"running <= 4)", b"running <= TRIAL_WORKERS)")
    rules = ModuleType("worker_count_rules")
    rules.TRIAL_WORKERS = workers
    exec(compile(raw, "worker_count_rules", "exec"), vars(rules))
    return rules


def validate(row, workers):
    """Require a measured slot limit equal to the declared pool for both comparison groups."""
    try:
        _shape(row)
        _require(type(workers) is int and workers in SEQUENCE and type(row) is dict
                 and set(row) == {"schema", "workers", "grading_limit", "capacity",
                                  "production_approved", "synthetic", "scratch_removed"}
                 and row["schema"] == "autograde.worker-study.v1"
                 and row["production_approved"] is False and row["synthetic"] is row["scratch_removed"] is True
                 and row["workers"] == row["grading_limit"] == workers, INVALID)
        rules = _rules(workers)
        trial = row["capacity"].copy()
        _require(trial["edition"] == "google" and trial["students"] == 40 and
                 trial["release"] == release.VERSION == "R10.49.62", INVALID)
        spec = SimpleNamespace(VERSION=release.VERSION, WHEEL=release.WHEEL, SETUP_PIN=release.SETUP_PIN,
            DELIVERIES={"Autograde-Server-R10.49.62-google-ubuntu-arm64.zip": CLASSROOM})
        refresh = trial.pop("refresh")
        rules.validate_installation(trial, spec, "ubuntu-arm64", dict(kit_sha256=COMPACT, page_sha256=None))
        rules._validate_refresh(refresh, trial, rules)
        _consistent(trial, refresh, 40)
    except (KeyError, TypeError, ValueError, ArithmeticError, IndexError, RecursionError, AttributeError):
        raise ValueError(INVALID) from None


def measurements(row):
    result = {}
    for name, wave in row["capacity"]["waves"].items():
        metrics = row["capacity"]["metrics"]
        result[name] = dict(
            queue_peak=wave["queue_peak"], running_peak=wave["running_peak"],
            queue_p95=wave["receipt_to_running_seconds"]["p95"],
            grading_p95=wave["running_to_graded_seconds"]["p95"],
            receipt_p95=metrics[name + "_receipt_seconds"]["p95"],
            visible_p95=metrics[name + "_visible_seconds"]["p95"],
            visible_max=metrics[name + "_visible_seconds"]["max"],
        )
    return result


def check_resources(values, index, workers, elapsed, previous):
    """Apply the VM reader's bounds also when only the exported files are available."""
    _shape(values)
    integers = {"index", "workers", "cpu_count", "oom_kills", "memory_total_kib", "interval_ms",
                "start_monotonic_ms", "end_monotonic_ms", "duration_ms", "samples", "peak_runnable",
                "memory_available_min_kib", "memory_available_start_kib", "memory_available_end_kib"}
    pressures = {"cpu_pressure_some_us", "memory_pressure_some_us", "memory_pressure_full_us"}
    percentages = {"cpu_busy_pct", "cpu_iowait_pct"}
    _require(type(values) is dict and values.keys() == integers | pressures | percentages
             and all(type(values[k]) is int for k in integers)
             and all(values[k] is None or type(values[k]) is int for k in pressures)
             and all(type(values[k]) in (int, float) and 0 <= values[k] <= 100 for k in percentages)
             and sum(values[k] for k in percentages) <= 100.001, INVALID)
    start, end = values["start_monotonic_ms"], values["end_monotonic_ms"]
    minimum, total = values["memory_available_min_kib"], values["memory_total_kib"]
    _require(values["index"] == index and values["workers"] == workers
             and values["oom_kills"] == 0 and values["cpu_count"] == 8
             and 6 << 20 <= total <= 8 << 20 and minimum > 0
             and all(minimum <= values[k] <= total for k in ("memory_available_start_kib", "memory_available_end_kib"))
             and values["interval_ms"] == 1000 and 2 <= values["samples"] <= 3602
             and (previous is None or previous <= start)
             and 0 < end - start == values["duration_ms"] <= 3600000
             and end - start + 100 >= elapsed * 1000
             and (values["samples"] - 2) * 950 <= end - start <= (values["samples"] - 1) * 20000, INVALID)
    return end


def summarize(directory):
    # Require four independent, ordered runs. Never average across first and repeat submissions.
    groups, records, ended = {}, [], None
    for index, (stem, workers) in enumerate(zip(FILES, SEQUENCE, strict=True), start=1):
        row, resources = [json.loads(_read(directory / (stem + suffix), 1 << 20), object_pairs_hook=_unique)
                          for suffix in (".json", ".resources.json")]
        validate(row, workers)
        ended = check_resources(resources, index, workers, row["capacity"]["elapsed_seconds"], ended)
        values = measurements(row)
        groups.setdefault(str(workers), []).append(values)
        records.append(dict(file=stem, workers=workers, cpu_busy_pct=resources["cpu_busy_pct"],
                            minimum_available_mib=round(resources["memory_available_min_kib"] / 1024, 1),
                            retries=row["capacity"]["metrics"]["retries"], waves=values))
    pairs = {}
    for key, group in groups.items():
        pairs[key] = {name: {k: median(x[name][k] for x in group) for k in group[0][name]}
                      for name in ("first", "final")}
    return dict(release=release.VERSION, cpu="arm64", vcpus=8, edition="google", students=40,
                sequence=SEQUENCE, measurements=records, median_of_two=pairs,
                synthetic=True, production_approved=False, field_acceptance=False)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("Usage: worker_count62_review.py VERIFIED_DEVELOPER_RESULTS")
    print(json.dumps(summarize(Path(sys.argv[1]).absolute()), sort_keys=True, indent=2))
