"""Check a first-install classroom kit against its actual school shipment inputs."""
from base64 import b64encode
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import sys
from zipfile import ZipFile

import pytest

if sys.platform not in ("darwin", "linux"):
    pytest.skip("School delivery needs a POSIX build host", allow_module_level=True)

from scripts import build_service_school_lab as lab

SOURCES = (lab.intake.ZIP, lab.SCHOOL, lab.field.page.SOURCE_ZIP)
RECEIVER = "tool/School-Intake.pyz"
CONTENTS = {RECEIVER, "tool/START.html", "tool/SHA256SUMS",
            "tool/lab/START.html", "tool/lab/Lab.pyz", "tool/lab/Seat.pyz"}


@pytest.fixture(scope="module")
def media():
    origin = os.getenv("AUTOGRADE_SOURCE_TEST_KITS") or os.getenv("AUTOGRADE_ASSISTED_MEDIA")
    path = Path(origin or lab.ROOT.parent / "output")
    if not origin and not (path / lab.ZIP).exists():
        pytest.skip("Supply the reviewed school lab medium")
    return path.resolve(strict=True)


@pytest.fixture
def copies(tmp_path, media):
    folder = tmp_path.resolve() / "media"
    folder.mkdir(mode=0o700)
    for name in SOURCES:
        (folder / name).write_bytes((media / name).read_bytes())
    return folder


def test_reproduces_record_from_three_archives_without_installers(copies, media):
    out = copies / lab.ZIP
    result = lab.build(copies, out)
    assert result == lab.build(copies, out, check=True) == lab.build(media, media / lab.ZIP, check=True)
    assert result == json.loads((lab.ROOT / "docs/testing/assets/grade230/kit.json").read_bytes())
    assert out.read_bytes() == (media / lab.ZIP).read_bytes()
    assert result["zip_sha256"] == sha256(out.read_bytes()).hexdigest()
    assert result["zip_bytes"] == out.stat().st_size
    assert result["release"] == "81c570880dc0" and result["ok"] and result["orders_created"] == 0
    for name in ("includes_ledger", "includes_order", "production_approved", "redistribution_approved"):
        assert result[name] is False
    assert {p.name for p in copies.iterdir()} == {*SOURCES, lab.ZIP}


def test_exact_shipment_files_and_checksums(media):
    record = json.loads((lab.ROOT / "docs/testing/assets/grade229/school.json").read_bytes())
    with ZipFile(media / lab.ZIP) as app:
        assert app.testzip() is None
        assert app.namelist() == sorted(CONTENTS)
        assert all(entry.external_attr >> 16 == 0o100600 for entry in app.infolist())
        data = {key: app.read(key) for key in CONTENTS}
    checksums = data.pop("tool/SHA256SUMS")
    assert checksums == "".join(f"{sha256(body).hexdigest()}  {key[5:]}\n"
                               for key, body in sorted(data.items())).encode()
    with ZipFile(media / lab.intake.ZIP) as source:
        assert data[RECEIVER] == source.read(RECEIVER)
        assert sha256(data[RECEIVER]).hexdigest() == lab.intake.PIN == record["tool_sha256"]
        guide = data["tool/START.html"]
        assert guide.replace(lab.STEP.encode(), b"") == source.read("tool/START.html")
        assert guide.count(b'href="lab/START.html"') == 1
        assert lab.intake.PIN.encode() in guide
    with ZipFile(media / lab.SCHOOL) as school:
        for name in ("Lab.pyz", "Seat.pyz"):
            raw = data["tool/lab/" + name]
            assert raw == school.read(lab.intake.school.FOLDER + "/" + name)
            assert sha256(raw).hexdigest() == record["profile"]["entries"][name] == lab.PINS[name]


def test_pages_are_offline_and_tied_to_this_first_install(media):
    with ZipFile(media / lab.ZIP) as app:
        for name in ("tool/START.html", "tool/lab/START.html"):
            page = app.read(name).decode()
            assert lab.RELEASE in page and lab.intake.PREVIOUS not in page
            assert "default-src 'none'" in page and "base-uri 'none'" in page and "form-action 'none'" in page
            assert "localStorage" not in page and "sessionStorage" not in page
            assert not re.search(r'<(?:script|link|img|iframe)[^>]+(?:src|href)=', page, re.I)
            for tag in (("style", "script") if "lab/" in name else ("style",)):
                text, = re.findall(f"<{tag}>(.*?)</{tag}>", page, re.S)
                pin = b64encode(sha256(text.encode()).digest()).decode()
                assert f"{tag}-src 'sha256-{pin}'" in page
    assert 'href="../START.html"' in page and "tool/lab/Seat.pyz" in page
    assert "verified/status.json" in page and "verified/classroom/receipt.json" in page
    assert "autograde.service-review.v1" not in page and "Review.html" not in page
    config = json.loads(re.search(r"^const cfg = (.*);$", page, re.M).group(1))
    assert config["manifests"] == {name: pin[:16] for name, pin in lab.MANIFESTS.items()}
    assert config["receiver"] == lab.intake.PIN
    assert config["lab"] == lab.PINS["Lab.pyz"] and config["seat"] == lab.PINS["Seat.pyz"]


@pytest.mark.parametrize("name", SOURCES)
@pytest.mark.parametrize("change", ("altered", "linked", "hardlinked"))
def test_rejects_changed_or_shared_inputs(copies, name, change):
    source = copies / name
    other = copies.parent / name
    if change == "altered":
        source.write_bytes(source.read_bytes() + b"changed")
    elif change == "linked":
        source.symlink_to(source.rename(other))
    else:
        os.link(source, other)
    with pytest.raises(ValueError):
        lab.build(copies, copies / lab.ZIP)
    assert not (copies / lab.ZIP).exists()


@pytest.mark.parametrize("name", ("Lab.pyz", "Seat.pyz", "School-Intake.pyz"))
def test_mismatched_executable_identity_never_publishes(copies, monkeypatch, name):
    if name == "School-Intake.pyz":
        monkeypatch.setattr(lab.intake, "PIN", lab.intake.previous.PIN)
    else:
        monkeypatch.setitem(lab.PINS, name, "0" * 64)
    with pytest.raises(ValueError):
        lab.build(copies, copies / lab.ZIP)
    assert not (copies / lab.ZIP).exists()


def test_exclusive_publish_and_read_only_check(copies):
    path = copies.parent / lab.ZIP
    with pytest.raises(FileNotFoundError):
        lab.build(copies, path, check=True)
    assert not path.exists()
    lab.build(copies, path)
    with pytest.raises(ValueError):
        lab.build(copies, path)
    changed = path.read_bytes() + b"changed"
    path.write_bytes(changed)
    with pytest.raises(ValueError):
        lab.build(copies, path, check=True)
    assert path.read_bytes() == changed


def test_refuses_output_aliases_and_other_names_inside_media(copies):
    link = copies / lab.ZIP
    missing = copies.parent / "missing"
    link.symlink_to(missing)
    for path in (link, copies / lab.intake.ZIP, copies / "another.zip"):
        for check in (True, False):
            with pytest.raises(ValueError):
                lab.build(copies, path, check=check)
    assert link.is_symlink() and not missing.exists() and not (copies / "another.zip").exists()
