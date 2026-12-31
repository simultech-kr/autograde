"""The trial index must never silently point at a missing, altered or different edition."""
from hashlib import sha256
import os
from pathlib import Path
import shutil

import pytest

if os.name != "posix":
    pytest.skip("The institutional media builder uses POSIX file descriptors", allow_module_level=True)

from scripts import build_evaluation_start as home


def fixture_media(tmp_path, monkeypatch, number):
    base = tmp_path.resolve()
    media = base / "media"
    media.mkdir()
    _, kits, _ = home.inventory(number)
    for name in kits:
        (media/name).mkdir()
        (media/name/"original.zip").write_bytes(name.encode())
    refs = home.Targets()
    refs.feed(home.render(number).decode())
    for dest in sorted(refs.addresses):
        path, _, anchor = dest.partition("#")
        if path:
            with (media/path).open("a") as stream:
                stream.write(f'<a href="#{anchor}">test</a>' if anchor else "binary")
    pins = base / "pins"
    pins.write_text("".join(f"{home.kit_hash(media/name)}  {name}\n" for name in kits))
    monkeypatch.setattr(home, {57: "PINS", 58: "BOARD_PINS", 59: "REFRESH_PINS", 60: "FIELD_PINS",
                              61: "ROOM_PINS"}[number], pins)
    return media


@pytest.fixture
def trial(tmp_path, monkeypatch):
    return fixture_media(tmp_path, monkeypatch, 57)


@pytest.mark.parametrize("number", [57, 58, 59, 60, 61])
def test_inventory(number):
    version, kits, pins = home.inventory(number)
    rows = pins.read_text().splitlines()
    assert version == f"R10.49.{number}"
    assert len(kits) == len(rows) == (10 if number == 60 else 11)
    for name, row in zip(kits, rows, strict=True):
        key, folder = row.split("  ")
        assert bytes.fromhex(key).hex() == key and len(key) == 64 and name == folder


def test_read_only_after_creation(trial):
    created = home.build(trial, check=False)
    assert created["sha256"] == sha256(home.render()).hexdigest()
    assert created["targets"] == 29 and not created["production_approved"] and not created["signed"]
    (trial/"unrelated").write_text("preserve")
    (trial/home.KITS[0]/".DS_Store").write_text("metadata")
    assert home.build(trial, check=True) == created
    with pytest.raises(FileExistsError):
        home.build(trial, check=False)
    assert (trial/"unrelated").read_text() == "preserve"
    (trial/home.OUTPUT).write_bytes(b"old")
    with pytest.raises(ValueError, match="제작 원본"):
        home.build(trial, check=True)


@pytest.mark.parametrize("name", home.KITS)
def test_missing_media_prevents_entry(trial, name):
    shutil.rmtree(trial/name)
    with pytest.raises(ValueError, match=name):
        home.build(trial, check=False)
    assert not (trial/home.OUTPUT).exists()


@pytest.mark.parametrize("kind", ["edit", "rename", "symlink", "hardlink", "extra", "empty", "nested", "alias"])
def test_altered_media_prevents_entry(trial, kind):
    folder = trial/home.KITS[0]
    path = folder/"original.zip"
    external = trial.parent/"outside"
    external.write_bytes(path.read_bytes())
    if kind == "edit":
        path.write_bytes(b"x" * path.stat().st_size)
    elif kind == "rename":
        path.rename(folder/"renamed.zip")
    elif kind in ("symlink", "hardlink"):
        path.unlink()
        (path.symlink_to if kind == "symlink" else path.hardlink_to)(external)
    elif kind == "extra":
        (folder/"extra.html").write_text("supplement")
    elif kind == "empty":
        (folder/"unlisted").mkdir()
    elif kind == "nested":
        (folder/"extra").symlink_to(trial.parent, target_is_directory=True)
    elif kind == "alias":
        folder.rename(trial.parent/"moved")
        folder.symlink_to(trial.parent/"moved", target_is_directory=True)
    with pytest.raises(ValueError, match=folder.name):
        home.build(trial, check=False)
    assert not (trial/home.OUTPUT).exists()


@pytest.mark.parametrize("address", [
    "https://example.org", "../wrong.html", "//example.org", "#absent",
    "Autograde-Guide-R10.49.56/START.html", "Autograde-Guide-R10.49.57/../wrong.html",
    "Autograde-Guide-R10.49.57/START.html#absent", "Autograde-Guide-R10.49.57/%2e%2e.html",
])
def test_invalid_anchor_or_target(trial, address):
    raw = home.render() + f'<a href="{address}">bad</a>'.encode()
    with pytest.raises(ValueError):
        home.check_targets(trial, raw)


@pytest.mark.parametrize("number", [56, 58.0, "58", 62, 61.0, "61", 60.0, "60", 59.0, "59", True, None])
def test_unreviewed_version_cannot_select_a_catalog(number):
    with pytest.raises(ValueError):
        home.render(number)


