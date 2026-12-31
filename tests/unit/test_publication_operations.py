"""An Ubuntu operations package is tied to one reviewed installation, not its filename."""
from hashlib import sha256
from html import unescape
from io import BytesIO
import json
from pathlib import Path
import re
import runpy
import subprocess
import sys
from zipfile import ZipFile

import pytest

pytest.importorskip("pwd")
from scripts import build_publication_operations as kit
from scripts.ubuntu_boot import portal_boot


def test_issued_tools_agree_on_exact_release_and_login_policy(tmp_path):
    files = kit.tools()
    raw = files["portal_boot.py"]
    p = tmp_path / "portal_boot.py"
    p.write_bytes(raw)
    actual = runpy.run_path(str(p))
    assert actual["MANIFESTS"] == {pin: (kit.RELEASE, edition) for edition, pin in kit.MANIFESTS.items()}
    assert not set(actual["MANIFESTS"]) & portal_boot.MANIFESTS.keys()
    tool = tmp_path / kit.TOOL
    tool.write_bytes(files[kit.TOOL])
    with ZipFile(tool) as z:
        assert z.read("portal_boot.py") == raw
        check = tmp_path / "reboot_check.py"
        check.write_bytes(z.read("reboot_check.py"))
    embedded = runpy.run_path(str(check))
    assert embedded["MANIFESTS"] == actual["MANIFESTS"]
    assert embedded["PINS"][embedded["BOOT"]] == sha256(raw).hexdigest()
    assert embedded["PINS"][embedded["UNIT"]] == sha256(files[kit.SERVICE]).hexdigest()
    for executable, action in ((tool, "restored"), (p, "configure")):
        result = subprocess.run([sys.executable, "-ISB", executable, "--help"], capture_output=True, check=True)
        assert action.encode() in result.stdout


@pytest.mark.parametrize("mutate", ["missing", "duplicate", "different"])
def test_rebuilding_fails_if_original_policy_changed(mutate):
    raw = Path(portal_boot.__file__).read_bytes()
    if mutate == "missing":
        raw = raw.replace(b"MANIFESTS = {", b"MANIFESTS={")
    elif mutate == "duplicate":
        raw += raw
    else:
        raw = raw.replace(b"6e6e9655ee88", b"unapproved")
    with pytest.raises(ValueError):
        kit.restrict(raw)


def test_unreviewed_candidate_rejected_before_opening_portal_zip(tmp_path):
    with pytest.raises((ValueError, FileNotFoundError)):
        kit.reviewed(tmp_path)


def test_guides_preserve_all_original_shell_commands_and_refer_only_to_this_release():
    files = kit.guides()
    page = files["START.html"].decode()
    assert 'connect-src \'none\'' in page and "@" + "PINS@" not in page
    assert all(pin in page for pin in kit.ARCHIVES.values())
    assert not re.search("6e6e9655ee88|08ca712571a0|Autograde-Ubuntu-Boot|Autograde-Ubuntu-Transfer-2", page)
    assert {m for m in re.findall('href="#([^"]*)"', page)} <= set(re.findall('id="([^"]*)"', page))
    assert kit.KIT in page
    expected = []
    for name in ("BOOT.md", "BACKUP.md", "TRANSFER.md"):
        expected.extend(re.findall(r"```bash\n(.*?)\n```", files[name].decode(), re.S))
    blocks = [unescape(block) for block in re.findall('<pre tabindex="0"><code>(.*?)</code></pre>', page, re.S)]
    assert len(blocks) == 21 and expected == blocks
    for example in blocks:
        subprocess.run(["bash", "-n"], input=example, text=True, check=True)


def test_delivery_does_not_overwrite_or_accept_unexpected_bytes(tmp_path, monkeypatch):
    monkeypatch.setattr(kit, "reviewed", lambda path, *, release: {})
    target = tmp_path.resolve() / (kit.KIT + ".zip")
    pin = kit.publish(tmp_path, target, False)
    assert kit.publish(tmp_path, target, True) == pin
    with ZipFile(target) as archive:
        assert archive.testzip() is None
        files = kit.contents()
        assert set(archive.namelist()) == {kit.KIT + "/" + k for k in files}
        for row in files["SHA256SUMS"].decode().splitlines():
            digest, key = row.split("  ")
            assert sha256(archive.read(kit.KIT + "/" + key)).hexdigest() == digest
    with pytest.raises(ValueError):
        kit.publish(tmp_path, target, False)
    assert sha256(target.read_bytes()).hexdigest() == pin
    target.write_bytes(target.read_bytes() + b"x")
    with pytest.raises(ValueError):
        kit.publish(tmp_path, target, True)
    with pytest.raises(ValueError):
        kit.publish(tmp_path, tmp_path.resolve() / "transfer.zip", False)
