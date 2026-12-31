"""Offline checks for the internal Classroom delivery review."""
from hashlib import sha256
import json
import os
from pathlib import Path
import re

import pytest

from scripts import build_classroom_review as tool
from scripts.classroom55 import distribution_review as desk

pytestmark = pytest.mark.skipif(os.name != "posix", reason="POSIX review workstation")
ART = Path(__file__).resolve().parents[2] / "docs/testing/assets/classroom59"


def test_independent_release_identity():
    assert sha256((ART / "components.json").read_bytes()).hexdigest() == desk.CATALOG
    assert sha256((ART / "media.sha256").read_bytes()).hexdigest() == desk.LISTING


@pytest.mark.parametrize("field", ["release", "packages", "production_approved", "signed"])
def test_no_catalog_substitution(tmp_path, field, monkeypatch):
    data = json.loads((ART / "components.json").read_bytes())
    data[field] = True
    monkeypatch.setattr(desk.check, "examine", lambda *args: data)
    with pytest.raises(ValueError, match="발행 시점"):
        desk.collect(tmp_path, tmp_path / "absent")


def test_exported_payload_equals_offline_bytes_and_never_injects_html():
    value = {"title": "</script><b>문서</b>", "text": "line 1\r\nline 2"}
    data = {"review.json": desk.encoded(value)}
    page = tool.render(data).decode()
    assert value["title"] not in page
    body = re.search(r'<script type="application/json" id="data">(.*?)</script>', page, re.S)[1]
    assert json.loads(body)["review.json"].encode() == data["review.json"]
    assert "default-src 'none'" in page and "script-src 'sha256-" in page


@pytest.fixture
def bundle(tmp_path):
    root = tmp_path.resolve()
    media = root / "sources"
    (media / desk.DIRECTORY).mkdir(parents=True)
    dest = root / "review"
    files = {"notices/example.txt": b"notice", "review.json": b"{}", "START.html": b"internal"}
    files["SHA256SUMS"] = desk.kits.sums(files)
    tool.publish(media, dest, files)
    return media, dest, files


@pytest.mark.parametrize("change", ["rewrite", "missing", "alias", "hardlink", "additional", "extra_notice",
                                     "deceptive_listing", "html", "directory_link"])
def test_verify_against_rebuilt_bytes_not_user_supplied_manifest(bundle, change):
    media, dest, files = bundle
    notice = dest / "notices/example.txt"
    if change == "rewrite":
        notice.write_bytes(b"edited")
    elif change == "missing":
        notice.unlink()
    elif change == "alias":
        moved = media / "changed.txt"
        notice.rename(moved)
        notice.symlink_to(moved)
    elif change == "hardlink":
        os.link(notice, media / "second.txt")
    elif change == "additional":
        (dest / "approved.json").write_text("{}")
    elif change == "extra_notice":
        (dest / "notices/other.txt").write_bytes(b"new")
    elif change == "deceptive_listing":
        (dest / "review.json").write_bytes(b"[]")
        (dest / "SHA256SUMS").write_bytes(desk.kits.sums({**files, "review.json": b"[]"}))
    elif change == "directory_link":
        (dest / "notices").rename(media / "originals")
        (dest / "notices").symlink_to(media / "originals")
    else:
        (dest / "START.html").write_text("external")
    with pytest.raises((OSError, ValueError)):
        tool.verify(dest, files)


def test_no_overwrite_or_partial_results(bundle, monkeypatch):
    media, dest, files = bundle
    with pytest.raises(ValueError):
        tool.publish(media, dest, files)
    tool.verify(dest, files)
    def interrupted(*args):
        raise OSError("trial interrupted")
    monkeypatch.setattr(tool.receive, "_write", interrupted)
    with pytest.raises(OSError, match="interrupted"):
        tool.publish(media, dest.parent / "second", files)
    assert {p.name for p in dest.parent.iterdir()} == {"sources", "review"}


