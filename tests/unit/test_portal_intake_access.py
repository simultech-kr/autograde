"""Release boundaries for the institution receiver, separate from its seven signed targets."""
from base64 import b64encode
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import re
import sys
from zipfile import ZipFile

import pytest

if sys.platform not in {"darwin", "linux"}:
    pytest.skip("Institution signing and receiving use POSIX", allow_module_level=True)

from scripts import build_portal_intake as builder, build_server_operations
from scripts.portal_intake import catalog, intake, notices
from scripts.portal_update import access_release


MEDIA = Path(os.environ.get("AUTOGRADE_SOURCE_TEST_KITS", builder.ROOT.parent / "output")).resolve()
KITS = {
    52: "1797ab5ead7614afab92b9149d995d4e62a4bc35d9dbf0dfdf6052e5c742991b",
    53: "578d612a6623b0218ce25b48cd095ce296f59ef376d2c66d73049ebc0dc46d3f",
    54: "11412a00a9093e6a76d43811582a5ecb3c03250bd646b0085424e3ebf88dbc9a",
    55: "dec6ee6112190881d03868addbebe0f346fee91ed55ae6109923b59bd4a88850",
}


def test_shared_cli_and_browser_embed_one_release():
    raw = builder.manifest(53)
    assert sha256(raw).hexdigest() == catalog.manifest_pin(53) != intake.PIN
    assert len(catalog.names(53)) == 7 and catalog.names(53).isdisjoint(catalog.names())
    assert catalog.expected(53) == access_release.DELIVERIES
    for name, pin in catalog.expected(53).items():
        row = catalog.selected(raw, name, 53)
        assert row["sha256"] == pin and row["release"] == access_release.VERSION
        assert catalog.source(MEDIA, name, 53).name == name
    page = builder.screen(raw, 53)
    assert b64encode(raw) in page and b"connect-src 'none'" in page
    assert "R10.49.52에서 같은 계정 방식의 R10.49.53으로 갱신" in page.decode()
    for tag in ("style", "script"):
        block, = re.findall(f"<{tag}>(.*?)</{tag}>".encode(), page, re.S)
        assert b"'sha256-" + b64encode(sha256(block).digest()) + b"'" in page
    with ZipFile(BytesIO(builder.terminal(raw, 53))) as cli:
        assert b64encode(raw) in cli.read("__main__.py")
        assert catalog.manifest_pin(53).encode() in cli.read("intake.py")
        assert intake.PIN.encode() not in cli.read("intake.py")
        assert "기존 .52를 .53으로 갱신" in cli.read("intake.py").decode()


def test_account_release_receiver_pins_operator_guide_and_original_rollback_kit():
    raw = builder.manifest(55)
    assert set(catalog.expected(55)) == catalog.names(55)
    assert sha256(raw).hexdigest() == catalog.manifest_pin(55)
    page = builder.screen(raw, 55)
    assert b64encode(raw) in page and b"connect-src 'none'" in page
    assert "R10.49.54에서 같은 계정 방식의 R10.49.55로 갱신" in page.decode()
    guide = builder.render("README.md", 55).decode()
    assert ".55 갱신에 성공하면" in guide and ".54로 복귀하면" in guide
    assert ".53" not in guide and "__SHA256__" not in guide
    for name, pin in builder.operator_files(55).items():
        assert f"{pin}  {name}" in guide
    with ZipFile(BytesIO(builder.terminal(raw, 55))) as cli:
        assert "기존 .54를 .55로 갱신" in cli.read("intake.py").decode()
        assert catalog.manifest_pin(55).encode() in cli.read("intake.py")


def test_new_institution_receiver_keeps_standalone_guidance_in_sync():
    raw = builder.manifest(54)
    assert set(catalog.expected(54)) == catalog.names(54)
    assert sha256(raw).hexdigest() == catalog.manifest_pin(54)
    page = builder.screen(raw, 54)
    assert b64encode(raw) in page and b"connect-src 'none'" in page
    assert "R10.49.53에서 같은 계정 방식의 R10.49.54로 갱신" in page.decode()
    assert b"max-width:53rem" in page and b"R10.49.52" not in page
    guide = builder.render("README.md", 54).decode()
    assert ".54 갱신에 성공하면" in guide and ".53으로 복귀하면" in guide
    assert ".52" not in guide and "__SHA256__" not in guide
    for name, pin in builder.operator_files(54).items():
        assert f"{pin}  {name}" in guide and name.encode() not in raw


