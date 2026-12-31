"""Read-only supplier checks for the architecture-specific grading supplement."""
from hashlib import sha256
from io import BytesIO
import json
import os
import re
import sys
from zipfile import ZipFile

import pytest

if sys.platform not in ("darwin", "linux"):
    pytest.skip("Supplier intake requires POSIX", allow_module_level=True)

from scripts import school_grader as supplier
from test_history_delivery import media  # noqa: F401


PINS = {
    "arm64": ("e7729450bf44014ab6e8c39c92d76e8722d4b371f8dd36ac934fb83c91b7533c",
              "daf00073b259b261409a315c6ac4709b28bb7e553ddf090abc72dfb78e451758"),
    "amd64": ("f0ff008088daa3d853843b00949f448d7bab78904a957aa0c3603d344d9bef60",
              "dd35746b49fb0c98db29974472337e93802753ac514d7067aa0bbefc5dc9e7ec"),
}


@pytest.mark.parametrize("target,arch", [("macos-arm64", "arm64"), ("ubuntu-arm64", "arm64"),
                                         ("ubuntu-amd64", "amd64")])
def test_pinned_input_material_and_verbatim_notices_without_running_the_grader(media, target, arch):
    name = f"Autograde-Python-Grader-linux-{arch}.pyz"
    raw = media / supplier.GRADERS / arch / name
    extra = media / supplier.SUPPLEMENT
    before = [f.stat() for f in (raw, extra)]
    files = supplier.files(media, target)
    assert set(files) == {name, "grader-notices.txt"}
    image, text = files[name], files["grader-notices.txt"]
    assert sha256(image).hexdigest() == PINS[arch][0] == supplier.PINS[arch]
    assert sha256(text).hexdigest() == PINS[arch][1]
    assert [f.stat() for f in (raw, extra)] == before

    # Derive the two expected sets directly from the inputs, without using the
    # supplier's inventory functions. Compare the entire payload of every text.
    with ZipFile(BytesIO(image)) as runtime, ZipFile(extra) as source:
        info = json.loads(runtime.read("inventory.json"))
        vendor = json.loads(source.read("review.json"))
        assert info["arch"] == arch and info["os"] == "linux" and not info["missing_notices"]
        manifest = info["manifest_sha256"]
        ref = f"docker.io/library/autograde-kit-python-312-{manifest[:16]}@sha256:{manifest}"
        assert ref == supplier.IMAGES[arch]
        expected = {f"{name}!/{k}": runtime.read(k) for k in runtime.namelist() if k.startswith("notices/")}
        assert len(expected) == 124
        expected.update({f"{extra.name}!/{k}": source.read(k) for k in source.namelist() if k.startswith("notices/")})
        assert len(expected) == 145
    display = text.decode()
    for value in ("운영·재배포 미승인", vendor["source_url"], vendor["source_sha256"], info["upstream"], ref,
                  info["archive_sha256"], supplier.PINS[arch], supplier.review.pip.PIN):
        assert value in display
    for row in info["debian_packages"] + info["pip_vendored"]:
        assert f'{row["name"]} {row["version"]}' in display
    pattern = rb"\n\[(\d+)/145\] [^\n]+\n" + "출처  ".encode() + rb"(.+?)\n(\d+) bytes  SHA-256  ([a-f0-9]{64})\n\n"
    for index, match in enumerate(re.finditer(pattern, text), 1):
        number, path, length, digest = match.groups()
        original = expected.pop(path.decode())
        assert int(number) == index and int(length) == len(original)
        assert sha256(original).hexdigest().encode() == digest
        assert text[match.end():match.end() + int(length)] == original
    assert not expected


@pytest.mark.parametrize("target", ["arm64", "macos-amd64", "ubuntu-x86_64", "ubuntu-AMD64", "../ubuntu-arm64",
                                     "windows-amd64", "", None, []])
def test_unknown_target_rejected_before_reading_media(target, tmp_path, monkeypatch):
    monkeypatch.setattr(supplier, "_read", lambda *_: pytest.fail("unexpected media read"))
    with pytest.raises(ValueError, match="CPU"):
        supplier.files(tmp_path.resolve(), target)


@pytest.mark.parametrize("defect", ["pyz", "supplement", "missing", "symlink", "hardlink"])
def test_missing_mismatched_or_linked_input_rejected_before_inventory(defect, tmp_path, monkeypatch):
    root = tmp_path.resolve()
    name = "Autograde-Python-Grader-linux-arm64.pyz"
    image = root / supplier.GRADERS / "arm64" / name
    image.parent.mkdir(parents=True)
    image.write_bytes(b"stand-in")
    if defect != "pyz":
        monkeypatch.setitem(supplier.PINS, "arm64", sha256(image.read_bytes()).hexdigest())
    supplement = root / supplier.SUPPLEMENT
    supplement.parent.mkdir(parents=True)
    sample = root / "stand-in"
    sample.write_bytes(b"notice")
    if defect == "symlink":
        supplement.symlink_to(sample)
    elif defect == "hardlink":
        os.link(sample, supplement)
    elif defect not in ("pyz", "missing"):
        supplement.write_bytes(sample.read_bytes())
    if defect in ("symlink", "hardlink"):
        monkeypatch.setattr(supplier.review.pip, "PIN", sha256(sample.read_bytes()).hexdigest())
    monkeypatch.setattr(supplier.review, "collect", lambda *_a, **_k: pytest.fail("inventory started too early"))
    with pytest.raises(ValueError, match="채점기"):
        supplier.files(root, "macos-arm64")


def test_partial_or_cross_cpu_mapping_cannot_publish_a_notice_sheet():
    for rows, texts in (([], {}), ([dict(notices=["wrong"], evidence="other", group="grader-os")], {"wrong": b"x"}),
                        ([dict(notices=[], evidence=supplier.review.pip.PIN, group="grader-vendor")], {})):
        with pytest.raises(ValueError, match="채점기"):
            supplier._notices("example.pyz", "arm64", rows, texts)
