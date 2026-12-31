"""Compare both historical tools and exercise the new CLI with archived wheels and synthetic web files."""
from base64 import b64encode
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

import pytest

if os.name != "posix":
    pytest.skip("On-site verification requires POSIX files.", allow_module_level=True)

import test_gradebook_site as fixture
from scripts import build_history_site as site
from scripts.portal_installer.prepare import verified_server
from scripts.portal_update import operations_history_release as release


def test_independent_r2_command_and_pins(tmp_path):
    previous = tmp_path.resolve() / site.review.FOLDER
    old = site.review.build(previous)
    assert old["zip_sha256"] == "3b15f5399137f5f3a6bef73b2ddd9bcbfac17915d4c248b354a10fa6d24d3812"
    assert site.VERSION == release.COMMITS[2][:12] and site.review.VERSION == release.COMMITS[1][:12]
    folder = tmp_path.resolve() / site.FOLDER
    received = site.build(folder)
    assert received == site.build(folder, check=True)
    assert received["verified"] and not received["production_approved"]
    assert sha256((folder / site.COMMAND).read_bytes()).hexdigest() == site.PIN
    assert site.review.build(previous, check=True) == old
    with pytest.raises(ValueError):
        site.build(previous, check=True)
    with ZipFile(folder.with_suffix(".zip")) as archive:
        expected = site.files()
        assert set(expected) == {"START.html", "SHA256SUMS", site.COMMAND}
        assert archive.namelist() == sorted(site.FOLDER + "/" + name for name in expected)
        for name, body in expected.items():
            assert archive.read(site.FOLDER + "/" + name) == body
            assert site.review.VERSION.encode() not in body and site.review.COMMAND.encode() not in body
            if name != "SHA256SUMS":
                assert f"{sha256(body).hexdigest()}  {name}\n".encode() in expected["SHA256SUMS"]
    html = expected["START.html"]
    assert b"default-src 'none'" in html
    for tag in (b"script", b"style"):
        text, = re.findall(b"<" + tag + b">(.*?)</" + tag + b">", html, re.S)
        pin = b64encode(sha256(text).digest())
        assert html.count(tag + b"-src 'sha256-" + pin + b"'") == 1
    assert all((pin[:16].encode() in html and pin.encode() in expected[site.COMMAND])
               for pin in site.MANIFESTS.values())


@pytest.mark.parametrize("member", ["START.html", "SHA256SUMS", site.COMMAND, "extra", "archive"])
def test_never_overwrites_or_accepts_unreviewed_files(tmp_path, member):
    folder = tmp_path.resolve() / site.FOLDER
    with pytest.raises((ValueError, OSError)):
        site.build(folder, check=True)
    assert not list(tmp_path.iterdir())
    site.build(folder)
    item = folder.with_suffix(".zip") if member == "archive" else folder / member
    item.write_bytes(b"preserve")
    for check in (False, True):
        with pytest.raises((ValueError, OSError)):
            site.build(folder, check=check)
        assert item.read_bytes() == b"preserve"


def test_r2_template_changes_must_be_reviewed(monkeypatch):
    original = site.review._input
    monkeypatch.setattr(site.review, "_input", lambda name, size: original(name, size) + b" ")
    with pytest.raises(ValueError):
        site.files()


