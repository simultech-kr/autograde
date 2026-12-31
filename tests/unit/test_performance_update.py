"""Only the released .38 server can take this in-place Python performance update."""
from hashlib import sha256
import json
from pathlib import Path
import runpy
import subprocess
import sys
import tarfile
from zipfile import ZipFile

import pytest

from scripts import build_classroom_update as builder, classroom_performance_upgrade as upgrade
from scripts import classroom_publication_policy as previous, publication_proxy_review
from scripts.deploy import upgrade_compatibility as core
from scripts import performance_receipt
from test_bicycle_proxy_review import _install, _review, pytestmark  # noqa: F401


OUT = Path(__file__).resolve().parents[3] / "output"
ARCHIVES = {v: OUT / f"Autograde-Python-Institution-R10.49.{v}/server" for v in (38, 39)}
KIT = "02e2495b890bdf703c70992af4e50a30e56632a5b09d8fb7fbcfa53a28fb9c36"
CLI = "965d128c3b490f74297f4453e488b1a42231faa25dff846a1fd949bd3a4061fc"
CHANGED = {"platform_grader.py", "fixed_stdio_grader.py", "platform_bundle.py",
           "python_web_submission.py", "platform_state.py"}


@pytest.fixture
def kit(tmp_path):
    directory = tmp_path.resolve() / "kit"
    builder.install_tool(directory, target=39)
    return directory


def test_reviewed_program_and_catalog(kit):
    assert sha256((kit / "maintain.py").read_bytes()).hexdigest() == CLI
    program = runpy.run_path(str(kit / "maintain.py"))
    assert program["PERFORMANCE"] == builder.TARGETS[39]
    assert program["MANIFESTS"] == upgrade.RELEASES
    assert set(upgrade.RELEASES.values()) == set(upgrade.PAYLOADS) == {
        (ed, v) for ed in ("standard", "google") for v in (38, 39)}
    assert {k: v for k, v in upgrade.RELEASES.items() if v[1] == 38} == {
        k: v for k, v in previous.RELEASES.items() if v[1] == 38}
    for k in ("google", "standard"):
        assert previous.PAYLOADS[k, 38] == upgrade.PAYLOADS[k, 38]
    tools = kit / "scripts/deploy"
    assert program["TOOLS"] == {p.name: sha256(p.read_bytes()).hexdigest() for p in tools.iterdir()}
    # Use the same supervisor and config imports as staging. Do not put
    # these version-specific top-level modules into pytest's import cache.
    run = subprocess.check_output([
        sys.executable, "-ISB", "-c",
        "import sys,json; sys.path[:0] = sys.argv[1:]; import upgrade_release as r; "
        "print(json.dumps(r._SCHEMA_28_STEPS))",
        tools, Path(builder.ROOT) / "scripts/deploy",
    ])
    steps = json.loads(run)
    assert [k for k in steps if k.startswith("performance-")] == [upgrade.transition(38)]
    assert "38 → R10.49.39" in steps[upgrade.transition(38)][0]


@pytest.mark.parametrize("version", [None, True, 31, 32, 36, 37, 39, 40, "38", 38.0])
def test_policy_rejects_other_start_versions(version):
    with pytest.raises(ValueError, match="38"):
        upgrade.transition(version)


def test_maintenance_only_switches_with_backup_and_no_rollback(kit):
    check = runpy.run_path(str(kit / "maintain.py"))["check_route"]
    check(38, 39, "upgrade-plan", False)
    with pytest.raises(ValueError, match="--backup-sha256"):
        check(38, 39, "upgrade", False)
    check(38, 39, "upgrade", True)
    check(39, 39, "upgrade", False)
    for start, end, action in [(38, 39, "rollback-plan"), (39, 38, "upgrade"),
                               (37, 39, "upgrade-plan"), (39, 40, "upgrade")]:
        with pytest.raises(ValueError):
            check(start, end, action, True)


@pytest.mark.parametrize("platform,edition", [("ubuntu", "standard"), ("macos", "google")])
def test_38_proxy_reuse_and_customizations_are_read_only(kit, platform, edition):
    original = kit.parent / "before"
    builder.install_tool(original, target=38)
    root = _install(original, platform, previous=False)
    report = _review(kit, root)
    assert report["status"] == "separate-ready" and report["profile_edition"] == edition
    assert report["semester_post_route"] == "web-default" and report["changes"] == []
    nginx = root / "config/nginx.conf"
    changed = nginx.read_bytes() + b"# local school configuration\n"
    nginx.write_bytes(changed)
    report = _review(kit, root)
    assert report["status"] == "custom-config" and report["semester_post_route"] == "manual-review"
    dest = kit.parent / "alternate.conf"
    _review(kit, root, candidate=dest, error=True)
    assert not dest.exists() and nginx.read_bytes() == changed


