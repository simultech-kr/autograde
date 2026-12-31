"""Check the release reader independently of synthetic switch mocks."""
from hashlib import sha256
from io import BytesIO
import runpy
import sys
import tarfile
from zipfile import ZipFile

import pytest

if sys.platform == "win32":
    pytest.skip("The institution server runs on POSIX", allow_module_level=True)

from test_account_update import _issued
from scripts.build_operations_update import PORTAL_61
from scripts.portal_update import ide_guide, ide_release


def test_rehearsal_guide_distinguishes_the_two_reader_versions(tmp_path):
    for name in ("README.md", "START.html", "handoff.html"):
        text = ide_guide.render(name)
        assert "R10.49.60 → R10.49.61" in text and text.count(ide_guide.MENU) == 1
        if name == "handoff.html":
            assert "maintain.py" not in text and ide_guide.PROBE not in text and ide_guide.LIMITS not in text
        else:
            assert text.count(ide_guide.LIMITS) == 1
            assert ide_guide.PROBE in text and "초안도 .60 복귀" in text
            assert "내부 시험용" in text and ".60의 복원 점검" in text
    # The install kit is now available. Keep the original updater bytes
    # and reject an absent, partial or unreviewed compact index.
    (tmp_path / "SHA256SUMS").write_text("unknown")
    with pytest.raises(ValueError):
        PORTAL_61.build_from_compact(tmp_path, tmp_path / "no.zip", target="macos-arm64")
    assert not (tmp_path / "no.zip").exists()


@pytest.fixture(scope="module")
def readers(tmp_path_factory):
    folder = tmp_path_factory.mktemp("ide-readers").resolve()
    kit = folder / "kit"
    PORTAL_61.install_tool(kit)
    path = kit / "scripts/deploy/upgrade_backup.py"
    digest = sha256(path.read_bytes()).hexdigest()
    assert runpy.run_path(str(kit / "classroom.py"))["CHECKER_DIGEST"] == digest
    assert runpy.run_path(str(kit / "maintain.py"))["TOOLS"][path.name] == digest
    checker = runpy.run_path(str(path))
    for release, name in ((ide_release.previous, "PREVIOUS_READER"), (ide_release, "CURRENT_READER")):
        with ZipFile(BytesIO(_issued(release))) as z:
            for edition in release.ARCHIVES:
                data = z.read(f"server/{edition}.tar.gz")
                assert sha256(data).hexdigest() == release.ARCHIVES[edition]
                with tarfile.open(fileobj=BytesIO(data), mode="r:gz") as t:
                    wheel, = (entry for entry in t if entry.name.endswith(".whl"))
                    package = t.extractfile(wheel).read()
                assert sha256(package).hexdigest() == release.WHEEL
                with ZipFile(BytesIO(package)) as bundle:
                    reader = bundle.read("autograde/deployment_backup.py")
                assert sha256(reader).hexdigest() == checker[name]
                target = folder / (name + edition)
                target.write_bytes(reader)
                checker["verify_ide_history"]({} if name == "PREVIOUS_READER" else VALID, target)
    return checker["verify_ide_history"], folder / "CURRENT_READERstandard"


VALID = dict(learning_checkpoints=3, checkpoint_history_compared=True,
             ide_extension_releases=2, ide_extensions_published=1, extension_history_compared=True)


@pytest.mark.parametrize("action,status,before,after,backup", [
    ("upgrade", "upgraded", 60, 61, "backup"),
    ("rollback", "rolled-back", 61, 60, "prepare"),
    ("recover-upgrade", "previous-restored", 60, 60, "prepare"),
    ("recover-upgrade", "switch-completed", 60, 61, "backup"),
    ("recover-upgrade", "switch-completed", 61, 60, "prepare"),
])
def test_post_switch_steps_require_backup_before_start(tmp_path, action, status, before, after, backup):
    kit = tmp_path.resolve() / "kit"
    PORTAL_61.install_tool(kit)
    route = runpy.run_path(str(kit / "maintain.py"))["verify_result"]
    result = dict(status=status, next_steps=["start", "check"])
    route(action, result, before, after)
    stopped, save, resume = result["next_steps"]
    assert "중지" in stopped and f"classroom.py {backup}" in save
    assert ("prepared" in save) == (after == 60)
    assert "성공한 뒤에만" in resume


@pytest.mark.parametrize("field", VALID)
def test_current_reader_demands_full_confirmation_even_on_zero_counts(readers, field):
    check, path = readers
    values = dict.fromkeys(VALID, 0)
    values.update(checkpoint_history_compared=True, extension_history_compared=True)
    check(values, path)
    values.pop(field)
    with pytest.raises(ValueError, match="IDE 저장본"):
        check(values, path)


@pytest.mark.parametrize("field,bad", [
    ("learning_checkpoints", False), ("ide_extension_releases", -1),
    ("ide_extensions_published", 3), ("learning_checkpoints", 2**53),
    ("checkpoint_history_compared", 1), ("extension_history_compared", False),
])
def test_unconfirmed_ide_history_cannot_become_a_receipt(readers, field, bad):
    check, path = readers
    with pytest.raises(ValueError, match="IDE 저장본"):
        check({**VALID, field: bad}, path)


def test_unknown_reader_cannot_claim_either_version(tmp_path, readers):
    check, reader = readers
    unknown = tmp_path / "unreviewed.py"
    unknown.write_bytes(reader.read_bytes() + b"\n")
    for checks in ({}, VALID):
        with pytest.raises(ValueError, match="IDE 저장본"):
            check(checks, unknown)
