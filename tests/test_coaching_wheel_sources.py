"""Static reconciliation tests for the four Classroom native wheel targets."""
import json
from pathlib import Path, PurePosixPath
import re

import pytest

from scripts import coaching_wheel_sources as source


OUTPUT = Path(__file__).resolve().parents[2] / "output"
CLASSROOM = OUTPUT / "Autograde-Python-Classroom-R10.49.32"
PREVIOUS = OUTPUT / "Autograde-Python-Distribution-Review-R10.49.29"
DEPS = OUTPUT / "Autograde-Python-R10.49.19/operations/offline"


def test_installed_rechecks_all_owned_members_except_regenerated_record():
    data = {"cffi/example": b"abc", "cffi-2.1.1.dist-info/RECORD": b"checked by lineage"}
    ref = {"cffi/example": ["cffi", 3, source.digest(b"abc")], "foreign": ["other", 1, "x"]}
    assert source._installed(data, "cffi", ref) == 1
    for change in ({"cffi/extra": ["cffi", 1, "x"]}, {"cffi/example": ["cffi", 3, "x"]},
                   {"cffi/example": ["other", 3, source.digest(b"abc")]}):
        with pytest.raises(ValueError, match="설치 기준"):
            source._installed(data, "cffi", {**ref, **change})


def test_does_not_trust_a_self_declared_release(tmp_path):
    (tmp_path / source.TARGETS).write_text('{"release":"R10.49.32"}')
    with pytest.raises(ValueError, match="SHA-256"):
        source.collect(tmp_path, tmp_path, tmp_path)


@pytest.mark.skipif(not all(p.is_dir() for p in (CLASSROOM, PREVIOUS, DEPS)), reason="Requires frozen release inputs")
def test_frozen_bindings_notices_and_links():
    files = source.collect(CLASSROOM, PREVIOUS, DEPS)
    assert files == source.collect(CLASSROOM, PREVIOUS, DEPS)
    index = json.loads(files["index.json"])
    assert index["license_review_complete"] is index["redistribution_approved"] is index["production_approved"] is False
    targets = json.loads((CLASSROOM / source.TARGETS).read_bytes())
    expected = [r for r in targets["components"] if r["group"] == "python"]
    assert len(expected) == len(index["items"]) == 4
    assert all(all(item[k] == v for k, v in target.items())
               for item, target in zip(index["items"], expected, strict=True))
    assert sum(r["files_per_target"] * len(r["targets"]) for r in index["items"]) == 596
    assert all(not PurePosixPath(k).is_absolute() and ".." not in PurePosixPath(k).parts for k in files)
    docs = {k: source.digest(v) for k, v in files.items() if k not in {"index.json", "START.html"}}
    assert index["documents"] == docs
    assert len([p for p in docs if p.startswith("notices/")]) == 84
    page = files["START.html"].decode()
    links = set(re.findall(r'href="([^"]+)"', page))
    assert links - {"#sources"} == docs.keys() | {"index.json"}
    for item in index["items"]:
        assert item["status"] == "pending" and item["finding"] and item["remaining"]
        assert f'id="{item["page"].split("#")[1]}"' in page
        assert item["notices"] and set(item["notices"]) <= links
    mac, ubuntu, crypto_mac, crypto_linux = index["items"]
    assert "_ffi_call" in mac["libffi_imports"] and len(mac["libffi_imports"]) == 18
    assert "candidate_notices" not in mac
    assert len(ubuntu["candidate_notices"]) == 18 and len(ubuntu["matching_file_notices"]) == 6
    assert set(ubuntu["matching_file_notices"]) < set(ubuntu["candidate_notices"]) <= links
    assert index["cffi"]["producer_build_attested"] is False
    supplier = json.loads(files["native-sources.json"])
    assert supplier["scope"] == {"required": 33, "excluded": 7, "unspecified": 1}
    for item in (crypto_mac, crypto_linux):
        assert set(item["notices"]) == supplier["documents"].keys()
        assert len(item["notices"]) == 65 and len(item["rust_source_markers"]) == 9
        assert item["openssl"]["version"] == "4.0.3" and item["openssl"]["source_verified"] is False
    assert crypto_mac["rust_source_markers"] != crypto_linux["rust_source_markers"]
    assert b"/Users/" not in files["index.json"] and b"/home/" not in files["index.json"]
