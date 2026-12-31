"""The fresh .62 archive must match the reviewed server, current verifier and stated host."""
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import sys
from zipfile import ZipFile

import pytest

from scripts import build_classroom62 as kit
from scripts import check_institution_release as audit
from scripts.check_ide_supply_delta import _index
from scripts.receipt_source import institution

pytestmark = pytest.mark.skipif(os.name != "posix", reason="Offline publishing uses POSIX file handles")


@pytest.fixture(scope="module")
def media():
    if "AUTOGRADE_SOURCE_TEST_KITS" not in os.environ:
        pytest.skip("Set AUTOGRADE_SOURCE_TEST_KITS to the original media to test assembly")
    return Path(os.environ["AUTOGRADE_SOURCE_TEST_KITS"]).resolve(strict=True)


def test_exact_received_catalog_names_sizes_and_pins():
    raw = kit.DELIVERY.read_bytes()
    assert sha256(raw).hexdigest() == kit.DELIVERY_PIN
    names = {kit.filename(t, e) for t in kit.TARGETS for e in kit.EDITIONS}
    assert len(names) == len(json.loads(raw)["artifacts"]) == 6
    for name in names:
        row = kit.base.delivery._select(raw, name, "institution")
        assert row["release"] == "R10.49.62" and row["size"] < 200 << 20
        assert len(row["chunks"]) == (row["size"] + (8 << 20) - 1) // (8 << 20)
        with pytest.raises(ValueError):
            kit.approved_bytes(dict(row, bytes=row["size"], sha256="0" * 64))


@pytest.mark.parametrize("target", kit.TARGETS)
@pytest.mark.parametrize("edition", kit.EDITIONS)
def test_catalog_matches_every_selected_installation_without_publishing(media, target, edition):
    files = kit.assemble(media, target, edition)
    row = kit.describe(target, edition, files)
    kit.approved_bytes(row)
    assert row["target"] == target and row["edition"] == edition and len(row["members"]) == len(files) == 19
    assert row["server_sha256"] == _index(kit.release, {})[row["server"].removeprefix("server/")]
    for name, pin in kit.TOOLS.items():
        assert row["members"]["server/" + name] == pin
    assert row["seats_release"] == kit.base.VERSION and "seats/" + kit.SEATS + ".pyz" in files
    assert files["SHA256SUMS"] == kit.common.sums(files)
    for prefix in ("seats/", "server/"):
        sub = {name.removeprefix(prefix): raw for name, raw in files.items() if name.startswith(prefix)}
        assert sub["SHA256SUMS"] == kit.common.sums(sub)
    with ZipFile(BytesIO(files[row["server"]])) as archive:
        assert sha256(archive.read("server.tar.gz")).hexdigest() == kit.release.ARCHIVES[edition]
        for name in ("NOTICES.txt", "review.json"):
            assert files["server/" + name] == archive.read(name)
    files["classroom/START.html"] += b" "
    with pytest.raises(ValueError):
        kit.approved_bytes(kit.describe(target, edition, files))


@pytest.mark.parametrize("bad", ("ubuntu-x64", "linux-arm64", "windows-amd64", "ubuntu-amd64/..", ""))
def test_wrong_target_never_touches_output(tmp_path, bad):
    dest = tmp_path / "new"
    with pytest.raises(ValueError):
        kit.build(tmp_path, dest, bad, "standard")
    assert not dest.exists()


def test_selected_pinned_inputs_are_never_overwritten_or_executed(tmp_path, monkeypatch):
    root = tmp_path.resolve()
    monkeypatch.setattr(kit, "assemble", lambda *args: pytest.fail("should reject before reading archive"))
    for name in kit.PROTECTED:
        protected = root / name
        protected.mkdir()
        with pytest.raises(ValueError):
            kit.build(root, protected / "child", "macos-arm64", "google")
        assert not list(protected.iterdir())
    raw = root / kit.HELPER / (kit.HELPER + ".zip")
    raw.write_bytes(b"untrusted outer archive")
    with pytest.raises(ValueError):
        kit.server_files(root, "macos-arm64", "google")
    assert raw.read_bytes() == b"untrusted outer archive"


