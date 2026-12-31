"""Replay Ubuntu package evidence without a guest machine, installer or dependency media."""
from hashlib import sha256
import json
import os
from pathlib import Path
import sys

import pytest

if os.name != "posix":
    pytest.skip("POSIX packaging tests", allow_module_level=True)

ROOT = Path(__file__).resolve().parents[2]
ASSETS = ROOT / "docs/testing/assets"
PROOF = ASSETS / "grade200/pair"
before = sys.path[:]
try:
    sys.path[:0] = [str(ROOT / "tests/isolated/classroom_vm"), str(ROOT / "tests/isolated")]
    import check_package_lesson as lesson
    import check_portal_kit_ubuntu as previous
    import ubuntu_inventory_replay as replay
    import check_ubuntu_package_tree as trees
    import check_ubuntu_inventory as inventory
finally:
    sys.path[:] = before


def report(edition):
    raw = (PROOF / edition / "summary.json").read_bytes()
    return json.loads(raw)["receipt"]["guest_result"]


@pytest.fixture(scope="module")
def runner():
    return lesson.arm64()


def test_both_pairs_verify_without_media_or_boot(monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("Saved records must not build, allocate a disk or boot a guest")

    old = previous.arm64(saved=True)
    original = old.vm.manifest
    current = lesson.arm64()
    assert old.vm is not current.vm and old.vm.manifest is original
    monkeypatch.setattr(previous.build_portal_offline, "build", forbidden)
    for host in (old, current):
        monkeypatch.setattr(host.vm, "boot", forbidden)
        monkeypatch.setattr(host, "prepare", forbidden)
    result = current.verify(None, PROOF)
    assert result["method"] == "offline-installed-packages" and result["architecture"] == "aarch64"
    assert result["passed"] and result["disks_removed"]
    assert result["production_approved"] is result["real_google_checked"] is False
    assert result["receipts"] == {e: sha256((PROOF / e / "summary.json").read_bytes()).hexdigest()
                                  for e in ("standard", "google")}
    assert old.verify(None, ASSETS / "grade197/pair")["method"] == "offline-clean-install"
    with pytest.raises(ValueError):
        current.verify(None, ASSETS / "grade197/pair")


@pytest.mark.parametrize("edition", ["standard", "google"])
def test_both_observations_bound_to_guest_and_lesson(runner, edition):
    pins = runner.manifest(None, edition)
    guest = previous.payload(edition)["portal_kit_guest.py"]
    assert pins[lesson.probe.TOOL] == lesson.probe.PIN == replay.CHECKER
    assert pins["portal_kit_guest.py"] == sha256(lesson.instrument(guest)).hexdigest()
    assert pins["observe_packages.py"] == sha256(Path(lesson.probe.__file__).read_bytes()).hexdigest()
    assert lesson.probe.TOOL not in previous.pins(edition)
    data = report(edition)
    runner.validate(data, edition)
    first, last = (data["package_checks"][key] for key in ("installed", "stopped"))
    assert first["checked_at"] <= last["checked_at"] and first["cdx_sha256"] == last["cdx_sha256"]
    assert first["installer_sha256"] == pins["new.zip"]
    for obs in (first, last):
        pip = obs["pip"]
        assert replay._pip(pip, int(pip["bom-ref"].removeprefix("component-")))["version"] == pip["version"]
    with pytest.raises(ValueError):
        runner.validate(data, "google" if edition == "standard" else "standard")
    with pytest.raises(ValueError):
        runner.validate(data, edition, retry=True)
    data.pop("package_checks")
    previous.validate(data, edition)
    with pytest.raises(ValueError):
        runner.validate(data, edition)


@pytest.mark.parametrize("checkpoint", ["installed", "stopped"])
@pytest.mark.parametrize("field,wrong", [
    ("edition", "standard"), ("target", "ubuntu-amd64"), ("release", "old"),
    ("checker_sha256", "0" * 64), ("summary_sha256", "partial"), ("cdx_sha256", "0" * 64),
    ("installer_sha256", "1" * 64), ("input_bom_sha256", "2" * 64),
    ("python_dependencies", 12), ("npm_present", 65), ("fallback_present", ["other"]),
    ("entries_unchanged", 1000), ("entries_unchanged", True), ("checked_at", "bad date"),
    ("missing_direct_notice", []), ("pip.purl", "pkg:pypi/pip@unknown"), ("pip.version", "unknown"),
    ("production_approved", True),
])
def test_invalid_checkpoint_rejected(runner, checkpoint, field, wrong):
    data = report("google")
    row = data["package_checks"][checkpoint]
    if field.startswith("pip."):
        row, field = row["pip"], field.split(".")[1]
    assert row[field] != wrong
    row[field] = wrong
    with pytest.raises(ValueError):
        runner.validate(data, "google")


@pytest.mark.parametrize("defect", ["missing", "extra", "reversed", "lesson", "cleanup"])
def test_checkpoint_sequence_and_original_lesson_required(runner, defect):
    data = report("standard")
    pair = data["package_checks"]
    if defect == "missing":
        del pair["stopped"]
    elif defect == "extra":
        pair["third"] = pair["installed"]
    elif defect == "reversed":
        pair["installed"]["checked_at"] = "2026-12-01T10:00:00Z"
        pair["stopped"]["checked_at"] = "2026-12-01T09:59:59Z"
    elif defect == "lesson":
        data["latest"] = 100
    else:
        data["guest"]["containers_remaining"] = 1
    with pytest.raises(ValueError):
        runner.validate(data, "standard")


@pytest.mark.parametrize("defect", ["version", "path", "manifest", "extra", "position"])
def test_replay_requires_original_installer_metadata(defect):
    item = report("standard")["package_checks"]["installed"]["pip"]
    number = int(item["bom-ref"].removeprefix("component-"))
    if defect == "version":
        item["version"] = "invalid"
    elif defect == "path":
        item["properties"][1]["value"] = "elsewhere"
    elif defect == "manifest":
        item["properties"][0]["value"] = "invalid"
    elif defect == "extra":
        item["other"] = True
    else:
        number += 1
    with pytest.raises(ValueError):
        replay._pip(item, number)


def test_replay_excludes_uninstalled_fallbacks_and_rejects_reused_ids():
    ref = {"components": [{"name": "runtime", "group": "@emnapi", "bom-ref": "component-3"},
                          {"name": "next", "bom-ref": "component-2"}]}
    obs = {"python_dependencies": 0, "npm_present": 1, "fallback_present": [],
           "pip": {"name": "pip", "bom-ref": "component-1"}}
    result = json.loads(replay._installed(ref, obs))
    assert [row["name"] for row in result["components"]] == ["pip", "next"]
    obs["pip"]["bom-ref"] = "component-2"
    with pytest.raises(ValueError):
        replay._installed(ref, obs)


@pytest.mark.parametrize("fixture,allowed", [
    ("empty", True), ("translated", True), ("only_actual", False), ("only_control", False),
    ("extra", False), ("same_extra", False), ("file", False), ("link", False),
])
def test_amd64_translation_cache_must_match_empty_python(monkeypatch, fixture, allowed):
    from types import SimpleNamespace
    namespace = {}
    exec(trees.amd64_observer(), namespace)
    paths = []

    def fake(cmd, *, cwd, **options):
        root = Path(cwd)
        paths.append(root)
        baseline = cmd[-1] == "pass"
        assert options["env"]["TMPDIR"] == options["env"]["HOME"] == cwd
        if fixture != "empty" and fixture != ("only_actual" if baseline else "only_control"):
            (root / ".cache/rosetta").mkdir(parents=True)
        if fixture == "same_extra" or (fixture == "extra" and not baseline):
            (root / "extra").mkdir()
        if not baseline and fixture == "file":
            (root / ".cache/rosetta/log").write_text("unexpected")
        if not baseline and fixture == "link":
            (root / ".cache/rosetta").rmdir()
            (root / ".cache/rosetta").symlink_to(root)
        return SimpleNamespace(returncode=0, stderr=b"", stdout=b"" if baseline else b"{}")

    monkeypatch.setattr(namespace["subprocess"], "run", fake)
    if allowed:
        assert namespace["_run"](Path("/synthetic"), "tool")[0] == {}
    else:
        with pytest.raises(AssertionError):
            namespace["_run"](Path("/synthetic"), "tool")
    assert len(paths) == 2 and all(not p.exists() for p in paths)


@pytest.mark.parametrize("field,wrong", [
    ("service_started", True), ("live_installations", 2), ("simulated_installation_state", False),
    ("physical_server", True), ("production_approved", True), ("os_setup_network", False),
    ("host_mounts", True), ("build_network", True), ("scratch_matches_empty_python", False),
    ("containers_removed", False), ("temporary_image_removed", False), ("observer_sha256", "0" * 64),
    ("cli_sha256", "0" * 64), ("arch", "arm64"), ("web_builds", True),
])
def test_package_build_cannot_be_relabelled_as_server_trial(field, wrong, monkeypatch):
    source = inventory.PROOF / "amd64.json"
    raw = inventory.read(source)
    assert raw[field] != wrong
    raw[field] = wrong
    reader = inventory.read
    monkeypatch.setattr(inventory, "read", lambda path: raw if path == source else reader(path))
    with pytest.raises(AssertionError):
        inventory.records(None, inventory.PROOF)


def test_all_observations_are_checked_in_their_actual_scope():
    entries = inventory.records(None, inventory.PROOF)
    assert set(entries) == {e + "-ubuntu-" + cpu for e in ("standard", "google") for cpu in ("arm64", "amd64")}
    for key, values in entries.items():
        edition, target = key.split("-", 1)
        assert set(values) == ({"built"} if target == "ubuntu-amd64" else {"installed", "stopped"})
        pins = lesson.arm64().manifest(None, edition)
        for value in values.values():
            lesson.validate_observation(value, edition, target, pins["new.zip"])
            assert len(value["missing_direct_notice"]) == 5 and value["pip"]["version"] == "24.0"
