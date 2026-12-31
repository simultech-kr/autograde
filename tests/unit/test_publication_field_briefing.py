"""Offline .38 field summaries use synthetic records. No measurement is borrowed from a prior kit."""
from base64 import b64encode
from hashlib import sha256
import json
from pathlib import Path
import re
import runpy
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import classroom_publication_policy, field_briefing as viewer, publication_field_runner, ubuntu_arm_field
    from scripts.portal_update import lab_release, next_release
finally:
    sys.path.pop(0)

evidence = runpy.run_path(str(Path(__file__).with_name("test_ubuntu_classroom_4927.py")))["evidence"]


def fresh(arch, edition, workers):
    row = evidence(edition, arch=arch, workers=workers)
    row.update(kit_sha256=classroom_publication_policy.PUBLICATION[edition],
               arch="x86_64" if arch == "amd64" else "aarch64",
               runner_sha256=publication_field_runner.RUNNER)
    row["runs"][0]["checks"] = dict.fromkeys(viewer.CHECKS, True)
    return row


@pytest.mark.parametrize("version,arm,digest", [
    (29, False, "f8d73c0460b80cb3b34eda80d8c70ff2bd7ceb2c38697684d3d1e57ce5f873fd"),
    (30, False, "8da3555820987c7459cf84841a4c2b681d0c14fcac7416b5d47760d2051140e2"),
    (31, False, "87a1237e48adff82bb7fcf1bf7255770d6a48ba35d329462d8220d366c63bbe8"),
    (31, True, "0a517c2cfea41fa2570c847c38684cc2510aa3c34f827be713615be0ce22fc83"),
])
def test_issued_results_pages_stay_reproducible(version, arm, digest):
    view = viewer.render(target=version, ubuntu_arm_bundles=ubuntu_arm_field.BUNDLES if arm else None)
    assert sha256(view).hexdigest() == digest


@pytest.mark.parametrize("arch", ["arm64", "amd64"])
@pytest.mark.parametrize("edition", ["standard", "google"])
@pytest.mark.parametrize("workers", [4, 8])
def test_release_specific_evidence_and_content_policy(arch, edition, workers):
    pins = ubuntu_arm_field.BUNDLES if arch == "arm64" else None
    row = fresh(arch, edition, workers)
    assert viewer.identity(row, target=38) == (edition, row["arch"], workers)
    result = viewer.render([row], target=38, ubuntu_arm_bundles=pins)
    config = json.loads(result.split(b'id="config">')[1].split(b'</script>')[0])
    assert config["servers"] == classroom_publication_policy.PUBLICATION
    assert config["tool"] == publication_field_runner.RUNNER
    assert config["transfers"] == (pins or viewer.ubuntu.BUNDLES)
    assert config["ubuntu_arch"] == row["arch"]
    assert config["ubuntu_bundle"] == f"ubuntu-{arch}.zip"
    for tag in (b"script", b"style"):
        body, = re.findall(rb"<" + tag + rb">(.*?)</" + tag + rb">", result, re.S)
        digest = b64encode(sha256(body).digest())
        assert tag + b"-src 'sha256-" + digest + b"'" in result
    assert b"default-src 'none'" in result and b"@@" not in result
    assert b"R10.49.38" in result and b"R10.49.31" not in result
    assert all(prev.encode() not in result for prev in viewer.servers(31).values())
    with pytest.raises(ValueError, match="CPU"):
        viewer.render([row], target=38, ubuntu_arm_bundles=None if pins else ubuntu_arm_field.BUNDLES)
    with pytest.raises(ValueError):
        viewer.identity(dict(row, kit_sha256=viewer.servers(31)[edition]), target=38)
    with pytest.raises(ValueError):
        viewer.identity(dict(row, runner_sha256=viewer.ubuntu.RUNNER), target=38)
    with pytest.raises(ValueError):
        viewer.identity(dict(row, image_sha256="f" * 64), target=38)
    row["runs"][0]["web_capacity"]["first_receipt_seconds"] = {"p95": 1, "max": 5}
    with pytest.raises(ValueError, match="접수"):
        viewer.identity(row, target=38)


def test_reject_swapped_dependency_set_and_mac_only_evidence():
    pins = ubuntu_arm_field.BUNDLES
    with pytest.raises(ValueError, match="ARM64"):
        viewer.render(target=38, ubuntu_arm_bundles=dict(standard=pins["google"], google=pins["standard"]))
    row = fresh("arm64", "google", 4)
    with pytest.raises(ValueError, match="Ubuntu"):
        viewer.identity(dict(row, arch="arm64", os="Darwin"), target=38)


@pytest.mark.parametrize("arch", ["arm64", "amd64"])
def test_lab_results_bind_server_and_runner_and_describe_the_active_polling_interval(arch):
    rows = []
    for edition in ("standard", "google"):
        for workers in (4, 8):
            row = fresh(arch, edition, workers)
            row.update(kit_sha256=lab_release.ARCHIVES[edition], runner_sha256=publication_field_runner.LAB_RUNNER)
            assert viewer.identity(row, target=49) == (edition, row["arch"], workers)
            with pytest.raises(ValueError):
                viewer.identity(dict(row, kit_sha256=next_release.ARCHIVES[edition]), target=49)
            with pytest.raises(ValueError):
                viewer.identity(dict(row, runner_sha256=publication_field_runner.RUNNER), target=49)
            rows.append(row)

    packages = ubuntu_arm_field.BUNDLES if arch == "arm64" else None
    for records in ([], rows[:1], rows):
        current = viewer.render(records, target=49, ubuntu_arm_bundles=packages)
        assert b"R10.49.49" in current and b"R10.49.48" not in current
        assert "채점 중이면 1초마다, 그 외에는 3초마다".encode() in current
        assert "1분이 지나면 15초마다".encode() in current and "첫 1분간 3초".encode() not in current
        script, = re.findall(rb"<script>(.*?)</script>", current, re.S)
        assert b"script-src 'sha256-" + b64encode(sha256(script).digest()) + b"'" in current
    for target in (46, 48):
        old = viewer.render(target=target, ubuntu_arm_bundles=packages)
        assert "첫 1분간 3초".encode() in old and "채점 중이면 1초마다".encode() not in old
