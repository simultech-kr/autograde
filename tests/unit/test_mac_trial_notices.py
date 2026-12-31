"""The read-only, offline Mac classroom shelf must describe the shipped bytes."""
from base64 import b64encode
from hashlib import sha256
import io
import json
from pathlib import Path
import plistlib
import re
import sys
from zipfile import ZipFile

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import mac_trial_notices as notices
    from scripts import build_mac_trial_setup as setup
finally:
    sys.path.pop(0)


def row(**kwargs):
    return dict(dict(name="python", version="3", source="wheels/x.whl", group="python",
                     license="example", notices=["a/LICENSE"]), **kwargs)


@pytest.mark.parametrize("release,wheel", [("10.49.0", "10.49.2"), ("10.49.2", "10.49.0"), ("10.49.1", "10.49.0")])
def test_other_server_wheel_cannot_inherit_the_same_third_party_catalog(release, wheel):
    with pytest.raises(ValueError, match="서버 패키지"):
        notices.generate(None, {notices.SERVER_WHEEL: [notices.WHEEL_PINS[wheel], False]}, release=release)


def test_one_document_preserves_bytes_and_escapes_untrusted_license_text():
    raw = b"\xef\xbb\xbf</script><img src=x>&\n\r\n@@script@@\n"
    docs = notices.publication([row(), row(name="other"), row(name="unnamed", notices=[])], {"a/LICENSE": raw})
    report = json.loads(docs[notices.CATALOG])
    assert report["notices"] == {"a/LICENSE": sha256(raw).hexdigest()}
    assert report["release"] == setup.VERSION and report["evaluation_only"]
    assert not report["license_review_complete"] and not report["production_approved"]
    assert report["groups"] == {"python": 3}
    assert report["components"][-1]["notices"] == []
    html = docs[notices.PAGE].decode()
    assert "<img" not in html and html.count("</script>") == 2
    embedded = json.loads(html.split('id="data">', 1)[1].split("</script>", 1)[0])
    assert embedded["index"] == report and embedded["texts"]["a/LICENSE"].encode() == raw
    for tag in ("script", "style"):
        body, = re.findall(f"<{tag}>(.*?)</{tag}>", html, re.S)
        expected = b64encode(sha256(body.encode()).digest()).decode()
        assert f"{tag}-src 'sha256-{expected}'" in html
    assert "default-src 'none'" in html and "unsafe-inline" not in html and "innerHTML" not in html


@pytest.mark.parametrize("name", ["/x", "a/../b", "a//b", "a/.", "a\\b", "a:b", "x\n", ""])
def test_no_ambiguous_notice_paths(name):
    with pytest.raises(ValueError):
        notices.publication([row(notices=[name])], {name: b"text"})


@pytest.mark.parametrize("data", [b"", b"\t\n", b"\0", b"\xff", b"x" * ((2 << 20) + 1)])
def test_notice_text_required(data):
    with pytest.raises(ValueError):
        notices.publication([row()], {"a/LICENSE": data})


@pytest.mark.parametrize("item", [row(group="other"), row(notices=[]), row(notices=["absent"]),
                                  row(notices=["a/LICENSE"] * 2), row(source=""), row(name="\r")])
def test_dangling_or_unreferenced_documents_and_invalid_metadata_rejected(item):
    with pytest.raises(ValueError):
        notices.publication([item], {"a/LICENSE": b"text"})


def test_reference_and_machine_readable_index_are_independently_pinned():
    with pytest.raises(ValueError):
        notices.inherited(b'{"components":[]}')
    ref = b'{"pins":{}}'
    with ZipFile(io.BytesIO(), "w") as archive:
        archive.writestr(notices.REFERENCE, ref)
        with pytest.raises(ValueError):
            notices.generate(archive, {notices.REFERENCE: [notices.digest(ref), False],
                                       notices.SERVER_WHEEL: [notices.WHEEL_PINS[notices.VERSION], False]})


@pytest.mark.parametrize("change", [None, notices.PAGE, notices.CATALOG, notices.SBOM, notices.PIN, "extra", "exec", "stale"])
def test_app_and_page_must_match_even_when_outer_hashes_recomputed(monkeypatch, change):
    docs = notices.publication([row()], {"a/LICENSE": b"body"})
    def generated(archive, index, *, release):
        assert release == notices.VERSION
        return docs.copy()
    monkeypatch.setattr(notices, "generate", generated)
    files = docs | {notices.supplement.PREFIX + notices.supplement.sources.RECEIPT: b"proof",
                    "Autograde Python.app/Contents/Info.plist":
                        plistlib.dumps({"CFBundleShortVersionString": notices.VERSION}),
                    notices.REFERENCE: b"ref", notices.PIN: notices.digest(docs[notices.PAGE]).encode()}
    if change in files:
        files[change] += b"!"
    if change == "extra":
        files["notices/trial/unused"] = b"other"
    index = {path: [notices.digest(data), change == "exec"] for path, data in files.items()}
    if change == "stale":
        index[notices.PAGE][0] = "0" * 64
    with ZipFile(io.BytesIO(), "w") as archive:
        for path, data in files.items():
            archive.writestr(path, data)
        if change is None:
            notices.verify(archive, index)
        else:
            with pytest.raises(ValueError):
                notices.verify(archive, index)
