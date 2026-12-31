"""Read-only triage of interrupted .62 ⇄ .63 switches, using only synthetic files."""
from hashlib import sha256
import json
import os
import re

import pytest

if os.name != "posix":
    pytest.skip("The institutional switcher requires POSIX locks.", allow_module_level=True)

import fcntl

from scripts import check_portal_switch as app
from scripts.portal_update import lookup_release, receipt_release


IDENTITY = "private-institution"
OUT, IN = "a" * 32, "b" * 32
RECORD = "installation.json"
JOURNAL = "run/upgrade.json"
INDEX = ".autograde-source-manifest.json"
EDITION = ("standard", "google")
OTHER = {62: 63, 63: 62}
VERSIONS = {62: receipt_release.VERSION, 63: lookup_release.VERSION}


def test_pins_are_the_installed_manifests_of_both_issued_editions():
    expected = {(ed, version): spec.MANIFESTS[ed] for ed in EDITION
                for version, spec in ((62, receipt_release), (63, lookup_release))}
    assert app.MANIFESTS == expected


def _mkdir(path):
    path.mkdir(mode=0o700)
    return path


def _write(path, value):
    if not isinstance(value, bytes):
        value = (json.dumps(value, indent=2) + "\n").encode()
    with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "wb") as f:
        f.write(value)


def _edit(path, **fields):
    _write(path, {**json.loads(path.read_bytes()), **fields})


def _files(ed, version):
    # The diagnosis must hash installed code, never import or execute it.
    return {"scripts/deploy/deploy.py": b"raise RuntimeError('private-command')\n",
            "src/autograde/platform_http.py": f"# {ed} / {version}\n".encode(),
            "README.md": b"private-source"}


def _manifest(ed, version):
    return {name: sha256(data).hexdigest() for name, data in _files(ed, version).items()}


def _digest(ed, version):
    # deploy.release_id uses default JSON separators, unlike the switch allowlist.
    return sha256(json.dumps(_manifest(ed, version), sort_keys=True).encode()).hexdigest()


def _slot_hash(slot):
    # Mirror upgrade_release._fingerprint on these small, link-free fixtures.
    digest = sha256()

    def add(p):
        value = sha256(p.read_bytes()).hexdigest() if p.is_file() else ""
        digest.update(json.dumps([str(p.relative_to(slot)), p.stat().st_mode, value]).encode() + b"\n")
        if p.is_dir():
            for child in sorted(p.iterdir()):
                add(child)
    for name in ("source", ".venv", RECORD):
        add(slot / name)
    return digest.hexdigest()


def _source(base, ed, version):
    source = _mkdir(base / "source")
    for name, content in _files(ed, version).items():
        dest = source / name
        for folder in reversed(dest.parents):
            if not folder.exists():
                _mkdir(folder)
        _write(dest, content)
    manifest = _manifest(ed, version)
    _write(source / INDEX, manifest)
    return dict(status="installed", release_id=IDENTITY + "-" + _digest(ed, version)[:16],
                source_manifest=manifest, web_runtime_sha256="0" * 64, binaries={})


def _committed(active, prior, slot, forward):
    active.update(last_switch=slot.name, rollback_supported=forward, migration_required=False,
                  reviewed_transition=lookup_release.TRANSITION if forward else lookup_release.REVERSE,
                  schema_verification=dict(verified=True, from_schema=28, to_schema=28, data_changed=False),
                  previous=dict(slot=slot.name, release=prior["release_id"], sha256=_slot_hash(slot)))


@pytest.fixture
def root(tmp_path, monkeypatch):
    monkeypatch.setattr(app, "MANIFESTS", {(ed, v): _digest(ed, v) for ed in EDITION for v in VERSIONS})
    folder = _mkdir(tmp_path.resolve() / "private-root")
    for name in ("run", "data", ".venv"):
        _mkdir(folder / name)
    _write(folder / "run/supervisor.lock", b"")
    _write(folder / "data/synthetic.txt", b"private-student")
    return folder


def _install(root, ed, version, platform="ubuntu"):
    _write(root / "deployment.json", dict(schema="autograde.deployment.v1", deployment="institution",
           http_server="uvicorn-asgi", instructor_assignment_languages="python",
           platform=platform, installation_id=IDENTITY, install_dir=str(root), google_client_enabled=ed == "google"))
    active = _source(root, ed, version)
    _write(root / RECORD, active)
    return active