@pytest.fixture(scope="module", params=["standard", "google"])
def room(request):
    edition = request.param
    location = os.environ.get("AUTOGRADE_SOURCE_TEST_KITS")
    kits = Path(location or site.ROOT.parent / "output") / ("Autograde-Portal-Review-" + site.VERSION)
    if not location and not kits.is_dir():
        pytest.skip("Supply the operations review ZIPs for this fixture.")
    if not (site.ROOT / "web/node_modules/next/package.json").is_file():
        pytest.skip("This fixture requires the reviewed web dependencies.")
    raw = (kits / "candidate/portal" / f"Autograde-Portal-{edition}.zip").read_bytes()
    assert sha256(raw).hexdigest() == release.INSTALLERS[edition, 2]
    files = verified_server(BytesIO(raw), edition, release.ARCHIVES[edition])
    manifest = json.loads(files["source/.autograde-source-manifest.json"])
    assert sha256(json.dumps(manifest, sort_keys=True).encode()).hexdigest() == site.MANIFESTS[edition]
    with TemporaryDirectory(prefix="ag-field-history-") as scratch:
        temp = Path(scratch).resolve()
        old, folder = temp / site.review.FOLDER, temp / site.FOLDER
        site.review.build(old)
        site.build(folder)
        root = temp / "시험 수업"
        root.mkdir(mode=0o700)
        (root / "run").mkdir()
        for key, data in files.items():
            if key.startswith("source/"):
                path = temp / key
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(data)
        # Use the trusted repository's copy_source and synthetic Next outputs.
        # No dependencies are installed and no code from the fixture is imported.
        subprocess.run([sys.executable, "-ISB", "-c", fixture.REFERENCE, temp / "source", root],
                       cwd=site.ROOT, check=True, timeout=45)
        with ZipFile(root / "source" / fixture.site.WHEEL) as wheel:
            for key in wheel.namelist():
                if key.startswith("autograde/"):
                    path = root / fixture.APP / key.removeprefix("autograde/")
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_bytes(wheel.read(key))
        yield root, edition
    assert not os.path.lexists(scratch)


def _cli(root, edition, raw=None, kit=site):
    args = [sys.executable, "-ISB", root.parent / kit.FOLDER / kit.COMMAND, "--root", root, "--expect", edition]
    if raw is not None:
        args.append("--routes-stdin")
    proc = subprocess.run(args, input=raw, capture_output=True, timeout=30)
    result = json.loads(proc.stdout)
    assert not proc.stderr and fixture.PRIVATE.encode() not in proc.stdout and str(root).encode() not in proc.stdout
    assert proc.returncode == (0 if result["ok"] else 1)
    assert result["release"] == kit.VERSION and result["production_approved"] is False
    return result


def test_matching_edition_and_diagnostic_inputs_are_read_only(room):
    root, edition = room
    before = fixture._snapshot(root)
    local = _cli(root, edition)
    assert local["installation"] == "verified" and local["routes"] == "not_checked" and local["ok"]
    assert _cli(root, edition, kit=site.review)["installation"] == "release"
    assert _cli(root, "google" if edition == "standard" else "standard")["installation"] == "edition"
    saved = json.loads((site.ROOT / "docs/testing/assets/grade188" / (edition + ".json")).read_bytes())
    assert saved["passed"] and saved["support_fingerprint"] == site.MANIFESTS[edition][:16]
    response = dict(ok=True, result=dict(saved["routes"][0], production_ready=False))
    assert _cli(root, edition, json.dumps(response).encode()) == dict(local, routes="passed", internal=[], https=[])
    response["ok"] = False
    response["result"]["https"]["api_route"] = False
    response["result"]["api_route_guidance"] = fixture.PRIVATE
    assert _cli(root, edition, json.dumps(response).encode()) == dict(
        local, ok=False, routes="failed", internal=[], https=["api_route"])
    assert _cli(root, edition, b"{}")["routes"] == "invalid"
    assert fixture._snapshot(root) == before


@pytest.mark.parametrize("name, stage", [
    ("source/src/autograde/operations_history.py", "source"),
    ("source/src/autograde/instructor_reports.py", "source"),
    (fixture.APP + "/operations_reasons.py", "python"),
    (fixture.APP + "/lab_reports.py", "python"),
    ("source/web/.next/BUILD_ID", "web"),
])
def test_rejects_changed_files_even_with_successful_routes(room, name, stage):
    root, edition = room
    with fixture._replace(root / name, fixture.PRIVATE.encode()):
        row = _cli(root, edition, json.dumps(fixture._response()).encode())
        assert row["installation"] == stage and not row["ok"] and row["routes"] == "not_checked"
