"""Replay the AMD64 receipt contract without launching containers or materializing runtime ZIPs."""
from hashlib import sha256
import json
import os
from pathlib import Path
import sys

import pytest

if os.name != "posix":
    pytest.skip("POSIX QA harness", allow_module_level=True)

saved = sys.path[:]
try:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "isolated"))
    import check_publication_amd64 as host
finally:
    sys.path[:] = saved

COURSE = host.ubuntu_release.COURSE


def test_previous_build_only_record_remains_replayable():
    old = Path(__file__).resolve().parents[2] / "docs/testing/assets/seat128/amd64.json"
    row = json.loads(old.read_bytes())
    assert sha256(host.driver()).hexdigest() == row["driver_sha256"]
    assert {ed: host.expected(ed) for ed in host.kit.EDITIONS} == row["editions"]
    assert all("component_http" not in report for report in row["editions"].values())


def test_new_probe_exercises_real_internal_routes_only():
    code = host.driver(COURSE)
    assert code.startswith(host.driver())
    assert b"deploy.readiness(profile)" in code and b"--isolated" in code
    assert b"node_modules/next/dist/bin/next" in code
    assert host.expected("standard", COURSE)["component_http"] == dict.fromkeys(
        ["api", "web", "api_route", "next", "student_bootstrap", "student_portal",
         "instructor_login", "instructor_portal"], True)
    with pytest.raises(ValueError):
        host.driver("not-a-release")


@pytest.mark.parametrize("defect", ["full", "denial", "other-release", "mixed-kit", "readiness", "cleanup", "google",
                                    "stale-driver", "approval", "grading"])
def test_new_record_rejects_modified_or_exaggerated_evidence(tmp_path, monkeypatch, defect):
    folder = tmp_path.resolve()
    path = folder / "result.json"

    def assemble(media, edition, arch, *, release):
        assert (media, arch, release) == (folder, "amd64", COURSE)
        return {"sha256": sha256((release + edition).encode()).hexdigest()}

    monkeypatch.setattr(host.kit, "assemble", assemble)
    monkeypatch.setattr(host.kit.installer, "build", lambda *, release: release.encode())
    report = host.receipt(folder, COURSE)
    path.write_bytes(host.x86.encode(report))
    host.verify(folder, path, COURSE)
    standard = report["editions"]["standard"]
    if defect == "full":
        standard["full_service_started"] = True
    elif defect == "denial":
        del standard["startup_denied"]
    elif defect == "other-release":
        standard["launcher"]["release"] = host.ubuntu_release.DEFAULT
    elif defect == "mixed-kit":
        report["handoff_sha256"]["standard"] = report["handoff_sha256"]["google"]
    elif defect == "readiness":
        del standard["component_http"]["api_route"]
    elif defect == "cleanup":
        standard["temporary_runtime_removed"] = False
    elif defect == "google":
        report["editions"]["google"]["synthetic_google_config"] = False
    elif defect == "stale-driver":
        report["driver_sha256"] = sha256(host.driver()).hexdigest()
    elif defect == "approval":
        report["production_approved"] = True
    elif defect == "grading":
        report["grading_tested"] = True
    path.write_bytes(host.x86.encode(report))
    with pytest.raises(ValueError):
        host.verify(folder, path, COURSE)