def _interrupt(root, before, phase, ed="standard"):
    """Stop immediately after each durable step of upgrade_release._apply."""
    active = _install(root, ed, before)
    store = _mkdir(root / "releases")
    outgoing, incoming = _mkdir(store / OUT), _mkdir(store / IN)
    target = _source(incoming, ed, OTHER[before])
    if before == 63:
        # Rollback takes its program from the saved .62 slot, not from a new build.
        _mkdir(incoming / ".venv")
        _write(incoming / RECORD, target)
        _committed(active, target, incoming, True)
        _write(root / RECORD, active)
    _write(outgoing / RECORD, active)
    ids = {}
    for name in ("source", ".venv"):
        info = (root / name).stat()
        ids[name] = [info.st_dev, info.st_ino]
    _write(root / JOURNAL, dict(schema="autograde.release-switch.v1", root=str(root), original=ids,
           record_sha256=sha256((outgoing / RECORD).read_bytes()).hexdigest(),
           current_release=active["release_id"], target_release=target["release_id"], outgoing=OUT, incoming=IN))
    if phase == "journal":
        return
    _write(root / RECORD, dict(status="switching", transaction=OUT))
    if phase == "switching":
        return
    (root / "source").rename(outgoing / "source")
    if phase == "park-source":
        return
    (root / ".venv").rename(outgoing / ".venv")
    if phase == "park-both":
        return
    (incoming / "source").rename(root / "source")
    if phase == "target-source":
        return
    if before == 63:
        (incoming / ".venv").rename(root / ".venv")
    else:
        _mkdir(root / ".venv")
    if phase == "built":
        return
    assert phase == "committed"
    _committed(target, active, outgoing, before == 62)
    _write(root / RECORD, target)


def _snapshot(tree):
    return {p: (s.st_dev, s.st_ino, s.st_mode, s.st_nlink, s.st_size, s.st_mtime_ns, s.st_ctime_ns)
            for p in (tree, *tree.rglob("*")) for s in (p.lstat(),)}


def _inspect(root, status, *, ed=None, recorded=None, before=None):
    original = _snapshot(root.parent)
    report = app.inspect_installation(root)
    assert _snapshot(root.parent) == original
    assert report["status"] == status
    assert report["may_start"] is False and report["data_verified"] is False
    assert re.search("[가-힣]", report["message"])
    if ed is not None:
        assert report["edition"] == ed
        assert report["recorded_version"] == VERSIONS.get(recorded)
    assert report["source_version"] == VERSIONS.get(before)
    assert report["target_version"] == (VERSIONS[OTHER[before]] if before else None)
    text = json.dumps(report, ensure_ascii=False)
    for sensitive in (str(root), IDENTITY, OUT, IN, "private-student", "private-command", "private-source"):
        assert sensitive not in text


@pytest.mark.parametrize("version", VERSIONS)
@pytest.mark.parametrize("ed", EDITION)
@pytest.mark.parametrize("platform", ["ubuntu", "macos"])
def test_fresh_installation_is_not_a_start_or_data_clearance(root, version, ed, platform):
    _install(root, ed, version, platform)
    _inspect(root, "installed", ed=ed, recorded=version)


@pytest.mark.parametrize("before", VERSIONS)
@pytest.mark.parametrize("ed", EDITION)
@pytest.mark.parametrize("phase", ["journal", "switching", "park-source", "park-both",
                                   "target-source", "built", "committed"])
def test_a_new_source_tree_alone_does_not_commit_the_switch(root, before, ed, phase):
    _interrupt(root, before, phase, ed)
    if phase == "committed":
        _inspect(root, "committed", ed=ed, before=before, recorded=OTHER[before])
        (root / JOURNAL).unlink()  # simulate completion of the switcher's own last step
        _inspect(root, "installed", ed=ed, recorded=OTHER[before])
    else:
        _inspect(root, "pending", ed=ed, before=before)


@pytest.mark.parametrize("during", [False, True])
def test_locked_supervisor_is_busy_even_if_the_service_socket_is_missing(root, during):
    if during:
        _interrupt(root, 62, "park-both")
    else:
        _install(root, "standard", 62)
    with (root / "run/supervisor.lock").open("rb") as stream:
        fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        _inspect(root, "busy")


@pytest.mark.parametrize("fields", [{"http_server": "builtin-pilot"}, {"instructor_assignment_languages": "c+cpp"}])
def test_only_supported_installations_are_recoverable(root, fields):
    _interrupt(root, 62, "park-source")
    _edit(root / "deployment.json", **fields)
    _inspect(root, "review")


@pytest.mark.parametrize("symbolic", [True, False])
def test_leftover_control_file_is_not_proof_of_a_running_server(root, symbolic):
    _install(root, "standard", 62)
    path = root / "run/control.sock"
    if symbolic:
        path.symlink_to("absent")
    else:
        _write(path, b"unrelated")
    _inspect(root, "review")
    assert app.inspect_installation(root)["reason"] == "control"


