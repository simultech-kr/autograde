"""Verify only reviewed forward transitions are included in the R10.49.36 operator handoff."""
from hashlib import sha256
from pathlib import Path
import runpy
import shutil
from zipfile import ZipFile

import pytest

from scripts import build_classroom_update as builder
from scripts.bicycle_proxy_review import PINS

ROOT = Path(__file__).resolve().parents[2]
PROGRAMS = {
    "maintain.py": "a13e67e87d87353920a66dab61452fecd22f99d979e113e47a9b55136959e2f8",
    "proxy-review.py": "bd18a0e603f14b6915a59c5252bf8e8ad108efb3803f9eedc51ff8c5db8fa3ed",
    "scripts/deploy/upgrade_compatibility.py": "f4b1298ec568fc084ca83e695bd240cfa6ead55a241f522762d9200b46e13938",
    "scripts/deploy/upgrade_release.py": "3e959dd472c28d9e81752305541cbcf1262cab30dfd6e08d63298344d5ce5188",
    "scripts/deploy/upgrade_web.py": "fbfade14b6e9f3f66e7f693a5c6312cb2984bfe18c6f7f871d96d00e1294eec0",
    **{"proxy/" + name: pin for name, pin in PINS.items()},
}
ARCHIVES = {
    "server/google.tar.gz": "7a22c9cc2fa82b675193226d376016119d4cb93ddac70496a270c1cb707ec7ed",
    "server/standard.tar.gz": "66ca31be089478b4b0a36db47f71b83ae8431fcd62f36918d2d779edc5a39ebf",
}


@pytest.fixture
def kit(tmp_path):
    folder = tmp_path.resolve() / "kit"
    builder.install_tool(folder, target=36)
    return folder, runpy.run_path(str(folder / "maintain.py"))


def test_only_exact_programs_no_customer_config(kit):
    folder, cli = kit
    assert {p.relative_to(folder).as_posix(): sha256(p.read_bytes()).hexdigest()
            for p in folder.rglob("*") if p.is_file()} == PROGRAMS
    assert {f"server/{edition}.tar.gz": h for edition, h in cli["BICYCLE"].items()} == ARCHIVES
    assert sorted(cli["MANIFESTS"].values()) == [(edition, version) for edition in ("google", "standard")
                                                 for version in range(32, 37)]
    for name, digest in cli["TOOLS"].items():
        assert PROGRAMS["scripts/deploy/" + name] == digest


@pytest.mark.parametrize("version", [32, 33, 34, 35])
def test_plan_only_until_a_backup_is_supplied(kit, version):
    _, cli = kit
    check = cli["check_route"]
    check(version, 36, "upgrade-plan", False)
    check(version, 36, "upgrade", True)
    check(36, 36, "upgrade", False)
    with pytest.raises(ValueError, match="--backup-sha256"):
        check(version, 36, "upgrade", False)
    with pytest.raises(ValueError, match="복귀 불가"):
        check(36, 36, "rollback-plan", False)
    for current, target in ((31, 36), (37, 36), (version, 35)):
        with pytest.raises(ValueError):
            check(current, target, "upgrade", True)


@pytest.fixture
def paired():
    site = ROOT.parent / "output/Autograde-Python-Institution-R10.49.36"
    if not site.exists():
        pytest.skip("Needs the local .36 paired institution release")
    return site / "server"


def test_actual_zip_is_exact_repeatable_and_cannot_overwrite(tmp_path, paired):
    first = tmp_path.resolve() / "first.zip"
    second = first.with_name("second.zip")
    assert builder.build(paired, first, target=36) == builder.build(paired, second, target=36)
    assert first.read_bytes() == second.read_bytes()
    with pytest.raises(ValueError):
        builder.build(paired, first, target=36)
    expected = {**PROGRAMS, **ARCHIVES,
                "README.md": sha256(builder.manual(36, inspected=False)).hexdigest()}
    with ZipFile(first) as archive:
        # The builder walks the sorted tree, so proxy/config comes before proxy-review.py.
        paths = sorted(expected, key=lambda name: Path(name).parts)
        assert archive.namelist() == [*paths, "SHA256SUMS"]
        assert {name: sha256(archive.read(name)).hexdigest() for name in expected} == expected
        assert archive.read("SHA256SUMS").decode() == "".join(f"{expected[k]}  {k}\n" for k in paths)
        assert all((item.external_attr >> 16) == 0o100600 for item in archive.infolist())
        manual = archive.read("README.md").decode()
        for phrase in ("proxy-review.py", "recover-upgrade", "rehearse-restore", "upgrade-plan",
                       "python_practice_drafts", "portal_faculty", "rollback_supported"):
            assert phrase in manual


def test_policy_edit_and_wrong_archive_rejected(tmp_path, paired, kit):
    folder, cli = kit
    staged = tmp_path.resolve() / "stage"
    (folder / "server").mkdir()
    standard = folder / "server/standard.tar.gz"
    shutil.copyfile(paired / "google.tar.gz", standard)
    with pytest.raises(ValueError, match="동일한 판"):
        cli["stage"](folder, "standard", staged)
    assert not staged.exists()
    shutil.copyfile(paired / "standard.tar.gz", standard)
    (folder / "scripts/deploy/upgrade_web.py").write_text("# changed")
    with pytest.raises(ValueError, match="변경"):
        cli["stage"](folder, "standard", staged)
    assert not (staged / "maintenance/scripts/deploy/upgrade_web.py").exists()
