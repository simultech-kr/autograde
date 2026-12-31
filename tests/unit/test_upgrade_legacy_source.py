"""The first-use guard belongs to current releases, never a reissued older kit."""
from hashlib import sha256
from pathlib import Path

import pytest

from scripts import build_classroom_update, build_fast_update, classroom_maintenance
from scripts.classroom_update_legacy import checked_source


SWITCHER = 'scripts/deploy/upgrade_release.py'
SOURCE = Path(__file__).resolve().parents[2] / SWITCHER
ISSUED = '5cfdf36cea86de4412c2795166ebabac0fd3e9eef58ea33a850f430fd6efcb4d'


def test_only_the_approved_source_can_reconstruct_the_frozen_switcher(tmp_path):
    path = tmp_path.resolve() / SWITCHER
    path.parent.mkdir(parents=True)
    current = SOURCE.read_bytes()
    path.write_bytes(current)
    frozen = checked_source(path, ISSUED)
    assert sha256(frozen).hexdigest() == ISSUED
    assert path.read_bytes() == current != frozen
    with pytest.raises(ValueError):
        classroom_maintenance.checked(path, ISSUED)
    with pytest.raises(ValueError):
        checked_source(path, sha256(current).hexdigest())
    # Even text eliminated by the reverse patch must be covered by its input pin.
    path.write_bytes(current.replace(b'yield False', b'yield None'))
    with pytest.raises(ValueError):
        checked_source(path, ISSUED)
    path.write_bytes(frozen)
    assert checked_source(path, ISSUED) == frozen
    path.write_bytes(frozen + b'\n')
    with pytest.raises(ValueError):
        checked_source(path, ISSUED)


@pytest.mark.parametrize('version', [30, 31, 46])
def test_each_issued_builder_uses_the_same_verified_source(tmp_path, version):
    root = tmp_path.resolve() / 'kit'
    if version == 46:
        build_fast_update.install_tool(root)
    else:
        build_classroom_update.install_tool(root, target=version)
    text = (root / SWITCHER).read_bytes()
    assert b'with _maintenance(tool, root, profile):' in text
    assert b'from scripts.classroom_update_legacy' not in text
    if version == 30:
        assert sha256(text).hexdigest() == ISSUED
