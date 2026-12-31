"""Exercise installed RECORD rewrites using synthetic native-file stand-ins."""
from base64 import urlsafe_b64encode
from hashlib import sha256
import json
import os
from pathlib import Path
import sys

import pytest

if sys.version_info < (3, 11):
    pytest.skip("The signing workflow uses hashlib.file_digest", allow_module_level=True)

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import bicycle_mac_records as records
finally:
    sys.path.pop(0)


def line(path, body):
    encoded = urlsafe_b64encode(sha256(body).digest()).decode().rstrip("=")
    return f"{path},sha256={encoded},{len(body)}\n".encode()


@pytest.fixture
def app(tmp_path, monkeypatch):
    root = tmp_path.resolve() / "수업 검증" / "Autograde Python.app"
    packages = root / records.PACKAGES
    reviewed = {}
    for package, (name, *_) in records._PINS.items():
        info = f"{package}.dist-info"
        native = packages / name
        license_file = packages / info / "LICENSE"
        native.parent.mkdir(parents=True, exist_ok=True)
        license_file.parent.mkdir(parents=True)
        native.write_bytes(b"raw")
        license_file.write_bytes(b"paper")
        source = line(name, b"raw")
        other = line(f"{info}/LICENSE", b"paper") + f"{info}/RECORD,,\n".encode()
        (packages / info / "RECORD").write_bytes(source + other)
        reviewed[package] = (
            name, sha256(source + other).hexdigest(), sha256(f"{name},,\n".encode() + other).hexdigest(),
        )
    monkeypatch.setattr(records, "_PINS", reviewed)
    return root


def test_hashes_and_sizes_of_four_changed_files_are_replaced_once(app):
    assert len(records.RECORDS) == 4
    records.verify(app)
    original = {path: (app / path).read_bytes() for path in records.RECORDS}
    for name, *_ in records._PINS.values():
        (app / records.PACKAGES / name).write_bytes(b"updated")
    with pytest.raises(ValueError, match="RECORD"):
        records.verify(app)
    records.refresh(app)
    records.verify(app)
    for path, (name, *_) in zip(records.RECORDS, records._PINS.values()):
        assert (app / path).read_bytes() == original[path].replace(line(name, b"raw"), line(name, b"updated"))
    with pytest.raises(ValueError, match="원본"):
        records.refresh(app)
    records.verify(app)


@pytest.mark.parametrize("change", [
    lambda rows: rows[1:] + rows[:1],
    lambda rows: rows + [rows[0]],
    lambda rows: rows[1:],
    lambda rows: rows[:-1],
    lambda rows: [rows[0], b"../outside,,\n", rows[-1]],
    lambda rows: [row.replace(b"\n", b"\r\n") for row in rows],
    lambda rows: [rows[0].replace(b",3\n", b",03\n"), *rows[1:]],
])
def test_no_record_repair_for_unreviewed_inputs(app, change):
    path = app / records.RECORDS[-1]
    path.write_bytes(b"".join(change(path.read_bytes().splitlines(keepends=True))))
    original = {name: (app / name).read_bytes() for name in records.RECORDS}
    with pytest.raises(ValueError, match="RECORD"):
        records.verify(app)
    with pytest.raises(ValueError, match="RECORD"):
        records.refresh(app)
    assert original == {name: (app / name).read_bytes() for name in records.RECORDS}


def test_presigned_earlier_files_not_rewritten_if_last_package_was_changed(app):
    first = app / records.RECORDS[0]
    old = first.read_bytes()
    (app / records.PACKAGES / next(iter(records._PINS.values()))[0]).write_bytes(b"resigned")
    (app / records.RECORDS[-1]).with_name("LICENSE").write_bytes(b"other")
    for action in (records.refresh, records.verify):
        with pytest.raises(ValueError, match="LICENSE"):
            action(app)
    assert first.read_bytes() == old


@pytest.mark.skipif(os.name != "posix", reason="Mac build uses POSIX links")
@pytest.mark.parametrize("kind", ["file", "folder", "hardlink", "root"])
def test_record_links_never_touch_source(app, kind):
    path = app / records.RECORDS[-1]
    outside = app.parent / "outside"
    if kind == "root":
        outside.symlink_to(app, target_is_directory=True)
        app = outside
    elif kind == "folder":
        path.parent.rename(outside)
        path.parent.symlink_to(outside, target_is_directory=True)
    elif kind == "file":
        path.rename(outside)
        path.symlink_to(outside)
    else:
        outside.hardlink_to(path)
    before = path.read_bytes()
    for action in (records.verify, records.refresh):
        with pytest.raises(ValueError, match="링크"):
            action(app)
    assert path.read_bytes() == before


def test_refresh_refuses_the_delivery_folder(app, monkeypatch):
    monkeypatch.setattr(records, "__file__", str(app.parent.parent / "autograde/scripts/check.py"))
    out = app.parent.parent / "output"
    app.parent.rename(out)
    with pytest.raises(ValueError, match="사본"):
        records.refresh(out / app.name)


def test_describe_measurements_come_from_files_without_private_paths(app):
    for name in ("Python/bin/python3", "Proxy/bin/nginx", "Proxy/libexec/nginx", "Proxy/lib/libssl.4.dylib",
                 "Proxy/lib/libpcre2-8.0.dylib", "Proxy/lib/libcrypto.4.dylib"):
        file = app / records.ENGINE / name
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(name.encode())
    data = records.describe(app)
    assert len(data) == 10 and str(app) not in json.dumps(data)
    for filename, entry in data.items():
        value = (app / filename).read_bytes()
        assert entry == {"size_bytes": len(value), "sha256": sha256(value).hexdigest()}
