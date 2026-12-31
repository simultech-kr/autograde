"""Test operator inputs separately from the synthetic DB and HTTPS exercises."""
from hashlib import sha256
from io import BytesIO
import os
from pathlib import Path
import runpy
import shutil
import sys
import tarfile
from zipfile import ZipFile

import pytest

if sys.platform == "win32":
    pytest.skip("The institutional updater needs a POSIX host", allow_module_level=True)

import test_fast_update_recovery as recovery
from scripts.build_operations_update import PORTAL_51, PORTAL_52, ROOT
from scripts.portal_update import ops_release, ux_release, menu_release

BASE = Path(os.environ.get("AUTOGRADE_SOURCE_TEST_KITS", ROOT.parent / "output")).resolve()
TARGET = BASE / "Autograde-Operations-Preview"
PREVIOUS = BASE / ("Autograde-Portal-" + ux_release.VERSION)
COMPACT = BASE / ("Autograde-Compact-" + menu_release.VERSION)
ORIGINAL = BASE / ("Autograde-Compact-" + ops_release.VERSION)
PINS = {51: "cebe92f6eb8830db40d3a01ffb51c1e276cec804bf4678c5884727dcb2b1d851",
        52: "89c074ac1d3b053b6ea959ee3c7c7c5f537ed50f1c8e88e57b591cb71b964242"}


@pytest.fixture(scope="module", params=[PORTAL_51, PORTAL_52], ids=["50-to-51", "51-to-52"])
def updater(request):
    return request.param


@pytest.fixture(scope="module")
def bundle(tmp_path_factory, updater):
    dest = tmp_path_factory.mktemp(f"ops{updater.end}").resolve()
    updater.install_tool(dest / "kit")
    return dest / "kit"


def test_launcher_checks_version_action_and_backup(bundle, updater):
    start, end, release = updater.start, updater.end, updater.release
    launcher = runpy.run_path(str(bundle / "maintain.py"))
    guided = runpy.run_path(str(bundle / "classroom.py"))
    assert launcher["TOOLS"]["upgrade_backup.py"] == guided["CHECKER_DIGEST"]
    assert guided["PINNED"]["maintain.py"] == sha256((bundle / "maintain.py").read_bytes()).hexdigest()
    assert launcher["MANIFESTS"] == release.RELEASES
    assert launcher["TARGET"] == release.ARCHIVES
    assert (guided["PREVIOUS"], guided["CURRENT"]) == (f"R10.49.{start}", release.VERSION)
    assert set(launcher["MANIFESTS"].values()) == set(release.PAYLOADS) == set(release.EXAMPLES)
    assert {v for _, v in release.PAYLOADS} == {start, end}
    route = launcher["check_route"]
    for prev, to, action in [(start-1, end, "upgrade"), (start, start, "upgrade"), (end, start, "rollback"),
                             (start, end, "rollback"), (start, end, "rollback-plan"), (end, end, "invalid"),
                             (str(start), end, "upgrade"), (start, float(end), "upgrade")]:
        with pytest.raises(ValueError):
            route(prev, to, action, True)
    for prev, action in [(start, "upgrade"), (end, "rollback")]:
        with pytest.raises(ValueError, match="--backup"):
            route(prev, end, action, False)
        route(prev, end, action + "-plan", False)
        route(prev, end, action, True)


@pytest.mark.parametrize("reverse", [False, True])
def test_interruption_receipts_track_actual_and_requested_versions(bundle, updater, reverse):
    before, after = (updater.end, updater.start) if reverse else (updater.start, updater.end)
    verify = runpy.run_path(str(bundle / "maintain.py"))["verify_result"]
    for status, actual in [("switch-completed", after), ("previous-restored", before),
                           ("no-pending-upgrade", before)]:
        answer = {"status": status}
        verify("recover-upgrade", answer, before, actual)
        assert answer["installed_version"] == f"R10.49.{actual}"
        expected = before if status == "no-pending-upgrade" else after
        assert answer["requested_version"] == f"R10.49.{expected}"
        with pytest.raises(ValueError):
            verify("recover-upgrade", answer, before, before if actual == after else after)
    for invalid in ("upgraded", "rollback-available", "rolled-back", "wrong"):
        with pytest.raises(ValueError):
            verify("recover-upgrade", {"status": invalid}, before, after)


