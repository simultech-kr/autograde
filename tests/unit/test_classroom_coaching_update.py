"""Exercise the issued .31 → .32 maintainer without starting a server or modifying an installation."""
from hashlib import sha256
from importlib.util import module_from_spec, spec_from_file_location
import json
import os
from pathlib import Path
import runpy
import shutil
import sys
from zipfile import ZipFile

import pytest

from scripts import build_classroom_update as builder


PROGRAMS = {
    "maintain.py": "92362a41355d53272bfd3cf960844619327e066a5e3e9837233017944021df1a",
    "scripts/deploy/upgrade_compatibility.py": "f4b1298ec568fc084ca83e695bd240cfa6ead55a241f522762d9200b46e13938",
    "scripts/deploy/upgrade_release.py": "cc1dbe7b54d6724764e5104842fa0cc90e6d66d9034a465327c7a8e32496cf56",
    "scripts/deploy/upgrade_web.py": "c09d23e3faa8fc41ce7ee10518b20b7f83d4154bb2cb9582240e0a65a828710e",
}
SERVERS = {
    31: {
        "standard": "fc5d40a22b95918383ccdfe94641c8d80806c3f77d9f9146ac29210149a12766",
        "google": "942daa70257600d288cc742d84aa04450efe8d15f2ea71cc0d9ebfe483db238f",
    },
    32: {
        "standard": "40285f928d02b6c24572b6e6d729290734903171d36cf5c8759a3e4a9326a2ab",
        "google": "563e7ab99547f68d9a57d9320a06da6ade25074a849f60af1298ac585d29d5da",
    },
}


def _tool(folder, version):
    builder.install_tool(folder, target=version)
    return runpy.run_path(str(folder / "maintain.py"))


@pytest.fixture
def kit(tmp_path):
    folder = tmp_path.resolve() / "update"
    return folder, _tool(folder, 32)


def test_generated_programs_and_edition_catalog_are_pinned(kit):
    folder, cli = kit
    assert {p.relative_to(folder).as_posix(): sha256(p.read_bytes()).hexdigest()
            for p in folder.rglob("*") if p.is_file()} == PROGRAMS
    assert cli["TOOLS"] == {Path(p).name: pin for p, pin in PROGRAMS.items() if p != "maintain.py"}
    assert cli["COACHING"] == SERVERS[32]
    assert set(cli["MANIFESTS"].values()) == {(edition, version) for version in SERVERS
                                              for edition in SERVERS[version]}
    assert all(builder.TARGETS[version] == pins for version, pins in SERVERS.items())


def test_plan_requires_no_backup_but_first_switch_requires_one(kit):
    _, cli = kit
    check = cli["check_route"]
    check(31, 32, "upgrade-plan", False)
    with pytest.raises(ValueError, match="--backup-sha256"):
        check(31, 32, "upgrade", False)
    check(31, 32, "upgrade", True)
    check(32, 32, "upgrade", False)
    check(31, 32, "recover-upgrade", False)
    for start, target in ((30, 32), (31, 31), (32, 31), (32, 33)):
        with pytest.raises(ValueError):
            check(start, target, "upgrade", True)
    with pytest.raises(ValueError, match="복귀 불가"):
        check(32, 32, "rollback-plan", True)


@pytest.mark.parametrize("version", (31, 32))
def test_unreviewed_archive_never_reaches_staging(kit, version):
    folder, cli = kit
    (folder / "server").mkdir()
    (folder / "server/standard.tar.gz").write_bytes(f"R10.49.{version}".encode())
    temp = folder.parent / "stage"
    with pytest.raises(ValueError, match="동일한 판"):
        cli["stage"](folder, "standard", temp)
    assert not temp.exists()


@pytest.fixture(scope="module")
def archives(tmp_path_factory):
    """Accept only independently pinned inputs. Staging and edits stay in pytest-owned directories."""
    source = {31: os.getenv("AUTOGRADE_PRACTICE_DIR"), 32: os.getenv("AUTOGRADE_COACHING_DIR")}
    if not any(source.values()):
        pytest.skip("Set AUTOGRADE_PRACTICE_DIR and AUTOGRADE_COACHING_DIR to the two server directories")
    assert all(source.values())
    work = tmp_path_factory.mktemp("coaching").resolve()
    trees = {}
    for version, location in source.items():
        folder = work / str(version)
        cli = _tool(folder, version)
        (folder / "server").mkdir()
        for edition, pin in SERVERS[version].items():
            name = edition + ".tar.gz"
            raw = (Path(location) / name).read_bytes()
            assert sha256(raw).hexdigest() == pin
            assert cli["target_version"](raw, edition) == version
            (folder / "server" / name).write_bytes(raw)
            launcher, tree, target = cli["stage"](folder, edition, folder / edition)
            assert target == version
            for script, digest in cli["TOOLS"].items():
                assert sha256((launcher.parent / script).read_bytes()).hexdigest() == digest
            trees[edition, version] = tree
    return work / "32", trees


