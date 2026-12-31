"""Exercise the shipped switch tools and both installed backup readers."""
from hashlib import sha256
from io import BytesIO
import runpy
import sys
from zipfile import ZipFile

import pytest

if sys.platform == "win32":
    pytest.skip("Institutional updates require POSIX paths", allow_module_level=True)

from scripts.build_operations_update import PORTAL_63, ROLLBACK_RECIPES
from scripts.portal_update import lookup_release, receipt_release
from test_account_update import _issued
from test_fast_update_recovery import _load
from test_ide_update import VALID


@pytest.fixture(scope="module")
def kits(tmp_path_factory):
    root = tmp_path_factory.mktemp("lookup").resolve()
    for release in (receipt_release, lookup_release):
        with ZipFile(BytesIO(_issued(release))) as z:
            z.extractall(root / release.VERSION)
    return root / receipt_release.VERSION, root / lookup_release.VERSION


@pytest.mark.parametrize("action,status,before,after", [
    ("upgrade", "upgraded", 62, 63), ("rollback", "rolled-back", 63, 62),
    ("recover-upgrade", "previous-restored", 62, 62), ("recover-upgrade", "previous-restored", 63, 63),
    ("recover-upgrade", "switch-completed", 62, 63), ("recover-upgrade", "switch-completed", 63, 62),
])
def test_recovery_requires_new_backup_of_the_actual_version(kits, action, status, before, after):
    launch = runpy.run_path(str(kits[1] / "maintain.py"))
    result = dict(status=status, next_steps=["start"])
    launch["verify_result"](action, result, before, after)
    stop, backup, resume = result["next_steps"]
    assert "중지" in stop and "성공한 뒤에만" in resume and f".{after}" in backup
    assert ("classroom.py prepare" if after == 62 else "classroom.py backup") in backup
    assert result["installed_version"] == f"R10.49.{after}"


@pytest.mark.parametrize("edition,other", [("standard", "google"), ("google", "standard")])
def test_only_exact_edition_and_intact_backup_reader_can_switch(kits, tmp_path, monkeypatch, edition, other):
    old, new = kits
    launch, _, policy = _load(new, monkeypatch)
    previous = runpy.run_path(str(old / "maintain.py"))
    assert PORTAL_63.release.previous is receipt_release
    assert ROLLBACK_RECIPES[62] == ROLLBACK_RECIPES[61]
    assert set(policy.RELEASES.values()) == {(ed, v) for ed in (edition, other) for v in (62, 63)}
    guard = new / "scripts/deploy/upgrade_backup.py"
    assert launch["TOOLS"][guard.name] == runpy.run_path(str(new / "classroom.py"))["CHECKER_DIGEST"]
    assert launch["TOOLS"][guard.name] == sha256(guard.read_bytes()).hexdigest()
    verify = runpy.run_path(str(guard))["verify_ide_history"]

    def stage(tool, kit, ed, version):
        folder = tmp_path.resolve() / f"{ed}-{version}"
        folder.mkdir()
        _, path, number = tool["stage"](kit, ed, folder)
        assert number == version
        return path

    before = stage(previous, old, edition, 62)
    foreign = stage(previous, old, other, 62)
    after = stage(launch, new, edition, 63)
    for origin, target, bad, action, number in (
        (before, after, (foreign, after), "upgrade", 62),
        (after, before, (after, foreign), "rollback", 63),
    ):
        with pytest.raises(ValueError, match="--backup"):
            launch["check_route"](number, 63, action, False)
        check = policy.check_compatibility
        assert not check(origin, target, action)["migration_required"]
        for left, right in (bad, (target, origin), (origin, origin)):
            with pytest.raises(ValueError):
                check(left, right, action)
        reader = origin / "src/autograde/deployment_backup.py"
        verify(VALID, reader)
        for name in VALID:
            with pytest.raises(ValueError, match="IDE 저장본"):
                verify({k: v for k, v in VALID.items() if k != name}, reader)
    changed = after / "src/autograde/platform_http.py"
    changed.write_bytes(changed.read_bytes() + b"\n")
    for origin, target, action in ((before, after, "upgrade-plan"), (after, before, "rollback-plan")):
        with pytest.raises(ValueError):
            policy.check_compatibility(origin, target, action)
