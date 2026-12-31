"""The verifier must travel separately from any order, signature or grading runtime."""
from hashlib import sha256
from pathlib import Path
import sys
from zipfile import ZipFile

import pytest
if sys.platform not in ("darwin", "linux"):
    pytest.skip("Institutional packages use POSIX file operations", allow_module_level=True)
from scripts.school_dispatch import package as portable


@pytest.fixture
def tools(tmp_path, monkeypatch):
    media = tmp_path.resolve() / "media"
    folder = media / portable.kit.FOLDER
    folder.mkdir(parents=True)
    files = {"README.md": b"read", "School-Receive.pyz": b"trial"}
    sums = "".join(f"{sha256(raw).hexdigest()}  {n}\n" for n, raw in files.items()).encode()
    files["SHA256SUMS"] = sums
    for name, raw in files.items():
        (folder / name).write_bytes(raw)

    def checked(m, f, *, check):
        assert check and m == media and f == folder
        return dict(tool_sha256=sha256(b"trial").hexdigest(), sums_sha256=sha256(sums).hexdigest())

    monkeypatch.setattr(portable.kit, "tool", checked)
    return media, folder, tmp_path.resolve() / "tool.zip", files


def test_exactly_three_files_and_no_implicit_overwrite(tools):
    media, folder, out, files = tools
    (folder / "unrelated").write_bytes(b"not part of the receiver")
    record = portable.package(media, out)
    assert record == portable.package(media, out, check=True)
    assert record == portable.package(media, out.with_name("again.zip"))
    with ZipFile(out) as z:
        assert {name: z.read(name) for name in z.namelist()} == {"tool/" + k: v for k, v in files.items()}
    with pytest.raises(ValueError):
        portable.package(media, out)
    out.write_bytes(b"new content")
    with pytest.raises(ValueError):
        portable.package(media, out, check=True)
    assert out.read_bytes() == b"new content"


@pytest.mark.parametrize("key", ["README.md", "School-Receive.pyz", "SHA256SUMS"])
def test_changed_after_verification_or_link(tools, key):
    media, folder, out, _ = tools
    (folder / key).write_bytes(b"changed")
    with pytest.raises(ValueError):
        portable.package(media, out)
    assert not out.exists()
    (folder / key).rename(folder / "alias")
    (folder / key).symlink_to("alias")
    with pytest.raises(ValueError):
        portable.package(media, out)
    assert not out.exists()


def test_does_not_publish_into_media_or_follow_alias(tools):
    media, folder, out, _ = tools
    out.symlink_to(folder / "README.md")
    for dest in [out, folder / "something.zip", media / "unverified.zip", Path("relative.zip")]:
        with pytest.raises(ValueError):
            portable.package(media, dest)
    assert out.read_bytes() == b"read"


def test_receiver_can_publish_only_the_designated_sibling_in_media(tmp_path, monkeypatch):
    kit = portable.kit
    media = tmp_path.resolve() / "media"
    original = media / kit.school.FOLDER
    original.mkdir(parents=True)
    (original / "source").write_bytes(b"archived")
    monkeypatch.setattr(kit, "inputs", lambda _: (b"tool", {"graders": {}, "school": {"sha256": "0" * 64}}, b"", b""))
    for output in (media / "unrelated", original / "tool", original):
        with pytest.raises(ValueError):
            kit.tool(media, output)
    target = media / kit.FOLDER
    success = kit.tool(media, target)
    assert success["orders_created"] == 0
    assert kit.tool(media, target, check=True) == dict(success, action="verify")
    with pytest.raises(ValueError):
        kit.tool(media, target)
    assert (original / "source").read_bytes() == b"archived"
