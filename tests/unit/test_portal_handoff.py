"""The operator directory must never contain arbitrary files from staging."""
from hashlib import sha256
import os
from pathlib import Path
import sys

import pytest

if sys.platform not in ("linux", "darwin"):
    pytest.skip("macOS and Ubuntu build hosts only", allow_module_level=True)

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import assemble_portal_delivery as handoff
finally:
    sys.path.pop(0)


def test_landing_links_and_pins():
    text = handoff.landing().decode()
    assert "<script" not in text and "https:" not in text and "{{" not in text
    for name in ("START.html", handoff.CHECK, handoff.UPDATE, "SHA256SUMS"):
        assert text.count(f'href="{name}"') == 1
    for name, pin in handoff.PINS.items():
        if name.endswith(".zip"):
            assert name in text and text.count(pin) == 1


def test_specified_files_only_and_no_overwrite(tmp_path, monkeypatch):
    src = tmp_path.resolve() / "install"
    src.mkdir()
    out = src.parent / "result"
    (src / "private.key").write_bytes(b"never include")
    inputs = {name: name.encode() for name in handoff.PINS}
    for name, data in inputs.items():
        (src / name).write_bytes(data)
    args = (src, src / handoff.UPDATE, src / handoff.CHECK, out)
    with pytest.raises(ValueError):
        handoff.assemble(*args)
    assert not out.exists()
    monkeypatch.setattr(handoff, "PINS", {k: sha256(v).hexdigest() for k, v in inputs.items()})
    (src / handoff.CHECK).unlink()
    (src / handoff.CHECK).symlink_to(src / "private.key")
    with pytest.raises(ValueError):
        handoff.assemble(*args)
    assert not out.exists()
    (src / handoff.CHECK).unlink()
    (src / handoff.CHECK).write_bytes(inputs[handoff.CHECK])
    handoff.assemble(*args)
    expected = {**inputs, "index.html": handoff.landing()}
    assert {p.name for p in out.iterdir()} == set(expected) | {"SHA256SUMS"}
    assert (out / "SHA256SUMS").read_text() == "".join(
        f"{sha256(value).hexdigest()}  {name}\n" for name, value in sorted(expected.items()))
    with pytest.raises(ValueError):
        handoff.assemble(*args)
    assert (out / "index.html").read_bytes() == handoff.landing()


def test_issued_operator_folder_contains_only_pinned_files(tmp_path):
    if not os.environ.get("AUTOGRADE_SOURCE_TEST_KITS"):
        pytest.skip("Provide the assembled R10.49.48 installation directory")
    src = Path(os.environ["AUTOGRADE_SOURCE_TEST_KITS"]).resolve() / ("Autograde-Portal-" + handoff.release.VERSION)
    out = tmp_path.resolve() / "copied"
    handoff.assemble(src, src / handoff.UPDATE, src / handoff.CHECK, out)
    assert {p.name for p in out.iterdir()} == {p.name for p in src.iterdir()}
    for path in out.iterdir():
        assert path.read_bytes() == (src / path.name).read_bytes()
