"""Check read-only installation evidence, including both real institution archives."""
from contextlib import contextmanager
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

import pytest

if os.name != "posix":
    pytest.skip("Institution check uses POSIX descriptors.", allow_module_level=True)

from scripts import check_gradebook_site as site
from scripts.portal_installer.prepare import verified_server
from scripts.portal_update import gradebook_release as release

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts/check_gradebook_site.py"
PRIVATE = "unexpected details must not appear"
APP = ".venv/lib/python3.12/site-packages/autograde"

# Use the repository's installer as an independent reference. No code from
# the temporary installation runs, and the Next assets below are fixtures.
REFERENCE = """
from pathlib import Path
import json, sys
sys.path.insert(0, str(Path.cwd() / "scripts/deploy"))
import deploy
source, root = map(Path, sys.argv[1:])
profile = json.loads((source / "config/deployment/institution-ubuntu.example.json").read_bytes())
profile["install_dir"] = str(root)
deploy.write_json(root / "deployment.json", profile)
manifest = deploy.copy_source(source, root / "source")
web = root / "source/web"
for item in ("node_modules/next/dist/bin/next", ".next/BUILD_ID", ".next/server/app/page.js",
             ".next/server/app/student/page.js", ".next/server/app/healthz/route.js"):
    path = web / item
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("fixture")
chunks = web / ".next/static/chunks"
chunks.mkdir(parents=True)
(chunks / "test.css").write_text("style")
(chunks / "test.js").write_bytes(b" ".join([
    deploy._BATCH_CAPABILITY, deploy._BATCH_ROUTE, *deploy._FOLLOWUP_CLIENT, *deploy._PRACTICE_DRAFT_CLIENT]))
(web / "node_modules/next/package.json").write_bytes(Path("web/node_modules/next/package.json").read_bytes())
semver = web / "node_modules/next/dist/compiled/semver"
semver.mkdir(parents=True)
for item in (root / "source/scripts/deploy/web_vendor/semver").iterdir():
    (semver / item.name).write_bytes(item.read_bytes())
state = dict(status="installed", release_id=deploy.release_id(profile, manifest), source_manifest=manifest,
             web_runtime_sha256=deploy.web_runtime_digest(root))
deploy.write_json(root / "installation.json", state)
"""


@pytest.fixture(scope="module")
def rooms():
    media = os.environ.get("AUTOGRADE_SOURCE_TEST_KITS")
    kits = Path(media or ROOT.parent / "output") / ("Autograde-Portal-Review-" + site.RELEASE) / "candidate/portal"
    if not media and not kits.is_dir():
        pytest.skip("Supply the reviewed gradebook server ZIPs")
    if not (ROOT / "web/node_modules/next/package.json").is_file():
        pytest.skip("Requires the reviewed web dependencies")
    assert sha256((ROOT / "web/node_modules/next/package.json").read_bytes()).hexdigest() == site.NEXT_MANIFEST
    with TemporaryDirectory(prefix="gradebook-site-") as temp:
        home = Path(temp).resolve()
        result = {}
        for edition in site.MANIFESTS:
            raw = (kits / ("Autograde-Portal-" + edition + ".zip")).read_bytes()
            assert sha256(raw).hexdigest() == release.INSTALLERS[edition, 2]
            package = verified_server(BytesIO(raw), edition, release.ARCHIVES[edition])
            incoming = home / ("incoming " + edition)
            for name, data in package.items():
                if name.startswith("source/"):
                    path = incoming / name
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_bytes(data)
            room = home / ("합성 분반 " + edition)
            room.mkdir(mode=0o700)
            (room / "run").mkdir()
            (room / "data").mkdir(mode=0o700)
            (room / "data/state.sqlite3").write_text(PRIVATE)
            subprocess.run([sys.executable, "-ISB", "-c", REFERENCE, incoming / "source", room],
                           cwd=ROOT, check=True, timeout=45)
            with ZipFile(room / "source" / site.WHEEL) as wheel:
                for name in wheel.namelist():
                    if name.startswith("autograde/"):
                        dest = room / APP / name.removeprefix("autograde/")
                        dest.parent.mkdir(parents=True, exist_ok=True)
                        dest.write_bytes(wheel.read(name))
            result[edition] = room
        yield result
    assert not os.path.lexists(temp)


def _response():
    return {"ok": True, "result": dict(internal=dict.fromkeys(site.ROUTES, True),
                                        https=dict.fromkeys(site.ROUTES, True), production_ready=False)}


def _cli(args, body=None):
    return subprocess.run([sys.executable, "-ISB", SCRIPT, *args], input=body, timeout=15, capture_output=True)


def _snapshot(room):
    return {p: (info.st_ino, info.st_size, info.st_mode, info.st_mtime_ns)
            for p in room.rglob("*") if (info := p.lstat())}


@pytest.mark.parametrize("edition,other", [("standard", "google"), ("google", "standard")])
def test_exact_installer_accepts_matching_edition_without_modification(rooms, edition, other):
    root = rooms[edition]
    previous = _snapshot(root)
    args = ["--root", root, "--expect", edition]
    report = site.check(root, edition)
    assert report == dict(ok=True, edition=edition, release="abc69d6ee0b9", production_approved=False,
                          installation="verified", routes="not_checked", internal=None, https=None)
    cli = _cli(args)
    assert cli.returncode == 0 and not cli.stderr
    assert cli.stdout == (json.dumps(report, sort_keys=True, separators=(",", ":")) + "\n").encode()
    raw = json.dumps(_response()).encode()
    cli = _cli([*args, "--routes-stdin"], raw)
    assert cli.returncode == 0 and not cli.stderr
    assert json.loads(cli.stdout) == dict(report, routes="passed", internal=[], https=[])
    rejected = site.check(root, other, raw)
    assert rejected == dict(report, edition=other, ok=False, installation="edition")
    assert previous == _snapshot(root)


