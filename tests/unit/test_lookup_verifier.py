"""Offline .63 transfer verifier. No browser, command-line receipt or production keys."""
from base64 import b64decode, b64encode
from hashlib import sha256
from html.parser import HTMLParser
from io import BytesIO
import json
import os
from pathlib import Path
import re
from zipfile import ZipFile

import pytest

if os.name != "posix":
    pytest.skip("The offline verifier requires POSIX file handling", allow_module_level=True)

from scripts import build_lookup_continuity as continuity
from scripts import build_lookup_verifier as b
from scripts.delivery_signature import verify
from scripts.portal_update import lookup_install as release
from scripts.receipt_source import lookup_recipient as recipient


ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "scripts/receipt_source"
TOOL = "Autograde-Verify-R10.49.63.zip"
CLI = "Autograde-Receive.pyz"
CURRENT = {
    release.UPDATE: release.DELIVERIES[release.UPDATE],
    continuity.REPLACEMENT + ".zip": release.REPLACEMENT_ZIP_PIN,
    continuity.NAME: continuity.ARCHIVE_PIN,
}


def unpack(raw):
    with ZipFile(BytesIO(raw)) as archive:
        names = archive.namelist()
        assert len(names) == len(set(names))
        return {name: archive.read(name) for name in names}


def test_only_the_twelve_prior_sources_and_three_current_packages_are_listed():
    raw = b.manifest()
    assert raw == (SRC / "lookup-delivery.json").read_bytes()
    document = json.loads(raw, object_pairs_hook=verify._unique)
    assert document["schema"] == "autograde.delivery.v1" and document["production_approved"] is False
    rows = {row["name"]: row for row in document["artifacts"]}
    assert len(rows) == len(document["artifacts"]) == 15
    classroom = json.loads((ROOT / "scripts/classroom62/delivery.json").read_bytes())["artifacts"]
    assert len(classroom) == 6 and all(rows[entry["name"]] == entry for entry in classroom)
    index = (ROOT / "docs/testing/assets/compact62/SHA256SUMS").read_bytes()
    assert sha256(index).hexdigest() == release.previous.SUMS_PIN
    compact = {name: pin for pin, name in (line.split("  ") for line in index.decode().splitlines())
               if name.endswith(".zip")}
    assert len(compact) == 6
    assert set(rows) == {*(entry["name"] for entry in classroom), *compact, *CURRENT}
    for name, row in rows.items():
        assert verify._select(raw, name, "institution") == row
        assert row["release"] == ("R10.49.63" if name in CURRENT else "R10.49.62")
        assert len(row["chunks"]) == (row["size"] + (8 << 20) - 1) // (8 << 20)
        if row["size"] <= 8 << 20:
            assert row["chunks"] == [row["sha256"]]
    for name, pin in {**CURRENT, **compact}.items():
        assert rows[name]["sha256"] == pin


@pytest.mark.parametrize("fault", ["extra-byte", "prior-update", "new-compact", "chunk", "duplicate", "missing"])
def test_unreviewed_or_mixed_catalog_rejected(fault, monkeypatch):
    original = b.manifest()
    data = json.loads(original)
    entries = data["artifacts"]
    update = next(r for r in entries if r["name"] == release.UPDATE)
    if fault == "prior-update":
        update["release"] = "R10.49.62"
    elif fault == "new-compact":
        next(r for r in entries if r["name"].startswith("Autograde-Compact-"))["release"] = "R10.49.63"
    elif fault == "chunk":
        update["chunks"][0] = "0" * 64
    elif fault == "duplicate":
        entries[-1] = entries[0]
    elif fault == "missing":
        entries.remove(update)
    altered = original + b"\n" if fault == "extra-byte" else json.dumps(data, sort_keys=True).encode()
    for parser in (recipient.catalog, b.browser, b.terminal):
        with pytest.raises(ValueError):
            parser(altered)
    if fault not in {"extra-byte", "chunk"}:
        # Even an incorrectly pinned future catalog must respect release and item boundaries.
        monkeypatch.setattr(recipient, "PIN", sha256(altered).hexdigest())
        with pytest.raises(ValueError):
            recipient.catalog(altered)


def test_previous_archive_must_match_the_selected_edition_and_target():
    selected = dict(mode="continuity", update=release.UPDATE, replacement=continuity.REPLACEMENT + ".zip",
                    edition="standard", target="ubuntu-amd64", continuity=continuity.NAME)
    for name in ("Autograde-Classroom-R10.49.62-standard-ubuntu-amd64.zip",
                 "Autograde-Compact-standard-ubuntu-amd64.zip"):
        assert recipient._selection(**selected, previous=name)["previous"] == Path(name)
        for wrong in (name.replace("standard", "google"), name.replace("amd64", "arm64"),
                      name.replace("amd64", "amd64-copy")):
            with pytest.raises(ValueError):
                recipient._selection(**selected, previous=wrong)