@pytest.mark.parametrize("before", VERSIONS)
@pytest.mark.parametrize("fault", ["web_runtime_sha256", "migration_required", "schema_verification",
                                   "verified", "data_changed", "from_schema", "to_schema"])
def test_contradictory_switch_receipt_is_not_a_completed_transition(root, before, fault):
    _interrupt(root, before, "committed")
    record = json.loads((root / RECORD).read_bytes())
    if fault in record:
        del record[fault]
    else:
        record["schema_verification"][fault] = {
            "verified": False, "data_changed": True, "from_schema": 27, "to_schema": 28.0,
        }[fault]
    _write(root / RECORD, record)
    _inspect(root, "review")
    (root / JOURNAL).unlink()
    _inspect(root, "review")


@pytest.mark.parametrize("fault", ["deployment", "edition", "path", "id", "index", "duplicate",
                                    "manifest", "changed-source", "missing", "symlink", "hardlink",
                                    "private", "missing-record", "switching-without-journal"])
def test_inconsistent_or_linked_installations_never_look_installed(root, fault):
    state = _install(root, "standard", 62)
    deploy = root / "deployment.json"
    source = root / "source/src/autograde/platform_http.py"
    if fault == "deployment":
        _edit(deploy, deployment="cloud")
    elif fault == "edition":
        _edit(deploy, google_client_enabled=True)
    elif fault == "path":
        _edit(deploy, install_dir=str(root.parent))
    elif fault == "id":
        _edit(root / RECORD, release_id=IDENTITY + "-" + "f" * 16)
    elif fault == "index":
        _write(root / "source" / INDEX, _manifest("google", 62))
    elif fault == "duplicate":
        _write(root / RECORD, b'{"status":"switching",' + (root / RECORD).read_bytes()[1:])
    elif fault == "manifest":
        state["source_manifest"]["README.md"] = "a" * 64
        _write(root / "source" / INDEX, state["source_manifest"])
        _write(root / RECORD, state)
    elif fault == "changed-source":
        _write(source, b"# standard / 63\n")
    elif fault == "missing":
        source.unlink()
    elif fault in ("symlink", "hardlink"):
        original = source.rename(root.parent / "unchanged")
        if fault == "symlink":
            source.symlink_to(original)
        else:
            os.link(original, source)
    elif fault == "private":
        (root / "run").chmod(0o755)
    elif fault == "missing-record":
        (root / RECORD).unlink()
    else:
        _write(root / RECORD, dict(status="switching", transaction=OUT))
    _inspect(root, "review")


@pytest.mark.parametrize("before", VERSIONS)
@pytest.mark.parametrize("fault", ["schema", "root", "same-slot", "escape", "digest", "source-release",
                                   "target-release", "transaction", "inode", "parked-source", "broken-link"])
def test_partial_switch_requires_consistent_originals_and_slots(root, before, fault):
    _interrupt(root, before, "park-both")
    log = root / JOURNAL
    saved = json.loads(log.read_bytes())
    invalid = {
        "schema": {"schema": "other"}, "root": {"root": str(root.parent)},
        "same-slot": {"incoming": OUT}, "escape": {"outgoing": "../" + OUT},
        "digest": {"record_sha256": "0" * 64},
        "source-release": {"current_release": saved["target_release"]},
        "target-release": {"target_release": saved["current_release"]},
    }
    if fault in invalid:
        _edit(log, **invalid[fault])
    elif fault == "transaction":
        _edit(root / RECORD, transaction=IN)
    elif fault == "inode":
        saved["original"][".venv"][1] += 1
        _write(log, saved)
    elif fault == "parked-source":
        _write(root / "releases" / OUT / "source/README.md", b"invalid")
    else:
        log.unlink()
        log.symlink_to(root.parent / "missing")
    _inspect(root, "review")


@pytest.mark.parametrize("before", VERSIONS)
@pytest.mark.parametrize("fault", ["transition", "last-slot", "previous", "rollback", "target-source"])
def test_mismatched_commit_requires_manual_review(root, before, fault):
    _interrupt(root, before, "committed")
    if fault == "target-source":
        _write(root / "source/README.md", b"changed")
    else:
        invalid = {"transition": {"reviewed_transition": "other"}, "last-slot": {"last_switch": IN},
                   "previous": {"previous": {}}, "rollback": {"rollback_supported": before != 62}}
        _edit(root / RECORD, **invalid[fault])
    _inspect(root, "review")


def test_reverse_recovery_checks_the_bound_predecessor_even_after_its_source_moved(root):
    _interrupt(root, 63, "built")
    _edit(root / "releases" / IN / RECORD, source_manifest=_manifest("google", 62))
    _inspect(root, "review")