def test_mixed_route_failures_preserve_only_known_names(rooms):
    root = rooms["standard"]
    data = _response()
    data["ok"] = False
    row = data["result"]
    row["https"]["student_portal"] = row["internal"]["next"] = row["https"]["api_route"] = False
    row["portal_asset_errors"] = {"https": {"student_portal": PRIVATE}}
    row["api_route_guidance"] = PRIVATE
    cli = _cli(["--root", root, "--expect", "standard", "--routes-stdin"], json.dumps(data).encode())
    assert cli.returncode == 1 and not cli.stderr and PRIVATE.encode() not in cli.stdout
    assert json.loads(cli.stdout) == dict(ok=False, edition="standard", release=site.RELEASE,
                                        production_approved=False, installation="verified",
                                        routes="failed", internal=["next"], https=["api_route", "student_portal"])


@pytest.mark.parametrize("invalid", [b"", b"{}", b"{", b"null", b"\xff", b"1" * 65537,
                                     b'{"ok":true,"ok":false}', b'{"result":{"a":NaN}}'])
def test_unknown_input_never_counts_as_a_pass(invalid):
    with pytest.raises((ValueError, KeyError)):
        site._routes(invalid)


@pytest.mark.parametrize("bad", ["wrong-type", "mismatch", "approval", "missing", "extra", "scopes", "duplicate"])
def test_inconsistent_receipts_fail(bad, rooms):
    payload = _response()
    result = payload["result"]
    if bad == "wrong-type":
        result["internal"]["web"] = 1
    elif bad == "mismatch":
        payload["ok"] = False
    elif bad == "approval":
        result["production_ready"] = True
    elif bad == "missing":
        del result["https"]["api_route"]
    elif bad == "extra":
        result["https"][PRIVATE] = False
    elif bad == "scopes":
        result["portal_asset_errors"] = {"unexpected": {PRIVATE: PRIVATE}}
    raw = json.dumps(payload).encode()
    if bad == "duplicate":
        raw = raw.replace(b'"web": true', b'"web": true,"web": true')
    assert site.check(rooms["google"], "google", raw) == dict(
        ok=False, installation="verified", routes="invalid", internal=None, https=None,
        release=site.RELEASE, edition="google", production_approved=False)


@contextmanager
def _replace(path, data):
    original = path.read_bytes()
    try:
        path.write_bytes(data)
        yield
    finally:
        path.write_bytes(original)


@pytest.mark.parametrize("name,expected", [
    ("installation.json", "state"), ("deployment.json", "state"), (site.MANIFEST, "release"),
    ("source/scripts/deploy/deploy.py", "source"), ("source/src/autograde/course_gradebook.py", "source"),
    ("source/" + site.WHEEL, "source"), (APP + "/course_gradebook.py", "python"),
    ("source/web/node_modules/next/package.json", "web"),
    ("source/web/node_modules/next/dist/compiled/semver/index.js", "web"),
    ("source/web/.next/static/chunks/test.css", "web"), ("source/web/.next/BUILD_ID", "web"),
])
def test_missing_or_mismatched_installation_never_reports_routes(rooms, name, expected):
    root = rooms["standard"]
    with _replace(root / name, PRIVATE.encode()):
        row = site.check(root, "standard", json.dumps(_response()).encode())
        assert row["installation"] == expected and not row["ok"] and row["routes"] == "not_checked"
        assert PRIVATE not in json.dumps(row)


@pytest.mark.parametrize("problem,expected", [
    ("restore-pending", "state"), ("failed", "state"), ("switching", "state"),
    ("release_id", "release"), ("source_manifest", "release"), ("web_runtime_sha256", "web")])
def test_metadata_must_match_current_installation(rooms, problem, expected):
    root = rooms["google"]
    metadata = root / "installation.json"
    data = json.loads(metadata.read_bytes())
    data[problem if problem in data else "status"] = problem
    with _replace(metadata, json.dumps(data).encode()):
        assert site.check(root, "google")["installation"] == expected


def test_journal_and_unexpected_installation_items_block_verification(rooms):
    root = rooms["standard"]
    for filename, stage in (("run/upgrade.json", "state"), (APP + "/unexpected.py", "python")):
        path = root / filename
        path.write_text(PRIVATE)
        try:
            assert site.check(root, "standard")["installation"] == stage
        finally:
            path.unlink()


def test_symlinks_and_installation_replacement_are_refused(rooms, tmp_path, monkeypatch):
    root = rooms["standard"]
    link = tmp_path / "alias"
    link.symlink_to(root, target_is_directory=True)
    assert site.check(link, "standard")["installation"] == "path"
    original = site._metadata
    count = 0

    def replaced(fd):
        nonlocal count
        count += 1
        return original(fd) if count == 1 else (b"{}", b"{}")

    monkeypatch.setattr(site, "_metadata", replaced)
    assert site.check(root, "standard")["installation"] == "changed"


@pytest.mark.parametrize("extra", [["--expect", PRIVATE], ["--unknown", PRIVATE], ["--root", PRIVATE],
                                   ["--routes-stdin", "--routes-stdin"]])
def test_cli_misuse_does_not_echo_user_values(extra):
    cli = _cli(["--expect", "standard", "--root", PRIVATE, *extra])
    assert cli.returncode == 2 and not cli.stdout and PRIVATE.encode() not in cli.stderr