@pytest.mark.parametrize("part", ["server", "upgrade_tree.py", "upgrade_web.py", "upgrade_release.py"])
def test_staging_refuses_substituted_payload_before_launch(kit, part):
    program = runpy.run_path(str(kit / "maintain.py"))
    bundle = kit / "server" / "standard.tar.gz"
    bundle.parent.mkdir()
    if part == "server":
        bundle.write_bytes(b"untrusted")
    else:
        if not ARCHIVES[39].exists():
            pytest.skip("Requires the offline .39 archive")
        bundle.write_bytes((ARCHIVES[39] / bundle.name).read_bytes())
        (kit / "scripts/deploy" / part).write_bytes(b"raise AssertionError()")
    with pytest.raises(ValueError):
        program["stage"](kit, "standard", kit.parent / "staging")


@pytest.mark.skipif(not all(p.exists() for p in ARCHIVES.values()), reason="Needs both offline release pairs")
@pytest.mark.parametrize("edition", ["standard", "google"])
def test_actual_release_payload_delta_and_cross_edition_refusal(kit, edition, monkeypatch):
    monkeypatch.setitem(sys.modules, "upgrade_compatibility", core)

    def extract(version, variant):
        path = ARCHIVES[version] / f"{variant}.tar.gz"
        assert sha256(path.read_bytes()).hexdigest() == builder.TARGETS[version][variant]
        dest = kit.parent / f"{variant}-{version}"
        with tarfile.open(path, "r:gz") as tar:
            tar.extractall(dest, filter="data")
        root = dest / "Autograde-Institution-Python/source"
        manifest = json.loads((root / ".autograde-source-manifest.json").read_bytes())
        fingerprint = sha256(json.dumps(manifest, sort_keys=True).encode()).hexdigest()[:16]
        assert performance_receipt.EDITIONS[variant][version-37] == fingerprint
        for key in publication_proxy_review.PINS:
            relative = "scripts/deploy/" + key if key == "deployment_config.py" else key
            assert (root / relative).read_bytes() == (kit / "proxy" / key).read_bytes()
        return root

    old, new = (extract(v, edition) for v in (38, 39))
    wrong = extract(39, "standard" if edition == "google" else "google")
    a, b = core._inspect(old), core._inspect(new)
    assert a.keys() == b.keys()
    assert {k for k in a if a[k] != b[k]} == {"autograde/" + name for name in CHANGED}
    plan = upgrade.check_compatibility(old, new, operation="upgrade-plan")
    assert plan["reviewed_transition"] == upgrade.transition(38)
    assert plan["edition"] == edition and plan["source_platform_schema"] == plan["platform_schema"] == 28
    assert plan["storage_sha256"] != plan["target_sha256"]
    assert not plan["migration_required"] and not plan["rollback_supported"]
    assert "reviewed_transition" not in upgrade.check_compatibility(new, new)
    for before, target in ((old, wrong), (new, old)):
        with pytest.raises(ValueError, match="같은 판"):
            upgrade.check_compatibility(before, target)
    changed = new / "src/autograde/platform_grader.py"
    changed.write_bytes(changed.read_bytes() + b"\n")
    with pytest.raises(ValueError, match="실제 파일"):
        upgrade.check_compatibility(old, new)
    # Updating a checksum in the local manifest is insufficient.
    index = new / ".autograde-source-manifest.json"
    files = json.loads(index.read_bytes())
    files["src/autograde/platform_grader.py"] = sha256(changed.read_bytes()).hexdigest()
    index.write_text(json.dumps(files))
    with pytest.raises(ValueError, match="설치 목록"):
        upgrade.check_compatibility(old, new)


@pytest.mark.skipif(not ARCHIVES[39].exists(), reason="Requires the offline .39 server pair")
def test_shipped_package_is_reproducible_and_never_overwritten(tmp_path):
    out = tmp_path.resolve() / "package.zip"
    assert builder.build(ARCHIVES[39], out, target=39) == KIT
    with ZipFile(out) as archive:
        sums = archive.read("SHA256SUMS").decode().splitlines()
        assert len(sums) == 12 and len(archive.namelist()) == 13
        assert sums == [f"{sha256(archive.read(key)).hexdigest()}  {key}"
                        for key in archive.namelist() if key != "SHA256SUMS"]
    with pytest.raises(ValueError, match="새 ZIP"):
        builder.build(ARCHIVES[39], out, target=39)
    assert sha256(out.read_bytes()).hexdigest() == KIT
