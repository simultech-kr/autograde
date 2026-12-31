"""Use the reviewed Python wheels, disposable source copies and synthetic Next.js assets."""
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import runpy
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

import pytest

if os.name != "posix":
    pytest.skip("The on-site verification tool requires POSIX.", allow_module_level=True)

import test_gradebook_site as fixture
from scripts import build_gradebook_site as previous, build_readiness_site as site
from scripts.portal_installer.prepare import verified_server
from scripts.portal_update import readiness_release as release


@pytest.fixture(scope="module")
def tool():
    with TemporaryDirectory(prefix="ag-field-tool-") as scratch:
        folder = Path(scratch).resolve() / site.FOLDER
        packed = site.build(folder)
        assert packed == site.build(folder, check=True)
        yield folder / site.COMMAND
    assert not os.path.lexists(scratch)


def test_old_kit_unchanged_and_new_site_has_exactly_three_files(tool):
    active = runpy.run_path(str(tool))
    assert active["MANIFESTS"] == site.MANIFESTS
    assert active["RELEASE"] == release.COMMITS[2][:12]
    assert sha256(tool.read_bytes()).hexdigest() == site.PIN
    assert previous.VERSION == release.COMMITS[1][:12] and previous.PIN != site.PIN
    assert sha256(previous.files()[previous.COMMAND]).hexdigest() == previous.PIN
    content = site.files()
    assert set(content) == {site.COMMAND, "SHA256SUMS", "START.html"}
    assert all(previous.VERSION.encode() not in blob and previous.COMMAND.encode() not in blob
               for blob in content.values())
    with ZipFile(tool.parent.with_suffix(".zip")) as archive:
        assert archive.namelist() == sorted(site.FOLDER + "/" + item for item in content)
        for item in content:
            assert archive.read(site.FOLDER + "/" + item) == content[item]


def test_later_copy_does_not_overwrite_or_validate_a_different_kit(tmp_path):
    folder = tmp_path.resolve() / site.FOLDER
    site.build(folder)
    archive = folder.with_suffix(".zip")
    digested = archive.read_bytes()
    with pytest.raises((OSError, ValueError)):
        site.build(folder)
    assert archive.read_bytes() == digested
    with fixture._replace(archive, digested[:-1]), pytest.raises(ValueError):
        site.build(folder, check=True)
    with fixture._replace(folder / site.COMMAND, previous.files()[previous.COMMAND]), pytest.raises(ValueError):
        site.build(folder, check=True)
    assert site.build(folder, check=True)["verified"]


@pytest.fixture(scope="module", params=("google", "standard"))
def room(request):
    edition = request.param
    media = os.environ.get("AUTOGRADE_SOURCE_TEST_KITS")
    base = Path(media or site.ROOT.parent / "output") / ("Autograde-Portal-Review-" + site.VERSION)
    if not media and not base.is_dir():
        pytest.skip("Supply both reviewed readiness archives for the on-site verification test.")
    if not (site.ROOT / "web/node_modules/next/package.json").is_file():
        pytest.skip("The post-installation fixture requires the reviewed Next.js dependency.")
    raw = (base / "candidate/portal" / f"Autograde-Portal-{edition}.zip").read_bytes()
    assert sha256(raw).hexdigest() == release.INSTALLERS[edition, 2]
    files = verified_server(BytesIO(raw), edition, release.ARCHIVES[edition])
    with TemporaryDirectory(prefix="ag-field-") as scratch:
        parent = Path(scratch).resolve()
        incoming, root = parent / "input", parent / "합성 분반"
        for key, data in files.items():
            if key.startswith("source/"):
                path = incoming / key
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(data)
        root.mkdir(mode=0o700)
        (root / "run").mkdir()
        subprocess.run([sys.executable, "-ISB", "-c", fixture.REFERENCE, incoming / "source", root],
                       cwd=site.ROOT, check=True, timeout=45)
        with ZipFile(root / "source" / fixture.site.WHEEL) as wheel:
            for key in wheel.namelist():
                if key.startswith("autograde/"):
                    path = root / fixture.APP / key.removeprefix("autograde/")
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_bytes(wheel.read(key))
        yield root, edition
    assert not os.path.lexists(scratch)


def _cli(tool, root, edition, receipt=None):
    cmd = [sys.executable, "-ISB", tool, "--root", root, "--expect", edition]
    if receipt is not None:
        cmd.append("--routes-stdin")
    proc = subprocess.run(cmd, input=receipt, capture_output=True, timeout=30)
    row = json.loads(proc.stdout)
    assert not proc.stderr and fixture.PRIVATE.encode() not in proc.stdout
    assert proc.returncode == (0 if row["ok"] else 1)
    assert row["release"] == site.VERSION and row["production_approved"] is False
    return row


def test_verifies_current_edition_and_route_summary_without_installing(tool, room):
    root, edition = room
    before = fixture._snapshot(root)
    local = _cli(tool, root, edition)
    assert local["installation"] == "verified" and local["routes"] == "not_checked" and local["ok"]
    assert fixture.site.check(root, edition)["installation"] == "release"
    assert _cli(tool, root, "standard" if edition == "google" else "google")["installation"] == "edition"
    report = fixture._response()
    assert _cli(tool, root, edition, json.dumps(report).encode()) == dict(
        local, routes="passed", internal=[], https=[])
    report["ok"] = False
    report["result"]["https"]["api_route"] = False
    report["result"]["api_route_guidance"] = fixture.PRIVATE
    assert _cli(tool, root, edition, json.dumps(report).encode()) == dict(
        local, ok=False, routes="failed", internal=[], https=["api_route"])
    assert _cli(tool, root, edition, b"{}")["routes"] == "invalid"
    assert fixture._snapshot(root) == before


@pytest.mark.parametrize("path, failure", [
    ("source/src/autograde/operations_readiness.py", "source"),
    (fixture.APP + "/operations_readiness.py", "python"),
    ("source/web/.next/BUILD_ID", "web"),
])
def test_stale_readiness_runtime_rejected_even_with_good_route_report(tool, room, path, failure):
    root, edition = room
    with fixture._replace(root / path, fixture.PRIVATE.encode()):
        row = _cli(tool, root, edition, json.dumps(fixture._response()).encode())
        assert row["installation"] == failure and not row["ok"] and row["routes"] == "not_checked"
