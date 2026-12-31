"""Offline source evidence can inform an individual review without changing declarations."""
from copy import deepcopy
from hashlib import sha256
import json
import os
from pathlib import Path
import sys

import pytest

if sys.platform not in ("linux", "darwin"):
    pytest.skip("The offline source evidence reader requires POSIX", allow_module_level=True)

from scripts.portal_components import supplemental_sources as evidence


@pytest.fixture(scope="module")
def media():
    requested = os.environ.get("AUTOGRADE_SOURCE_TEST_KITS")
    root = Path(requested or Path(__file__).resolve().parents[3] / "output").resolve()
    if not requested and not ((root / evidence.ORIGINS).is_file() and (root / evidence.ARM).is_dir()):
        pytest.skip("Provide the pinned npm origins bundle and ARM64 source records.")
    return root


@pytest.fixture(scope="module")
def inventory(media):
    original = media / "Autograde-Components-e0d6c0c18db4/inventory.json"
    if original.is_file():
        return json.loads(original.read_bytes())
    from scripts.export_portal_components import review
    return review(media)[1]


def test_exact_texts_for_all_nine_tarballs_keep_original_gaps(media, inventory):
    before = deepcopy(inventory)
    rows, texts = evidence.collect(media, inventory)
    assert inventory == before
    assert not any(inventory[k] for k in ("license_review_complete", "production_approved", "redistribution_approved"))
    assert len(rows) == 9 and len(texts) == 8
    assert set(rows) == {p for profile in inventory["profiles"].values() for p in profile["missing_direct_notice"]}
    assert set(texts) == {item["sha256"] for row in rows.values() for item in row["sources"]}
    assert all(sha256(body).hexdigest() == pin for pin, body in texts.items())
    for profile in inventory["profiles"].values():
        pins = profile["missing_direct_notice"]
        assert sorted(rows[p]["kind"] for p in pins) == ["repository"] * 3 + ["source", "unconfirmed"]
        assert all(not any(n["kind"] == "direct" for n in inventory["packages"][p]["notices"]) for p in pins)
        for pin in pins:
            name = inventory["packages"][pin]["name"]
            row = rows[pin]
            urls = [s["url"] for s in row["sources"]]
            assert all(s["title"] and s["url"].startswith("https://") for s in row["sources"])
            assert row["explanation"]
            if name == "client-only":
                assert row["kind"] == "unconfirmed" and not urls
                assert "원 배포자" in row["explanation"]
            elif name == "saxes":
                assert row["kind"] == "source"
                assert {url.rsplit("/", 1)[-1] for url in urls} == {"LICENSE", "AUTHORS"}
                assert all("lddubeau/saxes/211fa0ebec9b628affc09219199639887174bfc3/" in url for url in urls)
            elif name.startswith("@img/"):
                assert len(urls) == (1 if profile["target"] == "ubuntu-arm64" else 5)
                assert any(url.endswith("/ebb95f8add54eee8bed840e3fb587e4cbec857d7/THIRD-PARTY-NOTICES.md")
                           for url in urls)
            else:
                assert name.startswith("@next/") and len(urls) == 1
                assert urls[0].endswith("/vercel/next.js/54b876b6b161b0ecda19562eb264bec637e60d6d/license.md")


@pytest.mark.parametrize("name,field", [
    ("client-only", "sha256"), ("client-only", "integrity"), ("client-only", "declared"),
    ("@next/env", "member"), ("@next/swc-darwin-arm64", "path"), ("saxes", "version"),
    ("@next/swc-linux-arm64-gnu", "integrity"), ("@img/sharp-libvips-linux-arm64", "sha256"),
    ("@img/sharp-libvips-linux-x64", "name"),
])
def test_source_does_not_follow_edited_package_identity(media, inventory, name, field):
    changed = deepcopy(inventory)
    row, = [row for row in changed["packages"].values() if row["name"] == name]
    row[field] += "x"
    with pytest.raises(ValueError):
        evidence.collect(media, changed)


def test_amd64_evidence_cannot_replace_missing_arm64_even_if_notices_match(media, inventory):
    changed = deepcopy(inventory)
    source = changed["profiles"]["standard-ubuntu-amd64"]
    target = changed["profiles"]["standard-ubuntu-arm64"]
    for key in ("dependencies", "missing_direct_notice"):
        target[key] = source[key]
    with pytest.raises(ValueError):
        evidence.collect(media, changed)


@pytest.mark.parametrize("path", [
    evidence.ORIGINS, evidence.ARM / "swc/attestation.json", evidence.ARM / "swc/notice.txt",
    evidence.ARM / "vips/attestation.json", evidence.ARM / "vips/notice.txt",
])
def test_archive_statement_and_notice_must_each_be_authentic(media, inventory, path, monkeypatch):
    original = evidence._read

    def changed(file, limit):
        raw = original(file, limit)
        return raw + b" " if file == media / path else raw

    monkeypatch.setattr(evidence, "_read", changed)
    with pytest.raises(ValueError):
        evidence.collect(media, inventory)
