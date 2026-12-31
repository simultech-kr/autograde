"""Offline npm origin, installed notice and packaging boundaries."""

from io import BytesIO
import json
from pathlib import Path
import sys
from zipfile import ZipFile

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import receipt_web_notices as web
    from scripts.prepare_offline_classroom import Stop
finally:
    sys.path.pop(0)


def direct():
    pin = web.digest(b"tgz")
    origin = "node_modules/next"
    source = dict(sha256=pin, integrity="sha512-example", url="https://example.invalid/next.tgz")
    raw = b"notice"
    key = f"notices/{web.digest(raw)}.txt"
    row = dict(group="npm", name="next", evidence=pin, version="16.4.6", declared="MIT", origin=origin,
               integrity=source["integrity"], review_required=False, issues=[], note="", targets=["standard/macos-arm64"],
               notices=[key], notice_sources=[dict(origin="LICENSE", kind="package", file=key)])
    tree = {"next/package.json": ["next", 1, web.digest(b"manifest")], "next/LICENSE": ["next", 2, web.digest(raw)]}
    return row, tree, {origin: source}, {key: raw}


def report():
    row, tree, locked, files = direct()
    web.compare_rows([row], tree, locked)
    return dict(release=web.RELEASE, signed=False, production_approved=False, license_review_complete=False,
                components=[row], summary=dict(packages=1, embedded=0, pending=0)), files


@pytest.mark.parametrize("part", ["tar", "lock", "origin", "notice", "kind", "native"])
def test_installed_source_must_match_kit(part):
    row, tree, locked, _ = direct()
    if part == "tar":
        row["evidence"] = web.digest(b"substitute")
    elif part == "lock":
        locked[row["origin"]]["integrity"] = "other"
    elif part == "origin":
        tree["next/package.json"][0] = "other"
    elif part == "notice":
        tree["next/LICENSE"][2] = web.digest(b"changed")
    elif part == "native":
        row["native"] = dict(manifest_sha256=tree["next/package.json"][2], native="file.node",
                             native_sha256=web.digest(b"native"))
        tree["next/file.node"] = ["next", 3, web.digest(b"swapped binary")]
    else:
        row["notice_sources"][0]["kind"] = "other"
    with pytest.raises(ValueError):
        web.compare_rows([row], tree, locked)


def test_nested_and_parent_identity_both_checked():
    row, tree, locked, _ = direct()
    entry = "next/dist/compiled/client-only/package.json"
    tree[entry] = ["next", 1, web.digest(b"nested")]
    nested = dict(group="npm-nested", origin=entry, evidence=tree[entry][2], notice_sources=[])
    web.compare_rows([row, nested], tree, locked)
    assert nested["parent_sha256"] == row["evidence"]
    with pytest.raises(ValueError, match="내장 파일이"):
        web.compare_rows([row, dict(nested, evidence=web.digest(b"different"))], tree, locked)
    with pytest.raises(ValueError, match="상위 npm"):
        web.compare_rows([row, dict(nested, parent_sha256="other")], tree, locked)


def test_semver_requires_entire_updated_subtree():
    row, tree, locked, _ = direct()
    for key, pin in web.semver.UPDATED.items():
        tree[web.layout.EMBEDDED + "/" + key] = ["next", 1, pin]
    nested = dict(group="npm-nested", origin=web.OVERRIDE, evidence=web.semver.ORIGINAL["package.json"],
                  version="7.3.2", notice_sources=[])
    web.compare_rows([row, nested], tree, locked)
    assert nested["version"] == "7.3.2"
    assert nested["effective_version"] == "7.8.6"
    assert nested["entry_sha256"] != nested["evidence"]
    tree[web.layout.EMBEDDED + "/extra.js"] = ["next", 1, web.digest(b"extra")]
    with pytest.raises(ValueError, match="semver"):
        web.compare_rows([row, nested], tree, locked)


def test_standalone_client_copy_cannot_be_replaced():
    files = {"web/client-only.json": web.encode({"compiled_files": {"package.json": "matches"}})}
    tree = {"next/dist/compiled/client-only/package.json": ["next", 1, "matches"],
            "client-only/package.json": ["client-only", 1, "other"]}
    with pytest.raises(ValueError, match="두 사본"):
        web.verify_lineage(tree, files)


def test_original_pin_and_no_links(tmp_path):
    source = tmp_path / "original"
    source.write_bytes(b"source")
    pin = web.digest(b"source")
    assert web.pinned(source, pin) == b"source"
    with pytest.raises(ValueError, match="원본"):
        web.pinned(source, web.digest(b"substitute"))
    alias = tmp_path / "link"
    alias.symlink_to(source)
    with pytest.raises(Stop):
        web.pinned(alias, pin)


def test_deterministic_text_only_package_escapes_and_fingerprints():
    data, files = report()
    data["components"][0]["name"] = "<script>alert(1)</script>"
    result = web.package(data, files)
    assert result == web.package(data, files)
    with ZipFile(BytesIO(result)) as z:
        page = z.read("START.html").decode()
        assert "<script>" not in page and "&lt;script&gt;" in page
        assert "default-src 'none'" in page
        assert json.loads(z.read("report.json")) == data
        checksums = z.read("SHA256SUMS").decode().splitlines()
        assert len(checksums) == len(z.namelist()) - 1
        for line in checksums:
            expected, key = line.split("  ")
            assert web.digest(z.read(key)) == expected
    for key in ("signed", "production_approved", "license_review_complete"):
        with pytest.raises(ValueError, match="승인"):
            web.package({**data, key: True}, files)
    with pytest.raises(ValueError, match="경로"):
        web.package(data, {**files, "notices/../../x": b"unexpected"})
    with pytest.raises(ValueError, match="근거 파일"):
        web.package(data, {})


def test_build_rebuild_and_check_do_not_overwrite(tmp_path, monkeypatch):
    monkeypatch.setattr(web, "collect", lambda *_: report())
    target = tmp_path / "review.zip"
    args = [tmp_path] * 5 + [target]
    result = web.build(*args)
    assert result == web.build(*args, check=True)
    assert result["sha256"] == web.digest(target.read_bytes())
    with pytest.raises(FileExistsError):
        web.build(*args)
    target.write_bytes(b"different")
    with pytest.raises(ValueError, match="검토본"):
        web.build(*args, check=True)
    assert target.read_bytes() == b"different"
