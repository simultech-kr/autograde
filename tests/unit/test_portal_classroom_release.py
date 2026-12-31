"""Verify both editions, source bundles and issued updates from .47 through .50.

Set AUTOGRADE_SOURCE_TEST_KITS to the directory containing the deliveries
and internal source bundles. No school service or account is accessed.
"""
from dataclasses import replace
from hashlib import sha256
import importlib.util
from io import BytesIO
import json
import os
from pathlib import Path
import runpy
import sys
from zipfile import ZipFile

import pytest

if sys.platform not in ("darwin", "linux"):
    pytest.skip("macOS and Ubuntu release workstations only", allow_module_level=True)

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import build_portal_update as pack
    from scripts import portal_source_bundle as source
    from scripts.portal_installer.prepare import prepare, verified_server
    from scripts.portal_lab_proxy import render as split_proxy
finally:
    sys.path.pop(0)

KITS = Path(os.environ.get("AUTOGRADE_SOURCE_TEST_KITS", pack.ROOT.parent / "output")).resolve()
UPDATE_SHA = {
    48: "fffd5eec413c197c116e801975b29e736ca76a34ad72673ce5e409de0e6650a6",
    49: "06275a6e5dcb45b7ffaa95963cc9957de3ce91d11c5915230c292b617c7cd79f",
    50: "f6e795cee63a19c1d595705fac12c85cd6d88d383d9450210a18acaa38d3663c",
}
SOURCE_SHA = {
    48: "e2a952160f7266f1dfdde1de941945cca2a93d9c5189c59b2f9d3491bd91138d",
    49: "77acf5bae488bfa9aa18a16ba13f8dbc458508e7a34a27242569038f01487bdc",
    50: "e571605aa29f57930498451b3cb7825a732d5e84491641aac560a64d9cf88df1",
}
INDEX = ".autograde-source-manifest.json"
NGINX = "config/nginx-autograde-portal.conf.example"
LAB_CHANGES = {
    NGINX, "release/school_autograde-0.1.0-py3-none-any.whl",
    "src/autograde/fixed_stdio_grader.py",
    "web/src/features/student/PendingReceipt.tsx", "web/src/features/student/scoreboard.ts",
    "web/tests/student-continuity.test.ts", "web/tests/student-scores.test.ts",
}


def _digest(raw):
    return sha256(raw).hexdigest()


def _pin(manifest):
    return _digest(json.dumps(manifest, sort_keys=True, separators=(",", ":")).encode())


@pytest.fixture(scope="module", params=[pack.PORTAL_48, pack.PORTAL_49, pack.PORTAL_50],
                ids=["portal48", "portal49", "portal50"])
def updater(request):
    return request.param


def test_generated_tool_requires_the_right_start_backup_and_direction(tmp_path, updater):
    assert pack.TARGETS == {"R10.49.47": pack.PORTAL_47, "R10.49.48": pack.PORTAL_48,
                            "R10.49.49": pack.PORTAL_49, "R10.49.50": pack.PORTAL_50}
    assert pack.build == pack.PORTAL_47.build
    first, last = updater.start, updater.end
    prior = pack.TARGETS[f"R10.49.{first}"]
    previous, release = prior.release, updater.release
    for invalid in (dict(start=first - 1), dict(guide=prior.guide), dict(release=previous)):
        with pytest.raises(ValueError):
            replace(updater, **invalid)
    folder = tmp_path.resolve() / "tool"
    updater.install_tool(folder)
    flow = runpy.run_path(str(folder / "classroom.py"))
    tool = runpy.run_path(str(folder / "maintain.py"))
    assert (flow["PREVIOUS"], flow["CURRENT"], flow["TRANSITION"]) == (
        previous.VERSION, release.VERSION, release.TRANSITION)
    assert flow["TEMPLATE"] == updater.guide.render("handoff.html")
    assert tool["MANIFESTS"] == release.RELEASES and tool["TARGET"] == release.ARCHIVES
    assert len(set(release.PAYLOADS.values())) == len(release.RELEASES) == 4
    check = tool["check_route"]
    check(first, last, "upgrade-plan", False)
    check(first, last, "upgrade", True)
    check(last, last, "upgrade", False)
    for start, end, action in ((first - 1, last, "upgrade"), (last, first, "upgrade"), (first, last, "rollback-plan"),
                               (float(first), last, "upgrade"), (first, float(last), "upgrade"),
                               (str(first), last, "upgrade")):
        with pytest.raises(ValueError):
            check(start, end, action, True)
    with pytest.raises(ValueError):
        check(first, last, "upgrade", False)


