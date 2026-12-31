"""Independent checks on exactly what a classroom receives after updating."""
from base64 import b64encode
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import re
import sys
from zipfile import ZipFile

import pytest

if sys.platform not in ("darwin", "linux"):
    pytest.skip("POSIX build host required", allow_module_level=True)

from scripts import build_service_lab as lab


@pytest.fixture(scope="module")
def media():
    origin = os.environ.get("AUTOGRADE_SOURCE_TEST_KITS") or os.environ.get("AUTOGRADE_ASSISTED_MEDIA")
    path = Path(origin) if origin else lab.ROOT.parent / "output"
    if not origin and not (path / lab.ZIP).exists():
        pytest.skip("Supply the local school and maintenance media")
    return path.resolve(strict=True)


@pytest.fixture(scope="module")
def packet(media):
    proof = json.loads((lab.ROOT / "docs/testing/assets/grade227/kit.json").read_bytes())
    path = media / lab.ZIP
    assert lab.build(media, path, check=True) == proof
    assert proof["production_approved"] is proof["redistribution_approved"] is False
    assert proof["zip_bytes"] == path.stat().st_size
    body = path.read_bytes()
    assert sha256(body).hexdigest() == proof["zip_sha256"]
    return body


def test_exact_contents(packet):
    with ZipFile(BytesIO(packet)) as z:
        assert z.testzip() is None
        files = {p.filename: z.read(p) for p in z.infolist()}
        assert len(z.infolist()) == len(files) == 12
        assert all(p.external_attr >> 16 == 0o100600 for p in z.infolist())
    sums = files.pop("SHA256SUMS").decode()
    assert sums == "".join(f"{sha256(v).hexdigest()}  {k}\n" for k, v in sorted(files.items()))
    assert set(files) == {"README.txt", "lab/Lab.pyz", "lab/Seat.pyz", "lab/START.html", "lab/Review.html",
                          *("sbom/" + k + ".cdx.json" for k in lab.tools.BOM_PINS)}
    for name, digest in lab.PINS.items():
        assert sha256(files["lab/" + name]).hexdigest() == digest
    for key, digest in lab.tools.BOM_PINS.items():
        assert sha256(files["sbom/" + key + ".cdx.json"]).hexdigest() == digest


@pytest.mark.parametrize("name", ["START", "Review"])
def test_standalone_pages(packet, name):
    with ZipFile(BytesIO(packet)) as z:
        body = z.read("lab/" + name + ".html").decode()
    assert "default-src 'none'" in body and "base-uri 'none'" in body and "form-action 'none'" in body
    for tag in ("script", "style"):
        token, = re.findall("<" + tag + ">(.*?)</" + tag + ">", body, re.S)
        pin = b64encode(sha256(token.encode()).digest()).decode()
        assert tag + "-src 'sha256-" + pin + "'" in body
    assert not re.search(r'<(?:script|link|img|iframe)[^>]+(?:src|href)=', body, re.I)
    assert "localStorage" not in body and "sessionStorage" not in body
    for digest in lab.KITS.values():
        assert digest in body
    if name == "START":
        assert 'href="Review.html"' in body
        assert "autograde.service-review.v1" in body and "autograde.service-practice.v1" in body
        assert "autograde.classroom-review.v2" not in body
        assert "r.release===cfg.source" in body and "r.release === version" in body
        for pin in lab.MANIFESTS.values():
            assert pin[:16] in body


def test_publish_is_reproducible_and_never_replaces(media, packet, tmp_path):
    path = tmp_path.resolve() / lab.ZIP
    lab.build(media, path)
    assert path.read_bytes() == packet
    with pytest.raises(ValueError):
        lab.build(media, path)
    assert list(path.parent.iterdir()) == [path]
    path.write_bytes(packet[:-1] + bytes([packet[-1] ^ 1]))
    with pytest.raises(ValueError):
        lab.build(media, path, check=True)
    assert path.read_bytes() != packet


@pytest.mark.parametrize("change", ["folder", "link", "renamed"])
def test_refuse_destination(media, change, tmp_path):
    path = tmp_path.resolve() / lab.ZIP
    if change == "folder":
        path.mkdir()
    elif change == "link":
        path.symlink_to(tmp_path / "missing")
    else:
        path = path.with_name("other.zip")
    with pytest.raises((ValueError, OSError)):
        lab.build(media, path)
    assert not (tmp_path / "missing").exists()


def test_old_school_zip_must_be_intact(media, tmp_path):
    here = tmp_path.resolve()
    origin = media / lab.page.SOURCE_ZIP
    local = here / origin.name
    local.write_bytes(origin.read_bytes()[:-1])
    with pytest.raises(ValueError):
        lab.page.previous(here)


@pytest.mark.parametrize("target", ["Lab.pyz", "Seat.pyz", "Review.html"])
def test_different_tool_refused(media, tmp_path, monkeypatch, target):
    out = tmp_path.resolve() / lab.ZIP
    monkeypatch.setitem(lab.PINS, target, "0"*64)
    with pytest.raises(ValueError):
        lab.build(media, out)
    assert not out.exists()