@pytest.mark.parametrize("release,other", [(a, b) for a in KITS for b in KITS if a != b])
def test_no_manifest_or_artifact_can_cross_the_release_boundary(release, other, tmp_path):
    raw = builder.manifest(release)
    name = catalog.update(other)
    with pytest.raises(ValueError):
        catalog.source(tmp_path, name, release)
    with pytest.raises(ValueError):
        catalog.selected(raw, name, release)
    with pytest.raises(ValueError):
        catalog.selected(raw + b"\n", catalog.update(release), release)
    with pytest.raises(ValueError):
        builder.stage(tmp_path, tmp_path / "out", name, None, None, None, release=release)
    assert not list(tmp_path.iterdir())
    for make in (builder.terminal, builder.screen):
        with pytest.raises(ValueError):
            make(raw, other)
    with pytest.raises(ValueError):
        notices.build(tmp_path, tmp_path / name, release=release)


@pytest.mark.parametrize("options", [["--release", "51"], ["--release", "52", "--release", "53"]])
def test_ambiguous_or_unsupported_publisher_inputs_fail_before_reading(tmp_path, options):
    with pytest.raises(SystemExit) as exc:
        builder.main(["prepare", *options, "--media", str(tmp_path), "--output", str(tmp_path / "out")])
    assert exc.value.code == 2 and not list(tmp_path.iterdir())


def test_operator_reproduces_the_original_independent_kit_and_fails_closed(tmp_path, monkeypatch):
    output = tmp_path.resolve() / "operator"
    build_server_operations.build(output, release_number=53)
    original = (output / builder.OPERATIONS).read_bytes()
    assert builder.operator_zip() == original
    assert sha256(original).hexdigest() == catalog.OPERATOR_ZIP_PIN
    guide = builder.render("README.md", 53).decode()
    assert catalog.OPERATOR_ZIP_PIN in guide and builder.OPERATIONS in guide
    assert ".53 갱신에 성공하면" in guide and ".52로 복귀하면" in guide
    assert builder.OPERATIONS.encode() not in builder.manifest(53)
    monkeypatch.setattr(catalog, "OPERATOR_ZIP_PIN", "0" * 64)
    with pytest.raises(ValueError, match="운영 도구"):
        builder.operator_zip()


def test_offline_rebuild_is_isolated_from_the_signed_list_and_refuses_changed_tools(tmp_path, monkeypatch):
    from scripts.portal_compact import rebuild
    guide = builder.render("README.md", 53).decode()
    assert catalog.REBUILD_PIN in guide and "__SHA256__" not in guide
    assert "python3.12 -ISB Autograde-Rebuild.pyz" in guide and "--kits /absolute/new-directory" in guide
    assert "--previous /absolute/Autograde-Compact-standard-ubuntu-amd64.zip" in guide
    assert f"--update /absolute/{catalog.update(53)}" in guide
    assert builder.REBUILD.encode() not in builder.manifest(53)
    assert builder.REBUILD.encode() not in builder.render("README.md")
    monkeypatch.setattr(rebuild, "build", lambda media: b"unexpected")
    with pytest.raises(ValueError, match="재구성 도구"):
        builder.rebuild_tool(tmp_path.resolve())


@pytest.mark.parametrize("release", list(KITS))
def test_pinned_kit_and_notice_profiles_from_real_media(release, tmp_path):
    update = catalog.source(MEDIA, catalog.update(release), release)
    if not update.is_file() and "AUTOGRADE_SOURCE_TEST_KITS" not in os.environ:
        pytest.skip(f"Supply the .{release} combined media via AUTOGRADE_SOURCE_TEST_KITS")
    output = tmp_path.resolve() / "receiver"
    report = builder.prepare(MEDIA, output, release=release)
    version = catalog.version(release)
    assert report["files"][f"Autograde-Intake-{version}.zip"] == KITS[release]
    assert report["artifacts"] == 7 and report["signed"] is False and report["production_approved"] is False
    assert (output / builder.operator_name(release)).is_file() is (release >= 53)
    assert (output / builder.REBUILD).is_file() is (release >= 53)
    with ZipFile(output / f"Autograde-Notices-{version}.zip") as evidence:
        index = json.loads(evidence.read("index.json"))
        assert index["release"] == version
        assert len(index["review_ids"]) == 43 and len(index["common_ids"]) == 29
        assert len(index["profiles"]) == 6
        assert {row["installer"]: row["installer_sha256"] for row in index["profiles"]} | {
            index["update"]: index["update_sha256"]
        } == catalog.expected(release)
    if release >= 53:
        assert report["files"][builder.REBUILD] == builder.operator_files(release)[builder.REBUILD]
        with ZipFile(output / builder.REBUILD) as helper:
            index = json.loads(helper.read("index.json"))
            assert len(index["kits"]) == 6 and index["update"] == catalog.expected(release)[catalog.update(release)]
        assert builder.prepare(MEDIA, output, release=release, check=True) == dict(report, checked=True)
        (output / builder.operator_name(release)).write_bytes(b"changed")
        with pytest.raises(ValueError):
            builder.prepare(MEDIA, output, release=release, check=True)