def test_lab_guide_limits_claims_to_status_checks_and_requires_proxy_review():
    guide = pack.PORTAL_49.guide
    for name in ("START.html", "README.md", "handoff.html"):
        text = guide.render(name)
        assert "R10.49.48 → R10.49.49" in text and "R10.49.47" not in text
        assert "채점 상태" in text
    manual = guide.render("README.md")
    for item in ("첫 1분", "1초마다", "3초마다", "15초", "Docker 이미지를 교체하지 않습니다",
                 "기존 Nginx 설정을 변경하지 않습니다", "이미 분리한 설정도 담당자가 직접 검토",
                 "/student/api/register", "/student/api/activate", "Autograde-Portal-Lab-Proxy-R10.49.48.zip"):
        assert item in manual


@pytest.fixture(scope="module")
def issued(tmp_path_factory, updater):
    previous = pack.TARGETS[f"R10.49.{updater.start}"].release
    release = updater.release
    old = KITS / ("Autograde-Portal-Trial" if updater.start == 47 else f"Autograde-Portal-{previous.VERSION}")
    new = KITS / f"Autograde-Portal-{release.VERSION}"
    bundle = KITS / f"Autograde-Portal-Source-{release.VERSION}"
    if "AUTOGRADE_SOURCE_TEST_KITS" not in os.environ and not (new.exists() or bundle.exists()):
        pytest.skip("Supply the issued portal kits and internal Git bundle to verify the release bytes")
    work = tmp_path_factory.mktemp("portal-release").resolve()
    patch = (new / updater.guide.ARCHIVE).read_bytes()
    expected = UPDATE_SHA[updater.end]
    assert _digest(patch) == expected
    rebuilt = work / "rebuilt.zip"
    assert updater.build(new, rebuilt, operators=True) == expected
    assert rebuilt.read_bytes() == patch
    with pytest.raises(ValueError):
        updater.build(old, work / "wrong.zip", operators=True)
    assert not (work / "wrong.zip").exists()
    kit = work / "kit"
    with ZipFile(BytesIO(patch)) as zipped:
        assert len(zipped.namelist()) == len(set(zipped.namelist())) == 12
        sums = "".join(f"{_digest(zipped.read(n))}  {n}\n" for n in sorted(zipped.namelist()) if n != "SHA256SUMS")
        assert zipped.read("SHA256SUMS") == sums.encode()
        zipped.extractall(kit)
    assert updater.build(kit / "server", work / "from-server.zip") == expected
    roots = {}
    for version, folder, policy in ((updater.start, old, previous), (updater.end, new, release)):
        for edition, pin in policy.OPERATORS.items():
            raw = (folder / f"Autograde-Portal-{edition}.zip").read_bytes()
            assert _digest(raw) == pin
            files = verified_server(BytesIO(raw), edition, policy.ARCHIVES[edition])
            if version == updater.end:
                name = edition + ".tar.gz"
                with ZipFile(BytesIO(raw)) as zipped:
                    assert zipped.read(name) == (kit / "server" / name).read_bytes()
            root = prepare(files, work / f"{version}-{edition}").parent / "source"
            index = json.loads((root / INDEX).read_bytes())
            assert release.RELEASES[_pin(index)] == (edition, version)
            roots[edition, version] = root
    return kit, roots, bundle


