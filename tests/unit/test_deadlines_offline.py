"""Keep current and archived offline kits usable side-by-side without sharing mutable release state."""
from base64 import b64encode
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import re
from zipfile import ZipFile

import pytest

if os.name != "posix":
    pytest.skip("Institution kits require POSIX descriptors", allow_module_level=True)

from scripts import build_deadlines_offline as kit, build_deadlines_order as order
from scripts import build_offline_order as archived


def receipt(name):
    return json.loads(order.PROFILES.with_name("offline-" + name + ".json").read_bytes())


def test_separate_verified_profiles():
    assert order.offline is not archived.offline
    assert order.intake is order.original.intake is order.offline.intake
    assert archived.intake.RELEASE == "3405e7cc80d5" and order.intake.RELEASE == kit.VERSION == "3d1ca87cd4ba"
    assert kit._engine.history is kit.history and kit.prior.history is not kit.history
    assert kit.prior.history.VERSION == archived.intake.RELEASE
    assert order.intake.COUNTS == {"standard": 503, "google": 504}
    assert archived.intake.COUNTS == {"standard": 501, "google": 502}
    assert set(order.profiles()) == set(archived.profiles())
    assert all(order.profiles()[key]["sha256"] != row["sha256"] for key, row in archived.profiles().items())


@pytest.mark.parametrize("edition", ["standard", "google"])
@pytest.mark.parametrize("target", ["ubuntu-amd64", "ubuntu-arm64", "macos-arm64"])
def test_locked_guide_binds_single_kit_and_valid_script_csp(edition, target):
    page = order.guide(edition, target)
    key = edition + "-" + target
    record = order.profiles()[key]
    assert order.digest(page) == receipt("guide")["guide_sha256"][key]
    assert kit.VERSION.encode() in page and archived.intake.RELEASE.encode() not in page
    for field, choice in (("edition", edition), ("target", target)):
        assert f'<select id="{field}" disabled><option value="{choice}" selected>'.encode() in page
    script, = re.findall(rb"<script>(.*?)</script>", page, re.S)
    assert b"script-src 'sha256-" + b64encode(sha256(script).digest()) + b"'" in page
    data, = re.findall(rb"^const records = (.*);$", script, re.M)
    assert json.loads(data) == {key: [record["sha256"], record["bytes"]]}
    assert b"build-check" in page and b"restore_pending=true" in page
    assert order.offline.names(edition, target) == archived.offline.names(edition, target)


@pytest.mark.parametrize("edition,target", [("java", "ubuntu-amd64"), ("google", "windows-x64")])
def test_unknown_request_generates_no_output(edition, target, tmp_path):
    root = tmp_path.resolve()
    with pytest.raises(ValueError):
        order.guide(edition, target)
    with pytest.raises(ValueError):
        kit.build(root, edition, target, root.parent / "ignored.pyz")
    assert list(root.iterdir()) == []


def test_reject_modified_runtime_and_profile_receipts(tmp_path, monkeypatch):
    source = kit._source(kit.RUNTIME, 128 << 10)
    assert kit.VERSION.encode() in source and b"500 +" not in source
    assert b"""'standard': 502, 'google': 503""" in source
    assert archived.intake.RELEASE.encode() in kit.RUNTIME.read_bytes()
    raw = tmp_path.resolve() / "tampered"
    raw.write_bytes(kit.RUNTIME.read_bytes() + b" ")
    monkeypatch.setattr(kit, "RUNTIME", raw)
    with pytest.raises(ValueError):
        kit._source(raw, 128 << 10)
    raw.write_bytes(order.PROFILES.read_bytes() + b" ")
    monkeypatch.setattr(order, "PROFILES", raw)
    with pytest.raises(ValueError):
        order.guide("standard", "macos-arm64")


def test_existing_or_media_destinations_untouched(tmp_path):
    root = tmp_path.resolve()
    original = root / "media"
    original.mkdir()
    taken = root / "keep.pyz"
    taken.write_bytes(b"saved")
    for path in (taken, original / "new.pyz", root / "invalid.zip"):
        with pytest.raises(ValueError, match=kit.LOCATION):
            kit.build(original, "google", "ubuntu-amd64", path)
    assert not list(original.iterdir()) and taken.read_bytes() == b"saved"


def test_handoff_reproduces_both_catalogs_and_rejects_wrong_generation(tmp_path):
    location = os.environ.get("AUTOGRADE_ASSISTED_MEDIA") or os.environ.get("AUTOGRADE_SOURCE_TEST_KITS")
    media = (Path(location) if location else order.ROOT.parent / "output").resolve()
    if not location and not (media / order.original.FOLDER / "delivery.json").is_file():
        pytest.skip("Supply the two existing reviewed installers and intake media.")
    base = (media / order.original.FOLDER / "delivery.json").read_bytes()
    extra = order.catalog(base)
    assert order.digest(extra) == order.CATALOG
    with pytest.raises(ValueError):
        archived.catalog(base)
    with pytest.raises(ValueError):
        order.catalog(base + b" ")
    rows = {row["name"]: row for row in json.loads(extra)["artifacts"]}
    assert len(rows) == 13 and rows["delivery.json"]["sha256"] == order.original.CATALOG
    for row in order.profiles().values():
        args = (row["edition"], row["target"])
        pack, page = order.offline.names(*args)
        assert rows[pack]["sha256"] == row["sha256"] and rows[pack]["size"] == row["bytes"]
        assert rows[page]["sha256"] == order.digest(order.guide(*args))
    files = order.handout(media)
    assert files["offline.json"] == extra
    with ZipFile(BytesIO(files[order.TOOL])) as tool:
        assert tool.read("intake.py") == order.original._receiver()
        assert repr(extra).encode() in tool.read("__main__.py")
    out = tmp_path.resolve() / order.FOLDER
    assert order.publish(media, out) == receipt("intake")
    assert order.publish(media, out, verify=True) == dict(receipt("intake"), action="verify")
    (out / order.TOOL).write_bytes(b"changed")
    with pytest.raises(ValueError):
        order.publish(media, out, verify=True)
    assert (out / order.TOOL).read_bytes() == b"changed"
