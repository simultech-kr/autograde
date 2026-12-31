"""Check the product handed to operators, using only the two frozen releases."""
from hashlib import sha256
import json
import os
from pathlib import Path
import runpy
import shutil
import tarfile
from zipfile import ZipFile

import pytest

from scripts import build_fast_classroom, build_portal_update as pack
from scripts.portal_update import guide, release

KITS = Path(os.environ.get("AUTOGRADE_SOURCE_TEST_KITS", pack.ROOT.parent / "output"))
SHA = "220b636b1585f068f1250e76688b9f6fd684c5779aeb481fefe4d9fd72e88b1f"


def test_generated_policy_and_route_guards(tmp_path):
    kit = tmp_path.resolve() / "tool"
    pack.install_tool(kit)
    tool = runpy.run_path(str(kit / "maintain.py"))
    operator = runpy.run_path(str(kit / "classroom.py"))
    assert operator["PREVIOUS"] == build_fast_classroom.VERSION
    assert operator["CURRENT"] == release.VERSION
    assert operator["TRANSITION"] == release.TRANSITION
    assert operator["TEMPLATE"] == guide.render("handoff.html")
    assert tool["TARGET"] == release.ARCHIVES
    assert tool["MANIFESTS"] == release.RELEASES
    assert set(release.RELEASES.values()) == set(release.PAYLOADS)
    assert len(set(release.PAYLOADS.values())) == 4
    check = tool["check_route"]
    for version in (45, 48, 46.0, "46", False, None):
        with pytest.raises(ValueError):
            check(version, 47, "upgrade", True)
    for start, target, action in ((46, 47, "upgrade"), (46, 46, "upgrade-plan"), (47, 47, "rollback-plan")):
        with pytest.raises(ValueError):
            check(start, target, action, False)
    check(46, 47, "upgrade", True)
    check(47, 47, "upgrade", False)
    with pytest.raises(ValueError):
        pack.install_tool(kit)


@pytest.fixture(scope="module")
def issued(tmp_path_factory):
    work = tmp_path_factory.mktemp("release").resolve()
    old = KITS / "Autograde-Python-Institution-R10.49.46/server"
    new = KITS / "Autograde-Portal-Trial"
    if not (old.exists() and new.exists()) and "AUTOGRADE_SOURCE_TEST_KITS" not in os.environ:
        pytest.skip("Requires the frozen .46 archives and both portal trial ZIPs")
    path, kit = work / pack.ARCHIVE, work / "kit"
    assert pack.build(new, path, operators=True) == SHA == sha256(path.read_bytes()).hexdigest()
    with ZipFile(path) as archive:
        assert len(archive.infolist()) == 12
        assert all(entry.external_attr >> 16 == 0o100600 for entry in archive.infolist())
        checks = {name: pin for pin, name in (line.split("  ") for line in archive.read("SHA256SUMS").decode().splitlines())}
        assert set(checks) == set(archive.namelist()) - {"SHA256SUMS"}
        assert all(sha256(archive.read(name)).hexdigest() == pin for name, pin in checks.items())
        archive.extractall(kit)
    assert pack.build(kit / "server", work / "copy.zip") == SHA
    with pytest.raises(ValueError):
        pack.build(old, work / "older.zip")
    assert not (work / "older.zip").exists()
    with pytest.raises(ValueError):
        pack.build(kit / "server", path)
    roots = {}
    for edition, pin in build_fast_classroom.ARCHIVES.items():
        source = old / (edition + ".tar.gz")
        assert sha256(source.read_bytes()).hexdigest() == pin
        with tarfile.open(source) as stream:
            stream.extractall(work / edition, filter="data")
        roots[edition] = work / edition / "Autograde-Institution-Python/source"
    return kit, roots


@pytest.mark.parametrize("edition,other", [("standard", "google"), ("google", "standard")])
def test_exact_release_and_edition(issued, edition, other, monkeypatch, tmp_path):
    kit, roots = issued
    tool = runpy.run_path(str(kit / "maintain.py"))
    with pytest.raises(ValueError):
        tool["target_version"]((kit / "server" / (other + ".tar.gz")).read_bytes(), edition)
    _, target, version = tool["stage"](kit, edition, tmp_path.resolve())
    assert version == 47
    # Isolate the generated checker from any similarly named developer modules.
    import importlib.util
    import sys
    for name in ("upgrade_compatibility", "upgrade_tree", "upgrade_web"):
        spec = importlib.util.spec_from_file_location(name, kit / "scripts/deploy" / (name + ".py"))
        module = importlib.util.module_from_spec(spec)
        monkeypatch.setitem(sys.modules, name, module)
        spec.loader.exec_module(module)
    check = module.check_compatibility
    result = check(roots[edition], target)
    assert result["reviewed_transition"] == release.TRANSITION and not result["migration_required"]
    assert result["source_platform_schema"] == result["platform_schema"] == 28
    assert result["target_sha256"] == release.PAYLOADS[edition, 47]
    assert "reviewed_transition" not in check(target, target)
    with pytest.raises(ValueError):
        check(roots[other], target)
    with pytest.raises(ValueError):
        check(target, roots[edition])
    with pytest.raises(ValueError):
        check(roots[edition], target, "rollback")
    page = target / "web/src/components/SkipToContent.tsx"
    page.write_text("// changed")
    with pytest.raises(ValueError):
        check(roots[edition], target)