def test_build_commit_binds_both_server_wheels_and_the_two_distinct_dependency_sets(issued, updater, tmp_path):
    _, roots, bundle = issued
    inventory = json.loads((bundle / "inventory.json").read_bytes())
    receipt = json.loads((bundle / "bundle.json").read_bytes())
    assert receipt["synthetic_snapshot"] is True and receipt["production_approved"] is False
    assert receipt["inputs_sha256"] == inventory["inputs_sha256"] == _pin(inventory["inputs"])
    installation = inventory["inputs"]["installation"]
    assert len(installation) == receipt["installation_files"]
    assert len(inventory["inputs"]["build"]) == receipt["build_files"]
    wheels, locks = set(), set()
    for edition in ("standard", "google"):
        root = roots[edition, updater.end]
        info = json.loads((root.parent / "RELEASE.json").read_bytes())
        assert info["trial"] is True and info["modified"] is info["production_approved"] is False
        assert info["source_commit"] == receipt["source_commit"]
        raw = (root / INDEX).read_bytes()
        assert _digest(raw) == info["manifest_sha256"]
        manifest = json.loads(raw)
        assert len(manifest) == info["source_files"] == len(installation) + 3
        assert {k: v for k, v in manifest.items() if not k.startswith("release/")} == installation
        for name, digest in manifest.items():
            assert _digest((root / name).read_bytes()) == digest, name
        wheel, = (root / "release").glob("*.whl")
        assert _digest(wheel.read_bytes()) == info["wheel_sha256"]
        assert manifest["release/server-requirements.txt"] == info["requirements_sha256"]
        assert "release/Autograde-Python-Lab.zip" in manifest
        wheels.add(info["wheel_sha256"])
        locks.add(info["requirements_sha256"])
        expected = {name.removeprefix("src/"): digest for name, digest in installation.items()
                    if name.startswith("src/autograde/")}
        with ZipFile(wheel) as archive:
            assert len(archive.namelist()) == len(set(archive.namelist()))
            actual = {n: _digest(archive.read(n)) for n in archive.namelist() if n.startswith("autograde/")}
            assert actual == expected
            assert b"/student/api/bootstrap" in archive.read("autograde/operations_portal.py")
            assert b"def summarize_portal(" in archive.read("autograde/operations_portal_view.py")
            assert b"portal_probe=inspect_portal" in archive.read("autograde/pilot_portal_cli.py")
            assert b'class="catalog-item"' in archive.read("autograde/instructor_web.py")
            assert b"data-assignment-bulk-controls" in archive.read("autograde/instructor_browser.py")
            assert b".assignment-bulk-panel" in archive.read("autograde/instructor_assignment_style.py")
    assert len(wheels) == 1 and len(locks) == 2
    # Only accept the commit tied to both pinned installations. Restore to a
    # fresh empty repository, then check every input against its recorded hash.
    copy = tmp_path.resolve() / "checked.bundle"
    raw = (bundle / "portal.bundle").read_bytes()
    assert _digest(raw) == receipt["bundle_sha256"] == SOURCE_SHA[updater.end]
    copy.write_bytes(raw)
    # These immutable kits predate today's required reports, backups and
    # student views. Check the original Git tree against its two released
    # manifests instead of running the current builder's input selection.
    git, commit = source.history._git, receipt["source_commit"]
    repo = source.history._init(tmp_path.resolve(), bare=False)
    git(repo, "bundle", "verify", str(copy))
    refs = git(repo, "bundle", "unbundle", str(copy)).decode().splitlines()
    assert sorted(refs) == [f"{commit} HEAD", f"{commit} refs/heads/main"]
    git(repo, "update-ref", "refs/heads/main", commit)
    assert git(repo, "rev-list", "--all").decode().splitlines() == [commit]
    assert not git(repo, "fsck", "--strict", "--full", "--no-progress", "--unreachable")
    git(repo, "read-tree", "HEAD")
    git(repo, "checkout-index", "--all")
    expected = installation | inventory["inputs"]["build"]
    assert len(expected) == 428 + 17
    assert git(repo, "ls-files", "-z").decode().split("\0")[:-1] == sorted(expected)
    for name, digest in expected.items():
        path = repo / name
        assert path.is_file() and not path.is_symlink() and _digest(path.read_bytes()) == digest