@pytest.fixture
def policy(archives, monkeypatch):
    folder, trees = archives
    deploy = folder / "standard/maintenance/scripts/deploy"
    spec = spec_from_file_location("upgrade_compatibility", deploy / "upgrade_compatibility.py")
    core = module_from_spec(spec)
    spec.loader.exec_module(core)
    monkeypatch.setitem(sys.modules, spec.name, core)
    return trees, core, runpy.run_path(str(deploy / "upgrade_web.py"))["check_compatibility"]


@pytest.mark.parametrize("edition,other", [("standard", "google"), ("google", "standard")])
def test_real_transition_changes_server_and_web_without_data_migration(policy, edition, other):
    trees, core, check = policy
    old, new = trees[edition, 31], trees[edition, 32]
    report = check(old, new, "upgrade-plan")
    assert report == check(old, new, "upgrade")
    assert report["edition"] == edition
    assert report["reviewed_transition"] == "coaching-r10.49.31-r10.49.32"
    assert report["platform_schema"] == report["source_platform_schema"] == 28
    assert report["migration_required"] is report["rollback_supported"] is False
    assert report["source_manifest_sha256"] != report["target_manifest_sha256"]
    assert report["storage_sha256"] != report["target_sha256"]
    assert report["storage_sha256"] == core._fingerprint(core._inspect(old))
    assert report["target_sha256"] == core._fingerprint(core._inspect(new))
    repeated = check(new, new)
    assert repeated["storage_sha256"] == report["target_sha256"]
    assert "reviewed_transition" not in repeated and "target_sha256" not in repeated
    for start, finish in ((new, old), (old, old), (old, trees[other, 32]), (new, trees[other, 32])):
        with pytest.raises(ValueError, match="같은 판"):
            check(start, finish)
    with pytest.raises(ValueError, match="복귀 불가"):
        check(new, old, "rollback-plan")


def test_old_server_payload_cannot_pass_with_new_web_manifest(policy, monkeypatch):
    trees, core, check = policy
    old, new = trees["standard", 31], trees["standard", 32]
    # Independently exercise the second check after a successful source-manifest review.
    prior_payload = core._inspect(old)
    monkeypatch.setattr(core, "_inspect", lambda _: prior_payload)
    with pytest.raises(ValueError, match="서버 패키지와 설치 기록"):
        check(old, new)


@pytest.mark.parametrize("part", ["web/src/features/student/PracticeEditor.tsx",
                                  "src/autograde/instructor_case_insights.py", "wheel"])
def test_actual_source_or_wheel_alteration_rejected_even_with_local_hash_edit(policy, tmp_path, part):
    trees, _, check = policy
    old = trees["standard", 31]
    changed = shutil.copytree(trees["standard", 32], tmp_path.resolve() / "changed")
    member = next((changed / "release").glob("*.whl")) if part == "wheel" else changed / part
    manifest = changed / ".autograde-source-manifest.json"
    files = json.loads(manifest.read_bytes())
    data = member.read_bytes() + b"\n"
    member.write_bytes(data)
    with pytest.raises(ValueError, match="실제 파일"):
        check(old, changed)
    files[member.relative_to(changed).as_posix()] = sha256(data).hexdigest()
    manifest.write_text(json.dumps(files), encoding="utf-8")
    with pytest.raises(ValueError, match="설치 목록"):
        check(old, changed)
    manifest.write_bytes(b'{"a":"a","a":"a"}')
    with pytest.raises(ValueError, match="중복"):
        check(old, changed)


def test_real_kit_refuses_edition_swap_or_policy_edit(kit, archives):
    folder, cli = kit
    original, _ = archives
    (folder / "server").mkdir()
    staged = folder.parent / "work"
    target = folder / "server/standard.tar.gz"
    shutil.copyfile(original / "server/google.tar.gz", target)
    with pytest.raises(ValueError, match="동일한 판"):
        cli["stage"](folder, "standard", staged)
    assert not staged.exists()
    shutil.copyfile(original / "server/standard.tar.gz", target)
    (folder / "scripts/deploy/upgrade_web.py").write_bytes(b"# changed")
    with pytest.raises(ValueError, match="변경"):
        cli["stage"](folder, "standard", staged)


def test_real_update_zip_is_reproducible_and_contains_only_pinned_programs_and_archives(archives, tmp_path):
    folder, _ = archives
    first, second = (tmp_path.resolve() / name for name in ("a.zip", "b.zip"))
    server = folder / "server"
    assert builder.build(server, first, target=32) == builder.build(server, second, target=32)
    expected = dict(PROGRAMS, **{f"server/{k}.tar.gz": v for k, v in SERVERS[32].items()})
    expected["README.md"] = sha256(builder.manual(32, inspected=False)).hexdigest()
    with ZipFile(first) as archive:
        assert sorted(archive.namelist()) == sorted([*expected, "SHA256SUMS"])
        assert {k: sha256(archive.read(k)).hexdigest() for k in expected} == expected
        assert archive.read("SHA256SUMS").decode() == "".join(f"{expected[k]}  {k}\n" for k in sorted(expected))