@pytest.mark.parametrize("stop", ["tests", "media", "verifier", None])
def test_catalog_only_clears_private_work_after_second_comparison(tmp_path, monkeypatch, stop):
    parent = tmp_path.resolve()
    source, output = parent / "original", parent / "results"
    source.mkdir()
    reference = source / "keep"
    reference.write_bytes(b"original")
    ran = []

    def checks(project, media, work, modules):
        assert project == kit.ROOT and media == source and "qa_run" in modules
        (work / "tests.log").write_bytes(b"results")
        (work / "link").symlink_to(reference)
        ran.append(work)
        if stop == "tests":
            raise kit.CalledProcessError(1, ["pytest"])
        return 1

    def catalog(media):
        return {"archives": [{"name": "kit", "sha256": "edited" if ran and stop == "media" else "original"}]}

    monkeypatch.setattr(kit.qa_run, "run_tests", checks)
    monkeypatch.setattr(kit, "check_catalog", catalog)
    monkeypatch.setattr(kit, "receiver", lambda: b"changed" if ran and stop == "verifier" else b"html")
    args = ["--media", str(source), "--regression", str(output)]
    with pytest.raises(SystemExit) as invalid:
        kit.main(args)
    assert invalid.value.code == 2 and not output.exists()
    args.append("--catalog")
    if stop:
        with pytest.raises(SystemExit) as failure:
            kit.main(args)
        assert failure.value.code == 1 and (ran[0] / "tests.log").read_bytes() == b"results"
        assert not (output / "summary.json").exists()
    else:
        kit.main(args)
        assert not ran[0].exists()
        result = json.loads((output / "summary.json").read_bytes())
        assert result["scratch_removed"] and result["temporary_file_bytes"] == len(b"results")
        assert result["archives"] == {"kit": "original"} and not result["production_approved"]
    with pytest.raises(SystemExit):
        kit.main(args)
    assert len(ran) == 1 and reference.read_bytes() == b"original"


def test_independent_verifier_never_replaces_or_repairs_files(tmp_path):
    page = tmp_path.resolve() / "check.html"
    original = kit.screen(page)
    assert kit.screen(page, check=True) == dict(original, checked=True)
    assert original["sha256"] == institution.CLASSROOM_PAGE
    assert kit.DELIVERY_PIN.encode() in page.read_bytes()
    with pytest.raises(FileExistsError):
        kit.screen(page)
    page.write_bytes(b"user modified")
    with pytest.raises(ValueError):
        kit.screen(page, check=True)
    assert page.read_bytes() == b"user modified"
    linked = page.parent / "linked"
    linked.symlink_to(page.parent, target_is_directory=True)
    for dest in (linked / "new.html", page.with_suffix(".zip")):
        with pytest.raises(ValueError):
            kit.screen(dest)
        assert not dest.exists()


@pytest.mark.parametrize("arguments", [
    ["--release", "61"], ["--release", "62", "--internal-copy", "new"],
])
def test_read_only_check_cannot_create_files_or_change_other_versions(monkeypatch, tmp_path, arguments):
    monkeypatch.setattr(sys, "argv", ["check", "--media", str(tmp_path), *arguments,
                                    "--check-classroom", "ubuntu-arm64", "standard", "folder", "screen.html"])
    monkeypatch.setattr(audit, "verify", lambda *a, **kw: pytest.fail("invalid combination should exit first"))
    with pytest.raises(SystemExit) as error:
        audit.main()
    assert error.value.code == 2 and not list(tmp_path.iterdir())


def test_changed_selection_does_not_publish_a_truncated_archive(media, tmp_path, monkeypatch):
    output = tmp_path.resolve() / "fresh"
    write = kit.common.output_zip

    def damaged(path, files):
        write(path, files)
        with path.open("r+b") as stream:
            stream.truncate(32)

    monkeypatch.setattr(kit.common, "output_zip", damaged)
    with pytest.raises((ValueError, kit.BadZipFile)):
        kit.build(media, output, "macos-arm64", "standard")
    assert not output.exists() and not list(output.parent.iterdir())