@pytest.mark.parametrize("edition,other", [("standard", "google"), ("google", "standard")])
def test_payload_and_recovery_reject_swaps_downgrades_and_corruption(issued, updater, edition, other, tmp_path, monkeypatch):
    kit, roots, _ = issued
    first, last, release = updater.start, updater.end, updater.release
    tool = runpy.run_path(str(kit / "maintain.py"))
    with pytest.raises(ValueError):
        tool["target_version"]((kit / "server" / (other + ".tar.gz")).read_bytes(), edition)
    launcher, target, version = tool["stage"](kit, edition, tmp_path.resolve())
    assert version == last
    # Use the modules staged by the actual updater, including its recovery guard.
    for name in ("deployment_config", "supervisor", "upgrade_compatibility", "upgrade_tree", "upgrade_web",
                 "deploy", "upgrade_release"):
        spec = importlib.util.spec_from_file_location(name, launcher.parent / (name + ".py"))
        module = importlib.util.module_from_spec(spec)
        monkeypatch.setitem(sys.modules, name, module)
        spec.loader.exec_module(module)
    check = module.check_compatibility
    before = roots[edition, first]
    result = check(before, target)
    assert result["reviewed_transition"] == release.TRANSITION
    assert result["source_platform_schema"] == result["platform_schema"] == 28
    assert result["migration_required"] is result["rollback_supported"] is False
    assert result["proxy_policy"] == "manual-review-required"
    assert result["storage_sha256"] == release.PAYLOADS[edition, first]
    assert result["target_sha256"] == release.PAYLOADS[edition, last]
    assert "reviewed_transition" not in check(target, target)
    for start, end in ((roots[other, first], target), (target, before), (before, roots[other, last])):
        with pytest.raises(ValueError):
            check(start, end)

    deploy = sys.modules["deploy"]
    profile = {"installation_id": "review"}
    old = json.loads((before / INDEX).read_bytes())
    new = json.loads((target / INDEX).read_bytes())
    if last == 49:
        assert old.keys() == new.keys()
        assert {path for path, digest in new.items() if old[path] != digest} == LAB_CHANGES
    if last == 50:
        assert old.keys() == new.keys()
        changed = {path for path, digest in new.items() if old[path] != digest}
        assert len(changed) == 25
        assert {"src/autograde/submission_review.py", "web/src/features/navigation.ts",
                "web/src/features/student/useStudentListHistory.ts"} <= changed
        assert old[NGINX] == new[NGINX]
        assert all(name.startswith(("src/autograde/", "web/src/", "web/tests/"))
                   or name == "release/school_autograde-0.1.0-py3-none-any.whl" for name in changed)
    foreign = json.loads((roots[other, last] / INDEX).read_bytes())
    log = dict(current_release=deploy.release_id(profile, old), target_release=deploy.release_id(profile, new))
    module.verify_pending(deploy, profile, log, old, new, release.RELEASES)
    for data, start, end in ((log, new, old), (log, old, foreign), (dict(log, target_release="stale"), old, new)):
        with pytest.raises(ValueError):
            module.verify_pending(deploy, profile, data, start, end, release.RELEASES)
    if last == 49:
        # Only the example stored with the application changes. A manually
        # patched example cannot be substituted for either reviewed snapshot.
        candidate = target / NGINX
        original = candidate.read_bytes()
        assert split_proxy((before / NGINX).read_text()).encode() == original
        candidate.write_bytes((before / NGINX).read_bytes())
        with pytest.raises(ValueError):
            check(before, target)
        candidate.write_bytes(original)
    (target / "src/autograde/operations_portal.py").write_bytes(b"changed")
    with pytest.raises(ValueError):
        check(before, target)
