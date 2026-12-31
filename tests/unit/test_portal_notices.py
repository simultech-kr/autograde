"""Supplier's single-file review must preserve every source byte and refuse stale handouts."""
import json
import os
from pathlib import Path
import re
import sys

import pytest

if sys.platform not in ("linux", "darwin"):
    pytest.skip("POSIX release builders", allow_module_level=True)

from scripts import export_portal_notices as notices


def test_offline_text_pool_is_lossless_and_cannot_create_html():
    originals = {"notice.txt": b"\xef\xbb\xbfkeep \r\n\nend  \n", "request.txt": b"</script>\nend  \n@CSS@"}
    pool = notices._documents(originals)
    assert len(pool["lines"]) == len(set(pool["lines"]))
    for path, indexes in pool["files"].items():
        assert "\n".join(pool["lines"][i] for i in indexes).encode() == originals[path]
    page = notices._html(dict(docs=pool)).decode()
    assert page.count("<script>") == page.count("</script>") == 1
    assert "default-src 'none'" in page
    assert "innerHTML" not in page and "fetch(" not in page and "src=" not in page


def test_wrong_review_inputs_rejected_before_supplementing(tmp_path, monkeypatch):
    monkeypatch.setattr(notices.base, "review", lambda *_: ({"SHA256SUMS": b"changed"}, {}))
    with pytest.raises(ValueError):
        notices.assemble(tmp_path.resolve())


def test_publishing_is_exclusive_and_check_never_repairs(tmp_path, monkeypatch):
    media = tmp_path.resolve()
    path = media / notices.NAME
    monkeypatch.setattr(notices, "assemble", lambda *_: (b"checked", dict(production_approved=False)))
    assert notices.export(media, path)["verified"]
    with pytest.raises(ValueError):
        notices.export(media, path)
    path.write_bytes(b"changed")
    with pytest.raises(ValueError):
        notices.export(media, path, check=True)
    assert path.read_bytes() == b"changed"
    path.unlink()
    path.symlink_to(media / "elsewhere")
    with pytest.raises(ValueError):
        notices.export(media, path)
    assert path.is_symlink() and not (media / "elsewhere").exists()


def test_single_page_contains_only_the_applicable_review_records():
    path = os.environ.get("AUTOGRADE_SOURCE_TEST_KITS")
    if not path:
        pytest.skip("Set AUTOGRADE_SOURCE_TEST_KITS for the original distribution media.")
    media = Path(path).resolve()
    page, receipt = notices.assemble(media)
    data = json.loads(re.search(rb"  const data = (.+);\n  const el =", page)[1])
    assert all(not receipt[k] for k in notices.base.FLAGS)
    assert len(data["profiles"]) == 6 and receipt["unique_texts"] == 186
    assert receipt["without_supplement"] == ["client-only"]
    docs = data["docs"]
    pins = set()
    for key, spec in data["profiles"].items():
        assert spec["review"][0]["kind"] == "unconfirmed"
        assert len(spec["review"]) == 5
        assert sum(bool(r["sources"]) for r in spec["review"]) == 4
        for suffix, field in ((".txt", "report_sha256"), (".cdx.json", "bom_sha256")):
            indexes = docs["files"][key + suffix]
            raw = "\n".join(docs["lines"][i] for i in indexes).encode()
            assert notices.digest(raw) == spec[field] == receipt["profiles"][key][field]
            if suffix == ".txt":
                assert (b"google-auth " in raw) == key.startswith("google-")
                assert spec["installer"].encode() in raw
            else:
                assert raw == (media / notices.base.FOLDER / "sbom" / (key + suffix)).read_bytes()
        pins.update(item["sha256"] for row in spec["review"] for item in row["sources"])
    assert len(pins) == 8
    for pin in pins:
        original = "\n".join(docs["lines"][i] for i in docs["files"][pin + ".txt"])
        assert notices.digest(original.encode()) == pin