@pytest.fixture(scope="module")
def issued(tmp_path_factory, updater):
    is_menu = updater.end == 52
    previous_media, current_media = (ORIGINAL, COMPACT) if is_menu else (PREVIOUS, TARGET)
    if not (previous_media.exists() and current_media.exists()) and "AUTOGRADE_SOURCE_TEST_KITS" not in os.environ:
        pytest.skip(f"Supply .{updater.start} and .{updater.end} trial media in AUTOGRADE_SOURCE_TEST_KITS")
    base = tmp_path_factory.mktemp("portal-ops-pair").resolve()
    out = base / updater.guide.ARCHIVE
    def build(path):
        if is_menu:
            return updater.build_from_compact(COMPACT, path, target="macos-arm64")
        return updater.build(TARGET, path)
    digest = build(out)
    with pytest.raises(ValueError):
        build(out)
    assert digest == sha256(out.read_bytes()).hexdigest() == PINS[updater.end] == build(base / "repeat.zip")
    with ZipFile(out) as archive:
        names = archive.namelist()
        assert len(names) == len(set(names)) == 12
        checks = {name: pin for pin, name in (line.split("  ") for line in archive.read("SHA256SUMS").decode().splitlines())}
        assert set(checks) == set(names) - {"SHA256SUMS"}
        assert all(sha256(archive.read(n)).hexdigest() == pin for n, pin in checks.items())
        assert all(i.external_attr >> 16 == 0o100600 for i in archive.infolist())
        archive.extractall(base / "update")
    previous = {}
    for edition in ("standard", "google"):
        if is_menu:
            from scripts.portal_setup.driver import pins
            name = f"Autograde-Compact-{edition}-macos-arm64.zip"
            pin = pins((ORIGINAL / "SHA256SUMS").read_bytes())[name]
        else:
            name = f"Autograde-Portal-{edition}.zip"
            pin = ux_release.OPERATORS[edition]
        data = (previous_media / name).read_bytes()
        assert sha256(data).hexdigest() == pin
        with ZipFile(BytesIO(data)) as old:
            server = old.read("server.tar.gz" if is_menu else edition + ".tar.gz")
        assert sha256(server).hexdigest() == (ops_release if is_menu else ux_release).ARCHIVES[edition]
        with tarfile.open(fileobj=BytesIO(server), mode="r:gz") as archive:
            archive.extractall(base / edition, filter="data")
        previous[edition] = base / edition / "Autograde-Institution-Python/source"
    return base / "update", previous


@pytest.mark.parametrize("edition,other", [("standard", "google"), ("google", "standard")])
def test_packaged_comparison_is_exact_and_directional(issued, edition, other, tmp_path, monkeypatch, updater):
    kit, old = issued
    launch, _, policy = recovery._load(kit, monkeypatch)
    _, new, version = launch["stage"](kit, edition, tmp_path.resolve())
    assert version == updater.end
    for origin, target, direction, initial, final in [
        (old[edition], new, "upgrade", updater.start, updater.end),
        (new, old[edition], "rollback", updater.end, updater.start)
    ]:
        comparison = policy.check_compatibility(origin, target, direction)
        assert comparison["storage_sha256"] == updater.release.PAYLOADS[edition, initial]
        assert comparison["target_sha256"] == updater.release.PAYLOADS[edition, final]
        assert comparison["reviewed_transition"] == f"portal-r10.49.{initial}-r10.49.{final}"
        assert not comparison["migration_required"]
    for origin, target, action in ((old[other], new, "upgrade"), (new, old[other], "rollback"),
                                   (old[edition], new, "rollback"), (new, old[edition], "upgrade"),
                                   (new, new, "rollback"), (old[edition], old[edition], "upgrade")):
        with pytest.raises(ValueError):
            policy.check_compatibility(origin, target, action)
    for file in ["docs/operations/institution-operations.md", "src/autograde/backup_health.py",
                 "scripts/deploy/deploy.py", "web/src/app/layout.tsx", "src/autograde/instructor_design.py",
                 "src/autograde/instructor_browser.py"]:
        path = new / file
        original = path.read_bytes()
        path.write_bytes(original + b"\n")
        with pytest.raises(ValueError):
            policy.check_compatibility(new, old[edition], "rollback-plan")
        with pytest.raises(ValueError):
            policy.check_compatibility(old[edition], new, "upgrade-plan")
        path.write_bytes(original)


@pytest.mark.parametrize("fault", ["modified", "edition", "link"])
def test_packaging_does_not_publish_mixed_or_modified_archives(issued, tmp_path, fault, updater):
    work = tmp_path.resolve()
    current = issued[0] / "server"
    standard, google = [work / f"Autograde-Operations-{ed}-trial.tar.gz" for ed in ("standard", "google")]
    shutil.copyfile(current / "google.tar.gz", google)
    if fault == "link":
        standard.symlink_to(current / "standard.tar.gz")
    else:
        shutil.copyfile(current / ("google.tar.gz" if fault == "edition" else "standard.tar.gz"), standard)
        if fault == "modified":
            with standard.open("ab") as output:
                output.write(b"x")
    archive = work / updater.guide.ARCHIVE
    with pytest.raises(ValueError):
        updater.build(work, archive)
    assert not archive.exists()


@pytest.mark.parametrize("fault", ["symlink", "checksum", "wrong-zip", "target", "wrong-version"])
def test_rebuild_rejects_unsupported_or_untrusted_compact_inputs(tmp_path, fault):
    root = tmp_path.resolve()
    index = ROOT / "docs/testing/assets/compact52/SHA256SUMS"
    if fault == "symlink":
        (root / "SHA256SUMS").symlink_to(index)
    else:
        (root / "SHA256SUMS").write_bytes(index.read_bytes() + (b"x" if fault == "checksum" else b""))
    (root / "Autograde-Compact-standard-macos-arm64.zip").write_bytes(b"wrong version")
    launcher = PORTAL_51 if fault == "wrong-version" else PORTAL_52
    output = root / launcher.guide.ARCHIVE
    with pytest.raises(ValueError):
        launcher.build_from_compact(root, output, target="../" if fault == "target" else "macos-arm64")
    assert not output.exists()