def test_reproducible_verifier_and_exact_terminal_payload():
    files = b.contents()
    assert files == b.contents()
    assert set(files) == {"VERIFY.html", CLI, "delivery.json", "README.md", "SHA256SUMS", TOOL}
    archive = unpack(files[TOOL])
    assert archive == {k: v for k, v in files.items() if k != TOOL}
    listing = archive.pop("SHA256SUMS")
    assert listing == "".join(
        f"{sha256(archive[k]).hexdigest()}  {k}\n" for k in sorted(archive)
    ).encode()
    raw = b.manifest()
    assert archive["delivery.json"] == raw
    modules = unpack(archive[CLI])
    assert set(modules) == {"__main__.py", "receive.py", "recipient.py", "verifier.py"}
    assert modules["recipient.py"] == (SRC / "lookup_recipient.py").read_bytes()
    assert modules["receive.py"] == (ROOT / "scripts/institution_receiving/receive.py").read_bytes()
    assert modules["verifier.py"] == (ROOT / "scripts/delivery_signature/verify.py").read_bytes()
    assert b64encode(raw) in modules["__main__.py"]
    assert sha256(raw).hexdigest().encode() in modules["recipient.py"]


class OfflinePage(HTMLParser):
    def __init__(self):
        super().__init__()
        self.policies = []
        self.scripts = []

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        assert tag not in {"iframe", "link", "base", "object", "form", "embed"}
        assert not any(k.startswith("on") or k in {"src", "srcset", "action", "style"} for k in attributes)
        if "href" in attributes:
            assert attributes["href"].startswith("#")
        if tag == "script":
            self.scripts.append(attributes.get("type"))
        if tag == "meta" and "http-equiv" in attributes:
            assert attributes["http-equiv"].lower() == "content-security-policy"
            self.policies.append(attributes["content"])


def test_html_locks_inline_resources_and_embeds_the_same_pinned_catalog():
    raw = b.manifest()
    page = b.contents()["VERIFY.html"].decode()
    parser = OfflinePage()
    parser.feed(page)
    parser.close()
    assert parser.scripts == ["application/octet-stream", None]
    policy, = parser.policies
    expected = {"default-src 'none'", "base-uri 'none'", "form-action 'none'", "object-src 'none'"}
    for tag in ("script", "style"):
        block, = re.findall(f"<{tag}>(.*?)</{tag}>", page, re.S)
        digest = b64encode(sha256(block.encode()).digest()).decode()
        expected.add(f"{tag}-src 'sha256-{digest}'")
    assert set(policy.split("; ")) == expected
    payload, = re.findall('<script type="application/octet-stream" id="manifest">([^<]+)</script>', page)
    assert b64decode(payload, validate=True) == raw
    assert sha256(raw).hexdigest() in page and "R10.49.63" in page
    assert not re.search(r"__(?:SCRIPT|MANIFEST|CSS|CSP|CATALOG_PIN)__", page)


@pytest.fixture(scope="module")
def media():
    source = os.getenv("AUTOGRADE_SOURCE_TEST_KITS")
    if not source:
        pytest.skip("Requires the three .63 product archives")
    return Path(source).resolve(strict=True)


def test_build_and_recheck_never_replace_existing_paths(media, tmp_path):
    output = tmp_path.resolve() / "verifier"
    result = b.build(media, output)
    assert result["release"] == "R10.49.63" and result["checked"] is False
    assert result["archive_options"] == 15 and result["internal_only"] is True
    assert result["production_approved"] is result["publisher_verified"] is False
    assert result["sha256"] == {name: sha256(raw).hexdigest() for name, raw in b.contents().items()}
    paths = {p.name: p.read_bytes() for p in output.iterdir()}
    assert paths == b.contents()
    assert b.build(media, output, check=True) == dict(result, checked=True)
    with pytest.raises((ValueError, FileExistsError)):
        b.build(media, output)
    assert {p.name: p.read_bytes() for p in output.iterdir()} == paths


@pytest.mark.parametrize("fault", ["bytes", "symlink", "hardlink", "extra"])
def test_changed_or_linked_delivery_rejected_and_preserved(media, tmp_path, fault):
    root = tmp_path.resolve()
    output = root / "verifier"
    b.build(media, output)
    listing = output / "delivery.json"
    if fault == "bytes":
        listing.write_bytes(listing.read_bytes().replace(b"R10.49.63", b"R10.49.62", 1))
    elif fault == "symlink":
        copy = root / "outside"
        listing.rename(copy)
        listing.symlink_to(copy)
    elif fault == "hardlink":
        os.link(listing, root / "other")
    else:
        (output / "unreviewed").write_bytes(b"extra")
    before = {p.name: (p.lstat().st_ino, p.lstat().st_mode, p.read_bytes()) for p in output.iterdir()}
    with pytest.raises((ValueError, OSError)):
        b.build(media, output, check=True)
    assert {p.name: (p.lstat().st_ino, p.lstat().st_mode, p.read_bytes()) for p in output.iterdir()} == before
