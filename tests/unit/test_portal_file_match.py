"""Offline profile selection must not silently upgrade a comparison to authorization."""
from base64 import b64encode
from copy import deepcopy
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import sys

import pytest

if sys.platform not in ("darwin", "linux"):
    pytest.skip("POSIX media review", allow_module_level=True)

from scripts import match_portal_files as match


@pytest.fixture
def sample(tmp_path):
    root = tmp_path.resolve()
    paths, files = {}, {}
    for kind in match.LABELS:
        body = ("fixture-" + kind).encode()
        paths[kind] = root / ("renamed-" + kind)
        paths[kind].write_bytes(body)
        files[kind] = match._file(kind, body, sha256(body).hexdigest())
    record = dict(files_match=True, edition="standard", target="ubuntu-arm64", files=files, **match.FLAGS)
    data = dict(profiles={"standard-ubuntu-arm64": dict(files=files, record=match.encode(record).decode())},
                request="</script><p>문의</p>")
    return data, paths, root, record


def compare(sample, record=None):
    data, paths, _, _ = sample
    return match.compare(data, "standard", "ubuntu-arm64", paths, record)


def test_renamed_inputs_and_exact_record(sample):
    data, _, root, expected = sample
    result = compare(sample)
    assert result == expected
    proof = root / "match.json"
    proof.write_bytes(match.encode(result))
    assert compare(sample, proof) == result
    assert match.encode(result).decode() == data["profiles"]["standard-ubuntu-arm64"]["record"]


@pytest.mark.parametrize("kind", match.LABELS)
@pytest.mark.parametrize("failure", ["absent", "different", "larger", "empty", "symlink", "hardlink"])
def test_each_file_must_still_match_at_recheck(sample, kind, failure):
    _, paths, root, record = sample
    proof = root / "previously-matching.json"
    proof.write_bytes(match.encode(record))
    path = paths[kind]
    if failure == "absent":
        del paths[kind]
    elif failure == "different":
        path.write_bytes(b"x" + path.read_bytes()[1:])
    elif failure == "larger":
        path.write_bytes(path.read_bytes() + b"\n")
    elif failure == "empty":
        path.write_bytes(b"")
    elif failure == "symlink":
        path.rename(root / "alias")
        path.symlink_to(root / "alias")
    else:
        os.link(path, root / "copy")
    with pytest.raises(ValueError):
        compare(sample, proof)


@pytest.mark.parametrize("change", [*match.FLAGS, "target", "duplicate", "trailing"])
def test_claimed_status_and_ambiguous_record_are_not_trusted(sample, change):
    _, _, root, record = sample
    proof = root / "edited.json"
    if change == "duplicate":
        raw = b'{"production_approved":true,' + match.encode(record)[1:]
    elif change == "trailing":
        raw = match.encode(record) + b"\n"
    else:
        record[change] = "ubuntu-amd64" if change == "target" else True
        raw = match.encode(record)
    proof.write_bytes(raw)
    with pytest.raises(ValueError, match=match.RECORD_ERROR):
        compare(sample, proof)


def test_page_is_local_bounded_and_reproducible(sample):
    data, _, root, _ = sample
    raw = match.render(data)
    assert raw.count(b"</script>") == raw.count(b"<script>") == 1
    assert b"default-src 'none'" in raw and b"fetch(" not in raw and b"innerHTML" not in raw
    for tag in ("script", "style"):
        section = re.search(f"<{tag}>(.*?)</{tag}>".encode(), raw, re.S)[1]
        assert b"sha256-" + b64encode(sha256(section).digest()) in raw
    one = match.verify_page(root, data, create=True)
    assert match.verify_page(root, data) == one
    with pytest.raises(ValueError):
        match.verify_page(root, data, create=True)
    (root / match.NAME).write_bytes(b"old")
    with pytest.raises(ValueError, match=match.PAGE_ERROR):
        match.verify_page(root, data)
    assert (root / match.NAME).read_bytes() == b"old"


def test_reference_pin_and_flags(monkeypatch, tmp_path):
    raw = match._reference(match.RECEIPT, match.REVIEW)
    altered = deepcopy(raw)
    altered["full_sbom"] = True
    path = tmp_path.resolve() / "review.json"
    path.write_bytes(match.encode(altered))
    with pytest.raises(ValueError):
        match._reference(path, match.REVIEW)
    monkeypatch.setattr(match.supplier, "verify", lambda *a, **kw: {})
    monkeypatch.setattr(match.notices, "export", lambda *a, **kw: altered)
    with pytest.raises(ValueError):
        match.prepare(tmp_path.resolve())


@pytest.fixture(scope="module")
def installed():
    requested = os.environ.get("AUTOGRADE_SOURCE_TEST_KITS")
    media = Path(requested or match.ROOT.parent / "output").resolve()
    if not requested and (not (media / match.notices.NAME).is_file() or not all(
            (match.embedded_markers.CACHE / name).is_file() for name in match.embedded_markers.INPUTS)):
        pytest.skip("Set AUTOGRADE_SOURCE_TEST_KITS to the verified installation media")
    return media, match.prepare(media)


def test_distinct_per_profile_and_reused_installer(installed):
    media, data = installed
    summaries = [json.loads(row["record"]) for row in data["profiles"].values()]
    assert len(summaries) == 6
    for role, expected in [("installer", 2), ("report", 6), ("bom", 6)]:
        assert len({s["files"][role]["sha256"] for s in summaries}) == expected
    assert len({s["bundle_sha256"] for s in summaries}) == 6
    for record in summaries:
        assert all(record[k] is False for k in (*match.FLAGS, "delivery_signature_checked", "request_sent"))
        assert record["marker_evidence"]["review_required"] is True
        assert record["notice_sources_unconfirmed"] == ["client-only", "server-only"]
        assert len(record["missing_direct_notice"]) == 5
        for name, m in record["marker_evidence"]["markers"].items():
            assert m["embedded_path"] in data["request"] and m["sha256"] in data["request"]
            assert m["standalone"] == (name == "client-only")
    assert len(match.render(data)) <= match.LIMIT
    if (media / match.NAME).is_file():
        assert match.verify_page(media, data)["verified"]


@pytest.mark.parametrize("error", ["catalog", "edition", "report", "bom", "marker"])
def test_reject_mixed_reference_before_saving(installed, error):
    media, data = installed
    key = "standard-ubuntu-arm64"
    inv = match._reference(media / match.FOLDER / "inventory.json", match.INVENTORY)
    row = data["profiles"][key]
    record = json.loads(row["record"])
    files = record["files"]
    review = match._reference(match.RECEIPT, match.REVIEW)
    catalog = dict(catalog_sha256=record["catalog_sha256"], packages={
        files["installer"]["name"]: files["installer"]["sha256"]})
    evidence = record["marker_evidence"]
    if error == "catalog":
        catalog["packages"][files["installer"]["name"]] = "0" * 64
    elif error == "edition":
        inv["profiles"][key]["edition"] = "google"
    elif error == "marker":
        evidence["markers"]["server-only"]["sha256"] = evidence["next_sha256"]
    else:
        files[error] = data["profiles"]["standard-ubuntu-amd64"]["files"][error]
    with pytest.raises(ValueError):
        match._profile(key, inv, review, catalog, evidence, files)
