"""The review companion must be independent, fail closed and never replace a review."""
from base64 import b64encode
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import build_readiness_evidence as desk
finally:
    sys.path.pop(0)


pytestmark = pytest.mark.skipif(os.name != "posix", reason="The offline intake builder uses POSIX file checks.")


def test_page_embeds_data_as_text_and_pins_its_only_script_and_style():
    payload = {"value": "</script><a href=x>&"}
    html = desk._render(payload).decode()
    assert "@@" not in html and payload["value"] not in html
    raw = html.split('id="data" type="application/json">', 1)[1].split("</script>", 1)[0]
    assert json.loads(raw) == payload
    for tag in ("script", "style"):
        body, = re.findall(f"<{tag}>(.*?)</{tag}>", html, re.S)
        pin = b64encode(sha256(body.encode()).digest()).decode()
        assert f"{tag}-src 'sha256-{pin}'" in html
    assert "default-src 'none'" in html


def test_evidence_desk_uses_only_the_selected_release_and_its_own_report():
    previous, current = desk.RELEASE, desk.handoff.DELIVERY_RELEASE
    for release, other in ((previous, current), (current, previous)):
        html = desk._render({"release": release}).decode()
        assert release in html and other not in html
    assert desk.web.report_pin(previous, desk.web.REPORT_SHA256) == desk.web.REPORT_SHA256
    assert desk.web.report_pin(current, desk.web.REPORT_SHA256) != desk.web.REPORT_SHA256
    with pytest.raises(ValueError):
        desk._render({"release": "R10.49.99"})
    with pytest.raises(ValueError):
        desk.web.report_pin("R10.49.99", desk.web.REPORT_SHA256)


def test_babel_groups_shared_text_by_name_and_rechecks_bytes():
    key = desk.digest(b"MIT")
    files = {"babel/babel-inputs.json": desk.encode({
        "packages": [{"name": n, "notice": {"sha256": key}} for n in ("One", "Two")],
        "counts": {"unique_texts": 1},
    }), f"babel/{key}.txt": b"MIT"}
    links = desk._babel_links(files)
    assert links == {f"babel/{key}.txt": "입력 원문 · One 외 1개"}
    files[f"babel/{key}.txt"] = b"changed"
    with pytest.raises(ValueError):
        desk._babel_links(files)


def test_source_notices_require_match_on_platform_wheel_and_both_supplier_records(tmp_path, monkeypatch):
    pin = desk.digest(b"text")
    raw = desk.encode({"documents": {"notices/demo.txt": pin}, "redistribution_approved": False,
                       "scope": desk.supplier.SCOPE, "wheel_bindings": {
                           "mac": {"wheel_sha256": "wheel", "sboms": {desk.RUST: "rust", desk.SSL: "ssl"}}
                       }})
    folder = tmp_path.resolve() / "evidence" / "crypto"
    folder.mkdir(parents=True)
    monkeypatch.setattr(desk.supplier, "PIN", desk.digest(raw))
    (folder / desk.supplier.RECEIPT).write_bytes(raw)
    (folder / (pin + ".txt")).write_bytes(b"text")
    entry = dict(name="cryptography", platform="mac", evidence="wheel", rust={"sbom_sha256": "rust"},
                 openssl={"sbom_sha256": "ssl"})
    files, labels = desk._source_notices(tmp_path.resolve(), [entry])
    assert len(files) == 2 and list(labels.values()) == ["demo.txt"]
    for key in ("platform", "evidence", "rust", "openssl"):
        bad = {**entry, key: {"sbom_sha256": "bad"} if key in ("rust", "openssl") else "bad"}
        with pytest.raises(ValueError):
            desk._source_notices(tmp_path.resolve(), [bad])
    (folder / (pin + ".txt")).write_bytes(b"edit")
    with pytest.raises(ValueError):
        desk._source_notices(tmp_path.resolve(), [entry])


def test_unverified_release_is_rejected(tmp_path):
    folder = tmp_path.resolve()
    (folder / desk.handoff.READINESS_REVIEW).write_bytes(b"empty")
    with pytest.raises(ValueError, match="ZIP"):
        desk._read_pair(folder)


@pytest.mark.parametrize("bad", ["../escape", "web//a", "/absolute", r"c:\data", "http://example.org",
                                "file?x", "starter/./s", "web/%20", "start.html", "a/b\n1"])
def test_no_paths_outside_review_or_case_aliases(tmp_path, bad):
    dest = tmp_path.resolve() / "review"
    with pytest.raises(ValueError):
        desk.publish(dest, {"START.html": b"ok", bad: b"x"})
    assert not dest.exists()


@pytest.mark.parametrize("change", ["missing", "extra", "bytes", "symlink", "hardlink", "directory"])
def test_never_overwrites_and_rechecks_exact_set(tmp_path, change):
    dest = tmp_path.resolve() / "review"
    files = {"START.html": b"hi", "web/reference/file.json": b"safe"}
    desk.publish(dest, files)
    desk.publish(dest, files, check=True)
    with pytest.raises(desk.transfer.Stop):
        desk.publish(dest, files)
    external = tmp_path.resolve() / "other"
    external.write_bytes(b"safe")
    leaf = dest / "web/reference/file.json"
    if change == "directory":
        parent = leaf.parent
        parent.rename(tmp_path / "preserved")
        parent.symlink_to(tmp_path / "preserved", target_is_directory=True)
    elif change == "extra":
        (dest / "private.json").write_bytes(b"local notes")
    else:
        leaf.unlink()
        if change == "bytes":
            leaf.write_bytes(b"edit")
        elif change == "symlink":
            leaf.symlink_to(external)
        elif change == "hardlink":
            os.link(external, leaf)
    with pytest.raises((desk.transfer.Stop, ValueError)):
        desk.publish(dest, files, check=True)
    assert external.read_bytes() == b"safe"
    assert (dest / "START.html").read_bytes() == b"hi"