def test_no_output_for_swapped_operator_zip(issued, tmp_path):
    folder = tmp_path.resolve()
    shutil.copyfile(KITS / "Autograde-Portal-Trial/Autograde-Portal-google.zip",
                    folder / "Autograde-Portal-standard.zip")
    with pytest.raises(ValueError):
        pack.build(folder, folder / pack.ARCHIVE, operators=True)
    assert not (folder / pack.ARCHIVE).exists()


@pytest.mark.parametrize("edition", ["standard", "google"])
def test_documented_update_is_the_reviewed_portal(edition, tmp_path):
    """Reject a stale guide, a replacement build, or a report from another transition."""
    evidence = pack.ROOT / "docs/testing/assets/portal-update"
    details = json.loads((evidence / "release.json").read_bytes())
    fresh = json.loads((evidence.parent / "portal-delivery/release.json").read_bytes())
    assert details["sha256"] == SHA and details["archive"] == pack.ARCHIVE
    assert details["production_approved"] is False
    assert fresh["editions"][edition]["zip_sha256"] == release.OPERATORS[edition]
    assert fresh["editions"][edition]["server_sha256"] == release.ARCHIVES[edition]
    kit = tmp_path.resolve() / "kit"
    pack.install_tool(kit)
    start = json.loads((evidence / "start.json").read_bytes())
    handoff = json.loads((evidence / "handoff.json").read_bytes())
    assert start["sha256"] == sha256((kit / "START.html").read_bytes()).hexdigest()
    assert start["manual_sha256"] == sha256(guide.render("README.md").encode()).hexdigest()
    assert handoff["template_sha256"] == sha256(guide.render("handoff.html").encode()).hexdigest()
    assert start["external_requests"] == 0 and handoff["ok"] is True
    assert start["a4_pages"]["checklist"] == 1
    for platform in ("darwin", "linux"):
        record = (evidence / f"{platform}-{edition}.json").read_bytes()
        case = json.loads(record)
        assert case["platform"] == platform and case["edition"] == edition
        assert case["before"] == build_fast_classroom.ARCHIVES[edition]
        assert case["after"] == release.ARCHIVES[edition] and case["transition"] == release.TRANSITION
        assert case["maintenance_sha256"] == sha256((kit / "maintain.py").read_bytes()).hexdigest()
        assert case["classroom_sha256"] == sha256((kit / "classroom.py").read_bytes()).hexdigest()
        assert case["production_approved"] is case["external_google_account_tested"] is False
        assert case["local_google_config_checked"] is (edition == "google")
        assert case["backup_checks"] == 2 and case["post_submission_backup_receipts"] == 3
        assert case["preservation"]["material_objects"] == 1
        assert case["prior_grades"] == [60, 100] and (case["resubmission"], case["previous_best"]) == (60, 100)
        assert case["navigation"] == dict(next_pages_verified=2, same_course_menu=True, task_count=15)
        assert case["schema"] == dict(verified=True, data_changed=False, from_schema=28, to_schema=28)
        assert case["clean_stops"] == len(case["routes"]) == 3
        assert all(leg == dict.fromkeys(("api", "api_route", "web", "next", "instructor_login",
                                        "instructor_portal", "student_bootstrap", "student_portal"), True)
                   for route in case["routes"] for leg in (route["internal"], route["https"]))
        for key in ("ok", "synthetic", "guided", "loopback", "wrong_sha_rejected", "stale_account_backup_rejected",
                    "idempotent_update", "student_private_source_restored", "private_material_and_history_verified",
                    "content_commit_preserved", "instructor_semester_csv_preserved"):
            assert case[key] is True, key
        if platform == "darwin":
            assert case["interruption_recovery"] is case["missing_css_recovery"] is True
            assert handoff["editions"][edition]["input_sha256"] == sha256(record).hexdigest()
        else:
            log = (evidence / "ubuntu.txt").read_text()
            assert f"Update SHA-256 {SHA}" in log
            assert f"{sha256(record).hexdigest()}  {edition}.json" in log