@pytest.mark.parametrize("number", [58, 59])
def test_board_links_and_tampering(tmp_path, monkeypatch, number):
    media = fixture_media(tmp_path, monkeypatch, number)
    result = home.build(media, check=False, number=number)
    assert result["targets"] == 32 and result["release"] == f"R10.49.{number}"
    assert not any(result[key] for key in ("production_approved", "redistribution_approved", "signed"))
    raw = (media / result["start"]).read_text()
    prior = f"R10.49.{number - 1}"
    assert "@@" not in raw and f"{prior}/" not in raw and f"{prior}에서 갱신" in raw
    for tab in ("faculty", "student", "operations"):
        assert raw.count(f'operations.html#{tab}"') == 1
    assert raw.count('operations.html#scores"') == int(number == 59)
    assert home.build(media, check=True, number=number) == result
    (media / f"Autograde-Walkthrough-R10.49.{number}/operations.html").write_text("stale")
    with pytest.raises(ValueError, match="Walkthrough"):
        home.build(media, check=True, number=number)


def test_field_trial_uses_only_current_media_and_requires_update_and_combined_review(tmp_path, monkeypatch):
    media = fixture_media(tmp_path, monkeypatch, 60)
    start = home.build(media, check=False, number=60)
    assert start["targets"] == 16 and start["kits"] == 10
    body = (media/start["start"]).read_bytes()
    assert not any(s in body for s in (b"@@", b"R10.49.59/", b"Autograde-Walkthrough-", b"Autograde-Classroom-R10."))
    assert "R10.49.59에서 갱신".encode() in body
    update = b"Autograde-Portal-Update-R10.49.60.zip"
    assert body.count(update) == 1
    for bad in [b"setup.zip", update+b"#1", b"Autograde-Portal-Update-R10.49.59.zip"]:
        with pytest.raises(ValueError):
            home.check_targets(media, body.replace(update, bad), 60)
    (media/"Autograde-Classroom-Review-R10.49.60"/"START.html").write_bytes(b"modified")
    with pytest.raises(ValueError, match="Classroom-Review"):
        home.build(media, check=True, number=60)


def test_classroom_start_links_are_pinned_and_accessible_without_scripts(tmp_path, monkeypatch):
    media = fixture_media(tmp_path, monkeypatch, 61)
    start = home.build(media, check=False, number=61)
    assert start == home.build(media, check=True, number=61)
    assert start["targets"] == 16 and start["kits"] == 11 and not start["signed"]
    page = (media / start["start"]).read_bytes()
    assert page.count(b"<section ") == 3 and b" hidden>" not in page
    assert b'href="#main"' in page and page.count(b" download>") == 3
    primary = b"Autograde-Classroom-R10.49.61-standard-ubuntu-amd64.zip"
    for replacement in [primary+b"#main", primary.replace(b"standard", b"google"), b"../setup.zip"]:
        with pytest.raises(ValueError):
            home.check_targets(media, page.replace(primary, replacement), 61)
    (media / "Autograde-Guide-R10.49.61/google.html").write_bytes(b"changed")
    with pytest.raises(ValueError, match="Guide"):
        home.build(media, check=True, number=61)


@pytest.mark.parametrize("number", [57, 58, 59, 60, 61])
def test_internal_copy_omits_unrelated_material_and_refuses_reruns(tmp_path, monkeypatch, number):
    from scripts.check_institution_release import copy_evaluation

    media = fixture_media(tmp_path, monkeypatch, number)
    original = home.build(media, check=False, number=number)
    _, kits, _ = home.inventory(number)
    (media / "private.csv").write_text("unrelated")
    (media / kits[2] / ".DS_Store").write_bytes(b"metadata")
    (media / "other").mkdir()
    output = media.parent / "trial copy"
    report = copy_evaluation(media, number, output)
    assert {p.name for p in output.iterdir()} == {*kits, original["start"]}
    assert not list(output.rglob(".DS_Store"))
    assert report["internal_only"] and report["kits"] == len(kits)
    assert report["bytes"] == sum(p.stat().st_size for p in output.rglob("*") if p.is_file())
    assert home.build(output, check=True, number=number) == original
    for bad in (output, media / "nested"):
        with pytest.raises(ValueError):
            copy_evaluation(media, number, bad)
    assert (media / "private.csv").read_text() == "unrelated"
    assert home.build(output, check=True, number=number) == original


def test_copy_does_not_publish_files_changed_during_transfer(trial, monkeypatch):
    from scripts.check_institution_release import copy_evaluation

    home.build(trial, check=False)
    entries = home.kit_entries
    output = trial.parent / "interrupted"
    calls = 0

    def race(folder):
        nonlocal calls
        calls += 1
        if calls == 12:
            (folder / "original.zip").write_bytes(b"edited")
        yield from entries(folder)

    monkeypatch.setattr(home, "kit_entries", race)
    with pytest.raises(ValueError, match="Classroom"):
        copy_evaluation(trial, 57, output)
    assert calls > 11 and not output.exists()
    assert not list(trial.parent.glob(".ag-receive-*"))


@pytest.mark.parametrize("number", [57, 58, 59, 60, 61])
def test_real_media(number):
    if "AUTOGRADE_SOURCE_TEST_KITS" not in os.environ:
        pytest.skip("Optional original release media")
    assert home.build(Path(os.environ["AUTOGRADE_SOURCE_TEST_KITS"]), check=True, number=number)["kits"] == (
        10 if number == 60 else 11)
