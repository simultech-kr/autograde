"""Exercise the offline inspector against both releases and both real installer editions."""
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

import pytest

if os.name != "posix":
    pytest.skip("The installation check requires POSIX descriptors.", allow_module_level=True)

from test_gradebook_site import _replace, _snapshot
from scripts import build_portal_inspect as kit
from scripts.deploy.installation_profile import render_installation, validate_profile
from scripts.portal_installer.prepare import prepare, verified_server
from scripts.portal_update import gradebook_release, readiness_release

ROOT = Path(__file__).resolve().parents[2]
PRIVATE = b"private-fixture.invalid"


@pytest.fixture(scope="module")
def tool():
    with TemporaryDirectory(prefix="ag-tool-") as temp:
        folder = Path(temp).resolve() / kit.FOLDER
        assert kit.build(folder) == kit.build(folder, check=True)
        yield folder / kit.COMMAND
    assert not os.path.lexists(temp)


def _snapshot_install(home, release, edition):
    media = os.environ.get("AUTOGRADE_SOURCE_TEST_KITS")
    base = Path(media or ROOT.parent / "output") / ("Autograde-Portal-Review-" + release.COMMITS[2][:12])
    if not media and not base.is_dir():
        pytest.skip("Supply the reviewed portal ZIPs for both releases.")
    raw = (base / "candidate/portal" / f"Autograde-Portal-{edition}.zip").read_bytes()
    assert sha256(raw).hexdigest() == release.INSTALLERS[edition, 2]
    payload = verified_server(BytesIO(raw), edition, release.ARCHIVES[edition])
    source = prepare(payload, home / "original").parent / "source"
    root = home / "수업"
    root.mkdir(mode=0o700)
    (root / "data").mkdir(mode=0o700)
    (root / "run").mkdir(mode=0o700)
    shutil.copytree(source, root / "source")

    raw_profile = json.loads((source / "config/deployment/institution-ubuntu.example.json").read_bytes())
    raw_profile.update(install_dir=str(root), platform="macos" if sys.platform == "darwin" else "ubuntu",
                       runner_image="registry.example.edu/grader/python@sha256:" + "a" * 64,
                       web_url="https://" + PRIVATE.decode(),
                       # The Google edition remains that edition when its plugin is disabled.
                       google_client_enabled=edition == "google" and release is readiness_release)
    profile = home / "original profile.json"
    profile.write_text(json.dumps(raw_profile))
    normalized = validate_profile(raw_profile)
    (root / "deployment.json").write_text(json.dumps(normalized))
    for name, body in render_installation(normalized, root / "source", root).items():
        path = root / name
        path.parent.mkdir(mode=0o700, exist_ok=True)
        path.write_text(body)

    # The installer writes a new, sorted snapshot rather than copying the manifest bytes.
    marker = ".autograde-source-manifest.json"
    manifest = json.loads((source / marker).read_bytes())
    (root / "source" / marker).write_text(json.dumps(manifest, sort_keys=True, indent=2) + "\n")
    digest = sha256(json.dumps(manifest, sort_keys=True).encode()).hexdigest()
    record = dict(status="failed", binaries={}, source_manifest=manifest,
                  release_id=normalized["installation_id"] + "-" + digest[:16])
    (root / "installation.json").write_text(json.dumps(record))
    return source, root, profile, record


@pytest.mark.parametrize("release", [gradebook_release, readiness_release], ids=["gradebook", "readiness"])
@pytest.mark.parametrize("edition", ["standard", "google"])
def test_interrupted_installation_is_bound_to_media_profile_and_snapshot(tool, release, edition):
    # The installer caps the path to run/control.sock at 100 bytes.
    with TemporaryDirectory(prefix="ag-", dir=Path("/tmp").resolve()) as temp:
        home = Path(temp).resolve()
        source, root, profile, record = _snapshot_install(home, release, edition)
        state = root / "installation.json"

        def inspect(expected, version=release.COMMITS[2][:12], variant=edition):
            before = _snapshot(home)
            cmd = [sys.executable, "-ISB", tool, "inspect", "--source", source, "--profile", profile,
                   "--release", version, "--expect", variant, "--json"]
            run = subprocess.run(cmd, cwd=source, capture_output=True, timeout=30)
            assert _snapshot(home) == before
            assert not run.stderr and PRIVATE not in run.stdout and os.fsencode(home) not in run.stdout
            row = json.loads(run.stdout)
            assert all(row[key] is False for key in ("modified", "started", "production_approved"))
            assert row["ok"] is (expected == "check_prerequisites")
            assert run.returncode == (0 if row["ok"] else 1)
            assert row["code"] == expected
            assert (row["release"], row["edition"]) == (version, variant)

        # Python and npm can leave these in place after an interrupted build.
        for folder in (source / "scripts/deploy", root / "source/scripts/deploy"):
            (folder / "__pycache__").mkdir()
            (folder / "__pycache__/deployment_config.cpython-312.pyc").write_bytes(b"unused")
        for name in (".next", "node_modules"):
            target = root / "source/web" / name
            target.mkdir()
            (target / "partial").write_bytes(PRIVATE)
        (root / ".venv/bin").mkdir(parents=True)
        (root / ".venv/bin/python").symlink_to(sys.executable)
        (root / ".venv/lib").mkdir()
        (root / ".venv/lib64").symlink_to("lib")
        inspect("check_prerequisites")
        for path, reason in ((source / "scripts/deploy/stale.py", "source"),
                             (root / "source/web/src/app/old-page.tsx", "snapshot")):
            path.write_bytes(PRIVATE)
            inspect(reason)
            path.unlink()
        with _replace(state, json.dumps(dict(record, status="preparing")).encode()):
            inspect("check_prerequisites")
        with _replace(state, json.dumps(dict(record, status="installed")).encode()):
            inspect("installed")
        inspect("record_mismatch", version=readiness_release.COMMITS[1 if release is readiness_release else 2][:12])
        original = json.loads(profile.read_bytes())
        inspect("profile" if original["google_client_enabled"] else "record_mismatch",
                variant="standard" if edition == "google" else "google")
        with _replace(profile, json.dumps(dict(original, worker_count=2)).encode()):
            inspect("profile_changed")
        with _replace(state, json.dumps(dict(record, release_id="classroom-" + "0" * 16)).encode()):
            inspect("record_mismatch")
        for changed, code in ((root / "pilot.csv", "settings"), (source / "scripts/deploy/deploy.py", "source"),
                              (root / "source/web/package.json", "snapshot")):
            with _replace(changed, PRIVATE):
                inspect(code)
    assert not os.path.lexists(temp)
