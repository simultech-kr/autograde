"""Constrain the .62 receipt release to the two .61 installations and reviewed files."""
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import runpy
import sys
from zipfile import ZipFile

import pytest

if sys.platform == "win32":
    pytest.skip("Institutional update tooling uses POSIX paths", allow_module_level=True)

from scripts import check_receipt_update as audit
from scripts.build_operations_update import PORTAL_62, ROLLBACK_RECIPES
from scripts.portal_update import ide_release, receipt_release
from test_account_update import _issued
from test_ide_update import VALID


@pytest.fixture(scope="module")
def kit(tmp_path_factory):
    dest = tmp_path_factory.mktemp("receipt-guard").resolve() / "update"
    PORTAL_62.install_tool(dest)
    guard = dest / "scripts/deploy/upgrade_backup.py"
    digest = sha256(guard.read_bytes()).hexdigest()
    launch = runpy.run_path(str(dest / "maintain.py"))
    assert launch["TOOLS"][guard.name] == runpy.run_path(str(dest / "classroom.py"))["CHECKER_DIGEST"] == digest
    checker = runpy.run_path(str(guard))
    assert "PREVIOUS_READER" not in checker
    return launch, checker


@pytest.mark.parametrize("action,status,before,after", [
    ("upgrade", "upgraded", 61, 62), ("rollback", "rolled-back", 62, 61),
    ("recover-upgrade", "previous-restored", 61, 61), ("recover-upgrade", "previous-restored", 62, 62),
    ("recover-upgrade", "switch-completed", 61, 62), ("recover-upgrade", "switch-completed", 62, 61),
])
def test_post_switch_verification_names_the_actual_release(kit, action, status, before, after):
    launch, _ = kit
    result = dict(status=status, next_steps=["start"])
    launch["verify_result"](action, result, before, after)
    stop, backup, resume = result["next_steps"]
    assert "중지" in stop and "성공한 뒤에만" in resume and f".{after}" in backup
    assert ("classroom.py prepare" if after == 61 else "classroom.py backup") in backup
    assert result["installed_version"] == f"R10.49.{after}"


@pytest.fixture(scope="module")
def readers(tmp_path_factory):
    root = tmp_path_factory.mktemp("issued-readers")
    result = {}
    for release in (ide_release.previous, ide_release, receipt_release):
        with ZipFile(BytesIO(_issued(release))) as zip_file:
            for ed in release.ARCHIVES:
                raw = zip_file.read(f"server/{ed}.tar.gz")
                assert sha256(raw).hexdigest() == release.ARCHIVES[ed]
                wheel = audit.base._read(raw, audit.first_party.WHEEL)
                assert sha256(wheel).hexdigest() == release.WHEEL
                with ZipFile(BytesIO(wheel)) as z:
                    target = root / (release.VERSION + ed)
                    target.write_bytes(z.read("autograde/deployment_backup.py"))
                    result[release.VERSION, ed] = target
    return result


@pytest.mark.parametrize("ed", ["standard", "google"])
def test_history_requirements_apply_in_both_directions_and_never_accept_old_reader(kit, readers, ed):
    verify = kit[1]["verify_ide_history"]
    for number in (61, 62):
        reader = readers[f"R10.49.{number}", ed]
        verify(VALID, reader)
        for name in VALID:
            with pytest.raises(ValueError, match="IDE 저장본"):
                verify({k: v for k, v in VALID.items() if k != name}, reader)
    with pytest.raises(ValueError, match="IDE 저장본"):
        verify(VALID, readers["R10.49.60", ed])


def test_rollback_keeps_exact_61_grade_contract_and_rejects_ambiguous_build(tmp_path):
    from autograde.fixed_stdio_grader import RECIPE
    assert ROLLBACK_RECIPES[61] == ROLLBACK_RECIPES[60] + (sha256(RECIPE).hexdigest(),)
    assert PORTAL_62.release.previous is ide_release
    assert len(set(receipt_release.PAYLOADS.values())) == 4
    with pytest.raises(ValueError):
        PORTAL_62.build_from_compact(tmp_path, tmp_path / "invalid.zip", target="ubuntu-amd64")
    assert not (tmp_path / "invalid.zip").exists()


@pytest.mark.parametrize("mode", ["missing", "extra", "unchanged", "unexpected"])
def test_comparison_fails_closed_on_different_component_set(mode):
    allowed = {"web/src/features/student/StudentPortal.tsx"}
    earlier = {name: "a" for name in allowed | {"uv.lock"}}
    latest = {**earlier, next(iter(allowed)): "b"}
    audit._changes(earlier, latest, allowed)
    if mode == "missing":
        del latest["uv.lock"]
    elif mode == "extra":
        latest["other"] = "x"
    elif mode == "unexpected":
        latest["uv.lock"] = "c"
    else:
        latest = earlier
    with pytest.raises(ValueError):
        audit._changes(earlier, latest, allowed)


def test_raw_update_must_be_identical_even_if_only_footer_was_changed(tmp_path):
    update = receipt_release.UPDATE
    path = tmp_path.resolve() / Path(update).stem / update
    path.parent.mkdir()
    path.write_bytes(_issued(receipt_release) + b"altered")
    with pytest.raises(ValueError):
        list(audit.base._archives(path.parent.parent, receipt_release))
