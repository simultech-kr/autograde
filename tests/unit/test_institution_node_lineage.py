"""Bind version upgrades to exact code and document digests, not names or labels."""
from base64 import b64encode
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import sys
import tarfile

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import institution_node_lineage as node
    from scripts import build_institution_lineage as builder
    from scripts import institution_evidence_view as view
finally:
    sys.path.pop(0)


def archive(names):
    buf = BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        for name in names:
            entry = tarfile.TarInfo("package/" + name)
            tar.addfile(entry, BytesIO(b""))
    return buf.getvalue()


def test_archive_accepts_empty_marker_but_rejects_duplicate_keys():
    assert node._tar(archive([".nojekyll"])) == {".nojekyll": b""}
    with pytest.raises(ValueError):
        node._tar(archive(["lib/example.js"] * 2))


@pytest.fixture()
def undici(monkeypatch):
    files, hashes = {}, {}
    for arch in ("simd", "no-simd"):
        wasm = b"\x00asm\x01\x00\x00\x00" + arch.encode()
        wrapper = b"'" + b64encode(wasm) + b"'"
        files[f"lib/milo/{arch}.js"] = wrapper
        hashes[f"src/{arch}/index.js"] = node.digest(wrapper)
        hashes[f"binary/{arch}.wasm"] = node.digest(wasm)
    files["lib/milo/LICENSE.md"] = b"isc"
    hashes["LICENSE.md"] = node.digest(b"isc")
    files["lib/web/fetch/index.js"] = b"// https://github.com/Ethan-Arrowood/undici-fetch\ncompiled"
    files["lib/web/fetch/LICENSE"] = b"mit"
    monkeypatch.setitem(node.REF, node.MILO, ("0.9.0", "d" * 64, hashes))
    monkeypatch.setitem(node.REF, "undici-fetch", ("1.0.0-rc.4", "e" * 64,
                                                  {"LICENSE": node.digest(b"mit"), "index.js": node.digest(b"old")}))
    return files, {"undici/lib/milo": hashes["LICENSE.md"], "undici/lib/web/fetch": node.digest(b"mit")}


def test_matching_notice_only_never_promotes_version(undici):
    match, reference = node._undici(*undici, "undici-archive")
    assert match["resolved_version"] == "0.9.0"
    assert reference["comparison"]["version"] == "1.0.0-rc.4"
    assert "resolved_version" not in reference


@pytest.mark.parametrize("path", ["lib/milo/no-simd.js", "lib/milo/simd.js", "lib/milo/LICENSE.md",
                                  "lib/milo/extra.js", "lib/web/fetch/LICENSE"])
def test_identical_embedded_wasm_alone_is_insufficient(undici, path):
    files, _ = undici
    files[path] = files.get(path, b"") + b" "
    with pytest.raises(ValueError):
        node._undici(*undici, "undici-archive")


def test_matching_wrapper_cannot_mask_binary_mismatch(undici):
    node.REF[node.MILO][2]["binary/simd.wasm"] = "a" * 64
    with pytest.raises(ValueError):
        node._undici(*undici, "undici-archive")


def test_swc_requires_every_path_to_match_lock():
    sample = b"/registry/src/index.crates.io-abc/pkg-0.1.0/src/lib.rs"
    assert node._swc(sample + sample, {"pkg-0.1.0": {}}, 1) == ["pkg-0.1.0"]
    for changed in (sample + b"registry/src/incomplete", sample.replace(b"pkg", b"other")):
        with pytest.raises(ValueError):
            node._swc(changed, {"pkg-0.1.0": {}}, 1)


def test_sha_mismatch_is_blocking_before_files_are_parsed(tmp_path):
    (tmp_path / "SHA256SUMS").write_bytes(b"../unexpected")
    with pytest.raises(ValueError, match="SHA256SUMS"):
        builder.read_base(tmp_path)


def test_network_inputs_reject_modified_original(monkeypatch):
    class Source(BytesIO):
        pass
    monkeypatch.setattr(node, "urlopen", lambda *a, **kw: Source(b"changed"))
    with pytest.raises(ValueError):
        node._download("https://example.invalid", "a" * 64)


@pytest.mark.parametrize("path", ["../outside.txt", "nested/../package.txt", "/package.txt", "bad.exe",
                                  "sub/pkg.txt", "index.html", "no\\path.json", "name?.json"])
def test_supplements_are_data_only(path):
    with pytest.raises(ValueError):
        builder.add_files({}, "next", {path: b"test"})


def test_historical_license_is_never_selected_as_current():
    row = dict(version="1.1.3", notices=[], notice_sources=[])
    with pytest.raises(ValueError):
        builder._link_declaration(row, {"role": "historical-only"}, {}, {})
    assert not row["notices"]


def test_linked_cc0_reuses_original_without_duplicating_bytes():
    data = b"shared reference"
    prior = f"notices/{node.digest(data)}.txt"
    row = dict(version="1.1.3", notices=[], notice_sources=[])
    texts = {prior: data}
    builder._link_declaration(row, {"role": "linked-reference", "declaration": "README.txt",
                                   "reference": "cc0-1.0.txt"},
                              {"evidence/small/cc0-1.0.txt": data, "evidence/small/README.txt": b"declaration"}, texts)
    assert len(texts) == 2 and prior in row["notices"] and row["issues"]
    assert all(item["kind"] == "supplement" for item in row["notice_sources"])


def test_checklist_and_script_are_bound_to_the_second_edition():
    source = Path(view.__file__).with_name("institution_feedback_review.html").read_text()
    revised = view.inventory_template(source)
    script = revised.split("<script>")[1].split("</script>")[0]
    assert b64encode(sha256(script.encode()).digest()).decode() in revised
    assert "autograde.review-marks.v2" in script and "decisions_sha256" in script
    assert "autograde.review-marks.v1" in source and "evidence.html" not in source
    with pytest.raises(ValueError):
        view.inventory_template(source.replace('<div class="tools">', ""))


def test_references_do_not_authorize_external_links():
    for path in ("//example.invalid/", "https://example.invalid/", "evidence/../other.html"):
        with pytest.raises(ValueError):
            view._link({path: b"input"}, path, "reference")
    result = view._link({"input.txt": b""}, "input.txt", "<unsafe>")
    assert "&lt;unsafe&gt;" in result and 'rel="noopener noreferrer"' in result

