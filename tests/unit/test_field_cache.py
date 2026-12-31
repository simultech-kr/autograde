"""Test CPU-specific Ubuntu package selection and private extraction with tiny media."""
from hashlib import sha256, sha512
from io import BytesIO
import os
from pathlib import Path
from stat import S_IMODE
from zipfile import ZipFile

import pytest

if os.name != "posix":
    pytest.skip("Ubuntu POSIX cache paths", allow_module_level=True)

from scripts.portal_installer import arm_cache, field_cache as cache


def _zip(files):
    stream = BytesIO()
    with ZipFile(stream, "w") as z:
        for name, body in files.items():
            z.writestr(name, body)
    return stream.getvalue()


def _save(base, name, data):
    target = base / name
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(data)
    return sha256(data).hexdigest()


@pytest.fixture
def media(tmp_path, monkeypatch):
    root = tmp_path.resolve()
    qa = {name: name.encode() for name in arm_cache.PINS if name.startswith("qa/")}
    wheels = _zip({"wheels/" + Path(k).name: v for k, v in qa.items()})
    room = "Autograde-Ubuntu-Field-R10.49.46"
    field = _zip({f"{room}/offline/google/ubuntu-arm64.zip": wheels})
    monkeypatch.setattr(arm_cache, "_FIELD", _save(root / room, room + ".zip", field))
    release = "Autograde-Server-R10.49.61"
    for arch in ("arm64", "amd64"):
        package = _zip({"wheels/native.whl": arch.encode(), "npm/scoped/sample.tgz": b"npm"})
        data = _zip({f"Autograde-Compact-google-ubuntu-{arch}.zip": _zip({"packages.zip": package})})
        pin = _save(root / release, f"{release}-google-ubuntu-{arch}.zip", data)
        monkeypatch.setitem(cache._SERVERS, arch, pin)
        files = {"packages.zip": package, **qa}
        monkeypatch.setitem(cache.PINS, arch, {k: sha256(v).hexdigest() for k, v in files.items()})
    return root


def test_pinned_inventories_are_separate_but_qa_is_portable():
    assert set(cache.PINS) == {"amd64", "arm64"}
    assert cache.PINS["arm64"] == arm_cache.PINS and cache.PINS["arm64"] is not arm_cache.PINS
    assert cache.PINS["amd64"].keys() == cache.PINS["arm64"].keys()
    assert [k for k in arm_cache.PINS if cache.PINS["amd64"][k] != arm_cache.PINS[k]] == ["packages.zip"]
    assert all(k.endswith("-py3-none-any.whl") for k in arm_cache.PINS if k.startswith("qa/"))


@pytest.mark.parametrize("arch,other", [("arm64", "amd64"), ("amd64", "arm64")])
def test_extracts_matching_architecture_only(media, arch, other):
    files = cache.payload(media, arch)
    dest = media / "cache"
    with pytest.raises(ValueError):
        cache.extract(files, dest, other)
    assert not dest.exists()
    cache.extract(files, dest, arch)
    assert (dest / "wheels/native.whl").read_bytes() == arch.encode()
    for name, raw in files.items():
        if name.startswith("qa/"):
            assert (dest / "wheels" / Path(name).name).read_bytes() == raw
    key = sha512(b"npm").hexdigest()
    assert (dest / "npm/_cacache/content-v2/sha512" / key[:2] / key[2:4] / key[4:]).read_bytes() == b"npm"
    for path in [dest, *dest.rglob("*")]:
        assert S_IMODE(path.stat().st_mode) == (0o700 if path.is_dir() else 0o600)
    with pytest.raises(FileExistsError):
        cache.extract(files, dest, arch)
    assert (dest / "wheels/native.whl").read_bytes() == arch.encode()


def test_invalid_cache_stops_before_creating_any_files(media):
    files = cache.payload(media, "amd64")
    qa = next(k for k in files if k.startswith("qa/"))
    dest = media / "new"
    for bad in ({}, {**files, "extra": b"x"}, {**files, qa: b"bad"},
                {**files, "packages.zip": bytearray(files["packages.zip"])},
                {**files, "packages.zip": _zip({"wheels/school_other.whl": b"bad"})}):
        with pytest.raises(ValueError):
            cache.extract(bad, dest, "amd64")
        assert not dest.exists()


@pytest.mark.parametrize("arch", ["aarch64", "x86_64", "../amd64", "", None, []])
def test_unsupported_cpu_rejected_before_media_access(tmp_path, arch):
    with pytest.raises(ValueError):
        cache.payload(tmp_path.resolve() / "absent", arch)


def test_rejects_changed_outer_package_and_links(media):
    item = next(media.glob("*Server*/*amd64.zip"))
    valid = item.read_bytes()
    item.write_bytes(valid + b"changed")
    with pytest.raises(ValueError):
        cache.payload(media, "amd64")
    item.write_bytes(valid)
    saved = item.rename(media / "original.zip")
    item.symlink_to(saved)
    with pytest.raises(ValueError):
        cache.payload(media, "amd64")
    files = cache.payload(media, "arm64")
    alias = media / "alias"
    alias.symlink_to(media)
    for path in (alias / "new", media / "..", Path("relative")):
        with pytest.raises(ValueError):
            cache.extract(files, path, "arm64")
    assert not (media / "new").exists()
