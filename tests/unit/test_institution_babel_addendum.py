"""Offline linkage of Babel receipts to the actual npm member, not only its filename."""
from io import BytesIO
import json
from pathlib import Path
import sys
import tarfile
from zipfile import ZipFile

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import institution_babel_addendum as babel
finally:
    sys.path.pop(0)


FILES = {"package.json": b'{"name":"babel-packages"}', "packages-bundle.js": b"throw Error('do not execute')"}
OUTPUTS = {name: babel.digest(data) for name, data in FILES.items()}


def _tar(entries):
    raw = BytesIO()
    with tarfile.open(fileobj=raw, mode="w:gz") as archive:
        for name, data in entries:
            item = tarfile.TarInfo(babel.PREFIX + name)
            if data is None:
                item.type = tarfile.SYMTYPE
                item.linkname = "/tmp/untrusted"
            else:
                item.size = len(data)
            archive.addfile(item, None if data is None else BytesIO(data))
    return raw.getvalue()


def _zip(path, tar):
    path.parent.mkdir(parents=True, exist_ok=True)
    with ZipFile(path, "w") as archive:
        archive.writestr(babel.TARBALL, tar)
        archive.writestr("unrelated", b"do-not-copy")
    return babel.digest(path.read_bytes())


@pytest.mark.parametrize("entries", [
    [("package.json", FILES["package.json"])],
    [("package.json", b"changed"), ("packages-bundle.js", FILES["packages-bundle.js"])],
    [*FILES.items(), ("packages-bundle.js", FILES["packages-bundle.js"])],
    [*FILES.items(), ("other.js", b"other")],
    [("package.json", FILES["package.json"]), ("packages-bundle.js", None)],
])
def test_even_recognized_archive_needs_both_exact_regular_files(tmp_path, monkeypatch, entries):
    raw = _tar(entries)
    archive = tmp_path / "platform.zip"
    pin = _zip(archive, raw)
    monkeypatch.setattr(babel, "NEXT_SHA256", babel.digest(raw))
    with pytest.raises(ValueError, match="Babel"):
        babel._match(archive, pin, OUTPUTS)


def test_hash_checks_precede_tgz_parsing(tmp_path):
    archive = tmp_path / "platform.zip"
    pin = _zip(archive, b"not a tarball")
    with pytest.raises(ValueError, match="ZIP"):
        babel._match(archive, "0" * 64, OUTPUTS)
    with pytest.raises(ValueError, match="npm"):
        babel._match(archive, pin, OUTPUTS)


def test_collect_requires_four_installations_and_provides_only_verified_inputs(tmp_path, monkeypatch):
    raw = _tar(FILES.items())
    monkeypatch.setattr(babel, "NEXT_SHA256", babel.digest(raw))
    versions = {ed + "/" + os + ".zip" for ed in ("standard", "google") for os in ("macos-arm64", "ubuntu-amd64")}
    assert set(babel.ARCHIVES) == versions
    deps, root = tmp_path / "deps", tmp_path / "inputs"
    root.mkdir()
    archives = {name: _zip(deps / name, raw) for name in versions}
    monkeypatch.setattr(babel, "ARCHIVES", archives)
    text = b"test notice"
    pin = babel.digest(text)
    (root / (pin + ".txt")).write_bytes(text)
    meta = json.dumps(dict(name="babel-packages", host="next@16.4.6", outputs=OUTPUTS,
                           packages=[{"notice": {"sha256": pin}}] * 2)).encode()
    (root / babel.inputs.FILE).write_bytes(meta)
    # Exercise the adapter around the separately pinned 129-input receipt.
    monkeypatch.setattr(babel.inputs, "verify", lambda folder: {"packages": 2})
    monkeypatch.setattr(babel.inputs, "REVIEW", babel.digest(meta))
    summary, files = babel.collect(root, deps)
    assert summary["dependency_archives"] == archives
    assert summary["version"] is None and summary["review_required"]
    assert not summary["production_approved"] and not summary["license_review_complete"]
    assert set(files) == {"babel/README.md", "babel/babel-inputs.json", f"babel/{pin}.txt"}
    assert files[f"babel/{pin}.txt"] == text
    for name in versions:
        current = deps / name
        saved = current.read_bytes()
        current.write_bytes(b"other platform")
        with pytest.raises(ValueError, match="ZIP"):
            babel.collect(root, deps)
        current.write_bytes(saved)
    (root / (pin + ".txt")).write_bytes(b"wrong notice")
    with pytest.raises(ValueError, match="고지 원문"):
        babel.collect(root, deps)


def test_unrecognized_input_receipt_is_rejected_before_dependency_inspection(tmp_path):
    (tmp_path / babel.inputs.FILE).write_text("{}")
    with pytest.raises(ValueError, match="Babel"):
        babel.collect(tmp_path, tmp_path / "missing")
