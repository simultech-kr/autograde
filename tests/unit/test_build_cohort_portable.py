"""The portable rehearsal keeps the reviewed lesson and all third-party notices."""
from hashlib import sha256
from pathlib import Path
import sys
from zipfile import ZipFile

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import build_cohort_portable as kit
finally:
    sys.path.pop(0)


def fixture_zip(folder, monkeypatch, *, invalid_sums=False):
    base = folder / "base.zip"
    guide = folder / "example.html"
    guide.write_bytes(b"<nav>seven teaching cases</nav>")
    original = {
        kit.START: b'    <section aria-labelledby="tour-title">original</section>',
        kit.README: "\ufeffR10.49.22-r2\r\n수업 운영을 보여 줄 때\r\n".encode(),
        "practice.html": b"<html>offline Python</html>",
        "Browser-Notices.zip": kit.packet({"NOTICE": b"original notices"}),
    }
    manifest = kit._manifest(original)
    base.write_bytes(kit.packet({**original, kit.SUMS: b"invalid" if invalid_sums else manifest}))
    monkeypatch.setattr(kit, "BASE", sha256(base.read_bytes()).hexdigest())
    monkeypatch.setattr(kit, "FEEDBACK", sha256(guide.read_bytes()).hexdigest())
    return base, guide, folder / kit.NAME


def test_new_guide_card_manifest_and_unchanged_assets(tmp_path, monkeypatch):
    base, guide, target = fixture_zip(tmp_path, monkeypatch)
    digest = kit.build(base, guide, target)
    assert digest == sha256(target.read_bytes()).hexdigest() == kit.build(base, guide, target, check=True)
    assert target.read_bytes() == kit.assemble(base, guide)
    with ZipFile(target) as generated, ZipFile(base) as original:
        assert set(generated.namelist()) == set(original.namelist()) | {kit.GUIDE}
        for name in ("Browser-Notices.zip", "practice.html"):
            assert generated.read(name) == original.read(name)
        assert generated.read(kit.GUIDE) == guide.read_bytes()
        start = generated.read(kit.START).decode()
        assert start.count('href="feedback.html"') == 1 and "original" in start
        readme = generated.read(kit.README).decode()
        assert readme.startswith("\ufeffR10.49.24\r\n") and "사진 7장" in readme
        expected = "".join(f"{sha256(generated.read(name)).hexdigest()}  {name}\n"
                           for name in sorted(generated.namelist()) if name != kit.SUMS)
        assert generated.read(kit.SUMS).decode() == expected


@pytest.mark.parametrize("index", [0, 1])
def test_modified_lesson_or_guide_rejected_before_writing(tmp_path, monkeypatch, index):
    inputs = fixture_zip(tmp_path, monkeypatch)
    inputs[index].write_bytes(b"changed")
    with pytest.raises(ValueError, match="일치하지 않습니다"):
        kit.build(*inputs)
    assert not inputs[-1].exists()


def test_rejects_incorrect_inner_manifest(tmp_path, monkeypatch):
    inputs = fixture_zip(tmp_path, monkeypatch, invalid_sums=True)
    with pytest.raises(ValueError, match="파일 목록"):
        kit.build(*inputs)
    assert not inputs[-1].exists()


def test_check_and_build_refuse_to_replace_existing_files(tmp_path, monkeypatch):
    base, guide, target = fixture_zip(tmp_path, monkeypatch)
    target.write_bytes(b"other release")
    with pytest.raises(FileExistsError):
        kit.build(base, guide, target)
    with pytest.raises(ValueError, match="일치하지 않습니다"):
        kit.build(base, guide, target, check=True)
    with pytest.raises(ValueError, match="파일명"):
        kit.build(base, guide, base)
    assert target.read_bytes() == b"other release"
    assert sha256(base.read_bytes()).hexdigest() == kit.BASE
