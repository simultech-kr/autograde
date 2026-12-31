"""Run the actual v3 offline ZIP entry points with synthetic classes and all eight manifests."""
from hashlib import sha256
from io import BytesIO
import json
import os
import subprocess
import sys
from zipfile import ZipFile

import pytest

if os.name != "posix":
    pytest.skip("Institution deployments require a POSIX installation.", allow_module_level=True)

from scripts import build_attachment_check as kit
from scripts.operations_check import profile
from scripts.portal_installer.prepare import verified_server
from test_grading_check import COURSE, MEDIA, SECRET, _put, fail_sandbox, invoke, room
from test_operations_check import sources as earlier_sources


@pytest.fixture(scope="module")
def sources(earlier_sources):
    records = dict(earlier_sources)
    for edition in ("standard", "google"):
        version = kit.release.COMMITS[2][:12]
        installer = MEDIA / f"Autograde-Portal-Review-{version}/candidate/portal/Autograde-Portal-{edition}.zip"
        raw = installer.read_bytes()
        assert sha256(raw).hexdigest() == kit.release.INSTALLERS[edition, 2]
        files = verified_server(BytesIO(raw), edition, kit.release.ARCHIVES[edition])
        wanted = ["source/.autograde-source-manifest.json"]
        wanted.extend(f"source/src/autograde/{name}.py" for name in profile.MODULES)
        records[edition, 4] = {key: files[key] for key in wanted}
    return records


@pytest.fixture(scope="module")
def distribution():
    archive, info = kit.assemble()
    assert archive == (MEDIA / (kit.NAME + ".zip")).read_bytes()
    with ZipFile(BytesIO(archive)) as z:
        files = {name: z.read(kit.NAME + "/" + name)
                 for name in (kit.PROGRAM, "check_transfers.py", "START.txt", "SHA256SUMS")}
    assert info["production_approved"] is False and info["tool_sha256"] == sha256(files[kit.PROGRAM]).hexdigest()
    assert sha256(files["check_transfers.py"]).hexdigest() == info["transfers_sha256"]
    assert "점검 3판" in files["START.txt"].decode()
    assert files["SHA256SUMS"] == "".join(
        f"{sha256(files[k]).hexdigest()}  {k}\n" for k in sorted(files) if k != "SHA256SUMS").encode()
    return files


@pytest.fixture
def installed(room, distribution):
    root, harness, original = room
    program = original.parent / "v3" / kit.PROGRAM
    _put(program, distribution[kit.PROGRAM])
    return root, harness, program


@pytest.mark.parametrize("room", [(ed, i, platform) for ed in ("standard", "google") for i in range(1, 5)
                                  for platform in ("macos", "ubuntu")], indirect=True)
def test_versions_and_rollback_details(installed, capsys):
    root = installed[0]
    manifest = json.loads((root / "source/.autograde-source-manifest.json").read_bytes())
    digest = sha256(json.dumps(manifest, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    if digest in profile.RELEASES:
        edition, index = profile.RELEASES[digest]
        version = profile.COMMITS[index]
    else:
        edition, index = kit.release.RELEASES[digest]
        assert index == 2
        index, version = 4, kit.release.COMMITS[2]
    counts = invoke(installed, "--json")
    assert counts["release"] == version[:12] and counts["edition"] == edition
    assert counts["counts"]["waiting"] == 1 and counts["schema"] == "autograde.grading-check.v2"
    assert counts["platform"] == json.loads((root / "deployment.json").read_bytes())["platform"]
    fail_sandbox(installed, capsys, "runner_image_missing")
    response = invoke(installed, "--json", "--course", COURSE, code=1)
    assert response["counts"]["sandbox_execution_failed"] == 1
    phase = "runner_image_missing" if index >= 3 else "unknown"
    assert response["events"][phase] == sum(response["events"].values()) == 1
    html = invoke(installed, "--html", code=1)
    assert version[:12] in html and ("bundle_runner_image_missing" in html) == (index >= 3)


@pytest.mark.parametrize("room", [("standard", 4, "macos")], indirect=True)
def test_refuses_changed_server_and_pending_upgrade(installed):
    root = installed[0]
    journal = root / "run/upgrade.json"
    _put(journal, b"{}")
    assert invoke(installed, "--json", code=2)["error"] == "busy"
    journal.unlink()
    module = root / "source/src/autograde/platform_events.py"
    module.write_bytes(module.read_bytes() + b"\n")
    assert invoke(installed, "--json", code=2)["error"] == "release"


@pytest.mark.parametrize(("args", "code"), [([], 0), (["--request-id", "b" * 32], 0),
                                             (["--request-id", "c" * 32], 1), (["--request-id", "bad"], 2)])
def test_log_cli_outputs_only_selected_counts(tmp_path, distribution, args, code):
    path = tmp_path / "check_transfers.py"
    path.write_bytes(distribution[path.name])
    event = dict(component="http", event="http_attachment_interrupted", level="warning",
                 request_id="b" * 32, reason="disconnect", stage="body", written_bytes=131072, expected_bytes=500000)
    lines = [SECRET, json.dumps(event), json.dumps(dict(event, unexpected=SECRET))]
    result = subprocess.run([sys.executable, "-ISB", path, "--json", *args], capture_output=True, text=True,
                            timeout=12, cwd=tmp_path, input="\n".join(lines))
    assert result.returncode == code and all(s not in result.stdout + result.stderr for s in (SECRET, "b" * 32))
    if code != 2:
        row = json.loads(result.stdout)
        assert row["matches"] == (1 if code == 0 else 0)
        assert ("written_bytes" in row) == (code == 0 and bool(args))
