"""Repeat the .62 lab developer suite without accumulating disposable copies of the media."""
import json
import os
from pathlib import Path
import stat

from scripts.maintenance import lab_node62, qa_run
from scripts.qa_files import _read, _require
from scripts.receipt_source import institution

ROOT = Path(__file__).resolve().parents[2]
# Release each verified set of test fixtures before starting the next group.
GROUPS = {
    "install": ("station62_builder", "station62_review", "station62_review_page", "institution_station62"),
    "capacity": ("station62_capacity",),
    "workers": ("station62_vm", "worker_count62_review", "worker_count62_child", "worker_count62_vm"),
    "previous": ("station61", "station61_bundle", "station61_capacity", "station61_capacity_report",
                 "station61_evidence", "station61_guest", "station61_report", "station61_start",
                 "station61_trial", "station61_validate"),
    "operations": ("qa_run", "lab_regression62", "lab_node62", "receipt_institution",
                   "institution_release_check", "readiness62", "portal_stability", "institution_diagnose",
                   "station_diagnose", "workspace_storage", "verified_builds"),
    "engine": ("engine83", "engine83_media", "build_engine83", "engine_unit83", "engine83_vm",
               "engine_report83", "engine_portal83"),
    "queue": ("queue_db", "queue_cli", "queue_page", "queue_cleanup", "grading_recovery",
              "platform_bundle_worker", "engine_fault84", "engine_fault84_queue"),
}
MODULES = tuple(name for group in GROUPS.values() for name in group)


def _bytes(folder):
    # Fixtures can include aliases to the installation originals.
    return sum(info.st_size for path in folder.rglob("*")
               if stat.S_ISREG((info := path.lstat()).st_mode))


def _free(folder):
    # These observations cover the whole volume, including unrelated activity.
    # A stats query cannot turn a completed verification into a failed one.
    try:
        statvfs = os.statvfs(folder)
        return statvfs.f_bavail * statvfs.f_frsize
    except OSError:
        return None


def _engine(media):
    """The optional kit need not be issued. If present it must match, even after tests."""
    from scripts import build_engine83
    if os.path.lexists(media / build_engine83.NAME):
        return build_engine83.publish(media, check=True)["files"]["SHA256SUMS"]
    return None


def _queue(media):
    """Check the optional standalone monitor against the original .62 operator and current source."""
    from scripts import build_queue84
    program = media / build_queue84.NAME
    if os.path.lexists(program):
        return build_queue84.build(media, program, check=True)["sha256"]
    return None


def _batch(media, directory, modules, station, tools, engine_pin, queue_pin=None):
    with qa_run.attempt(directory, media) as (work, result):
        count = qa_run.run_tests(ROOT, media, work, modules)
        folder = media / "Autograde-Station-R10.49.62"
        _require(institution.check_station(media, folder) == station
                 and institution.check_lab_tools(media) == tools
                 and _engine(media) == engine_pin and _queue(media) == queue_pin,
                 "시험 중 점검 파일이 변경돼 현재 묶음의 자료를 보존합니다.")
        result.update(tests=count, modules=list(modules), temporary_file_bytes=_bytes(work),
                      production_approved=False, passed=True)
        before = _free(directory)
    after = _free(directory)
    _require(json.loads(_read(directory / "verified.json", 32 << 10)) == result
             and json.loads(_read(directory / "summary.json", 32 << 10)) == dict(result, scratch_removed=True)
             and {p.name for p in directory.iterdir()} == {"verified.json", "summary.json"},
             "정리한 묶음의 검사 기록을 확인할 수 없습니다.")
    return dict(result, scratch_removed=True, free_bytes_before_cleanup=before, free_bytes_after_cleanup=after)


def run(media, output, station, tools):
    """The caller has already compared both reports with the fixed release pins."""
    with qa_run.attempt(output, media) as (work, result):
        engine_pin = _engine(media)
        queue_pin = _queue(media)
        node = lab_node62.run(ROOT, work)
        _require(GROUPS and len(MODULES) == len(set(MODULES)), "회귀시험 묶음을 확인하세요.")
        batches = {key: _batch(media, work / key, modules, station, tools, engine_pin, queue_pin)
                   for key, modules in GROUPS.items()}
        count = sum(group["tests"] for group in batches.values())
        # Sum the already retired scratch files plus the still-live small receipts and logs once.
        size = sum(group["temporary_file_bytes"] for group in batches.values()) + _bytes(work)
        result.update(release=station["release"], tests=count + node["tests"],
                      python_tests=count, modules=MODULES, windows=node,
                      batches=batches, largest_batch_bytes=max(b["temporary_file_bytes"] for b in batches.values()),
                      station_sha256=station["checksums_sha256"],
                      engine_checksums_sha256=engine_pin,
                      queue_sha256=queue_pin,
                      review_sha256=tools["timing_review"]["sha256"],
                      readiness_sha256=tools["readiness"]["sha256"],
                      windows_sha256=tools["windows_checksums_sha256"],
                      temporary_file_bytes=size, production_approved=False,
                      physical_seats_verified=False, passed=True)
    return json.loads(_read(output / "summary.json", 32 << 10))