def test_refuse_target_inside_a_delivery_before_loading(tmp_path):
    media = tmp_path.resolve()
    folder = media / desk.DIRECTORY
    folder.mkdir()
    with pytest.raises(ValueError, match="원본 폴더 밖"):
        tool.build(media, media / "missing", folder / "report")
    assert not list(folder.iterdir())


def test_portable_zip_cannot_be_replaced_or_extended(bundle):
    from zipfile import ZipFile
    media, dest, files = bundle
    output = dest.parent / "review.zip"
    created = tool.portable(output, files, check=False)
    assert created == tool.portable(output, files, check=True)
    with ZipFile(output) as archive:
        assert archive.read("Autograde-Classroom-Review-R10.49.59/notices/example.txt") == b"notice"
    with pytest.raises(OSError):
        tool.portable(output, files, check=False)
    with output.open("ab") as stream:
        stream.write(b"unrelated")
    with pytest.raises(ValueError):
        tool.portable(output, files, check=True)


def test_real_delivery_maps_all_components_and_all_texts():
    if not os.environ.get("AUTOGRADE_SOURCE_TEST_KITS"):
        pytest.skip("Set AUTOGRADE_SOURCE_TEST_KITS to the original product media")
    media = Path(os.environ["AUTOGRADE_SOURCE_TEST_KITS"]).resolve()
    report, texts = desk.collect(media, media / "Autograde-Python-R10.49.17-components/sources/Autograde-Pip-Vendor-Review.zip")
    assert report["internal_only"] and all(report[k] is False for k in desk.APPROVALS)
    assert sorted(len(p["review_ids"]) for p in report["profiles"].values()) == [33, 33, 34, 34, 34, 35]
    assert set(report["server_review"]) == set().union(*(p["review_ids"] for p in report["profiles"].values()))
    files = tool.artifacts(report, texts)
    assert len(files) == 114 and len(texts) == 109
    assert sum(not v["version"] for v in report["server_review"].values()) == 8
    assert all(len(v["sha256"]) == 64 for v in report["server_review"].values())
    for pin, name in report["notice_paths"].items():
        assert sha256(files[name]).hexdigest() == pin
    for vendor in report["supplement"]["vendors"]:
        for record in vendor["notices"]:
            assert "path" not in record and record["source"].startswith("pip-25.0.1/")
            assert sha256(files[record["review_path"]]).hexdigest() == record["sha256"]
    for profile, item in report["profiles"].items():
        assert item["name"] == desk.DIRECTORY + "-" + profile.replace("/", "-") + ".zip"
        assert report["helpers"]["packages"][item["name"]]["zip_sha256"] == item["zip_sha256"]
    for cpu in ("amd64", "arm64"):
        image = report["graders"][cpu]
        assert image["source_count"] == 73 and len(image["debian_packages"]) == 105
        assert all(sha256(texts[pin]).hexdigest() == pin for pin in image["notices"].values())
        bom = json.loads(files[f"grader-linux-{cpu}.cdx.json"])
        assert bom["compositions"][0]["aggregate"] == "incomplete"
        assert len(set(entry["bom-ref"] for entry in bom["components"])) == 125
        assert all(c["bom-ref"].startswith(cpu + ":") for c in bom["components"])
        assert all("licenses" not in c for c in bom["components"])
        bash = next(c for c in bom["components"] if c["name"] == "bash")
        assert bash["purl"] == f"pkg:deb/debian/bash@5.2.15-2%2Bb13?arch={cpu}"
        assert {"name": "autograde:source_version", "value": "5.2.15-2"} in bash["properties"]
    with pytest.raises(ValueError, match="누락"):
        tool.artifacts(report, {})
    source = report["supplement"]["vendors"][0]["notices"][0]
    with pytest.raises(ValueError, match="지문"):
        tool.artifacts(report, {**texts, source["sha256"]: b"replaced text"})
    report["graders"]["arm64"]["debian_packages"].pop()
    with pytest.raises(ValueError, match="채점기"):
        desk.grader_bom(report, "arm64")
