from hashlib import sha256
from zipfile import ZipFile

import pytest

from scripts import build_assisted_update as kit
from scripts.pack_assisted_update import pack


def test_only_the_checked_kit_is_sent_and_zip_is_reproducible(tmp_path):
    folder = tmp_path.resolve() / kit.FOLDER
    kit.build(folder)
    (folder.parent / "private.txt").write_bytes(b"not for delivery")
    digest, name = pack(folder)
    assert pack(folder, check=True) == (digest, name)
    archive = folder.parent / name
    assert sha256(archive.read_bytes()).hexdigest() == digest
    with ZipFile(archive) as z:
        assert len(z.infolist()) == 4 and z.testzip() is None
        assert {entry.filename: z.read(entry) for entry in z.infolist()} == {
            kit.FOLDER + "/" + key: value for key, value in kit.files().items()}
        assert all(entry.external_attr >> 16 == 0o100600 for entry in z.infolist())
    with pytest.raises(FileExistsError):
        pack(folder)
    archive.write_bytes(b"incomplete")
    with pytest.raises((OSError, ValueError)):
        pack(folder, check=True)
    assert archive.read_bytes() == b"incomplete"


def test_refuse_unknown_files_in_delivery_folder(tmp_path):
    folder = tmp_path.resolve() / kit.FOLDER
    kit.build(folder)
    (folder / "private.txt").write_bytes(b"private")
    with pytest.raises(ValueError):
        pack(folder)
    assert not folder.with_suffix(".zip").exists()
