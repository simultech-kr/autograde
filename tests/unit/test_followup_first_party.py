"""Read offline trial media, never run the server or import its wheel."""
from io import BytesIO
import json
import os
from pathlib import Path
import re
from zipfile import ZipFile

import pytest

from scripts.build_compact_portal import encode
from scripts.portal_followup import first_party as app


ROOT = Path(__file__).resolve().parents[2]
MEDIA = Path(os.environ.get("AUTOGRADE_SOURCE_TEST_KITS", ROOT.parent / "output")).resolve()


@pytest.fixture(scope="module")
def media():
    if "AUTOGRADE_SOURCE_TEST_KITS" not in os.environ and not (MEDIA / app.for_number(54).review).exists():
        pytest.skip("Supply both .53 and .54 offline trial and review kits")
    return MEDIA


@pytest.fixture(scope="module")
def result(media):
    return app.collect(media)


@pytest.fixture(scope="module")
def accounts(media):
    if "AUTOGRADE_SOURCE_TEST_KITS" not in os.environ and not (media / app.for_number(55).review).exists():
        pytest.skip("Supply both .54 and .55 offline trial and review kits")
    return app.collect(media, number=55)


def test_previous_attachment_still_matches_the_issued_bytes(result):
    assert app.digest(encode(result)) == "58a19f9aa81d89f1ac32059e411636ecbf8026cdd878c89430f66c1999d4ae19"


def test_account_attachment_tracks_the_new_module_and_all_installers(accounts):
    assert (accounts["previous_release"], accounts["release"]) == ("R10.49.54", "R10.49.55")
    assert set(accounts["releases"]) == {"R10.49.54", "R10.49.55"}
    before = accounts["releases"]["R10.49.54"]
    after = accounts["releases"]["R10.49.55"]
    assert before["wheel"]["sha256"] == app.for_number(54).release.WHEEL == accounts["previous_wheel_sha256"]
    release = app.for_number(55).release
    assert after["wheel"]["sha256"] == release.WHEEL == accounts["wheel_sha256"]
    assert len(after["installers"]) == 6
    assert {r["file"]: r["sha256"] for r in [*after["installers"].values(), after["update"]]} == app.catalog.expected(55)
    for profile, installer in after["installers"].items():
        edition, target = profile.split("/")
        server = after["update"]["servers"][edition]
        assert installer["file"] == app.catalog.install(edition, target, 55)
        assert installer["server_sha256"] == server["sha256"] == release.ARCHIVES[edition]
        assert server["source_files"] == 434 and server["verified_files"] == (447 if edition == "google" else 446)
    assert after["wheel"]["matched_source_files"] == 276 and after["wheel"]["record_verified_files"] == 280
    a, b = before["wheel"]["member_sha256"], after["wheel"]["member_sha256"]
    added = "autograde/instructor_account_history.py"
    assert b.keys() - a.keys() == {added} and a.keys() <= b.keys()
    assert b[added] == "cbd27309bb99466662b70997be2d05b16cc1b3c3a35810230218b650f8356153"
    delta = accounts["comparison"]
    assert delta["same_metadata"] and delta["same_version"] and delta["unchanged_members"] == 274
    assert delta["added_members"] == [added] and delta["removed_members"] == []
    assert set(delta["changed_payload_members"]) == {
        "autograde/instructor_account_web.py", "autograde/instructor_navigation.py",
        "autograde/instructor_sessions.py", "autograde/operations_portal.py", "autograde/platform_http.py",
    }
    assert set(delta["changed_metadata_members"]) == {app.INFO + "RECORD"}
    assert delta["changed_metadata_members"] | delta["changed_payload_members"] == {
        name: {"previous_sha256": a[name], "sha256": b[name]}
        for name in a.keys() & b.keys() if a[name] != b[name]
    }
    assert not any(accounts[k] for k in ("signed", "license_review_complete", "production_approved",
                                        "redistribution_approved", "producer_build_attested", "ownership_verified"))


def test_updated_server_has_the_reviewed_ide_changes_and_no_missing_programs(media):
    if "AUTOGRADE_SOURCE_TEST_KITS" not in os.environ and not (media / app.for_number(61).review).exists():
        pytest.skip("Supply the .60 and .61 installation and review kits")
    record = app.collect(media, number=61)
    delta = record["comparison"]
    assert len(delta["changed_payload_members"]) == 22
    assert delta["added_members"] == ["autograde/backup_checkpoints.py", "autograde/backup_extensions.py",
                                     "autograde/backup_ide_health.py", "autograde/instructor_course_opening.py"]
    assert delta["same_metadata"] and not delta["removed_members"] and delta["unchanged_members"] == 264
    assert record["production_approved"] is False and record["ownership_verified"] is False


@pytest.mark.parametrize("number", [53, 62, 61.0, "61", 60.0, "60", 59.0, "59", 55.0, 56.0, 57.0, 58.0, "55", "56", "57", "58", True, None])
def test_unreviewed_or_ambiguous_pairs_fail_before_any_file_read(tmp_path, number, monkeypatch):
    monkeypatch.setattr(app, "_release", lambda *args: pytest.fail("unreviewed input read"))
    with pytest.raises(ValueError):
        app.collect(tmp_path, number=number)


@pytest.mark.parametrize("change", ["missing_history", "extra", "removed", "other_change", "record_unchanged"])
def test_account_comparison_rejects_an_unexpected_wheel_delta(accounts, change, tmp_path, monkeypatch):
    # Test the comparison itself independently of prior ZIP and RECORD authentication.
    reports = json.loads(json.dumps(accounts["releases"]))
    old, new = (reports[f"R10.49.{n}"]["wheel"]["member_sha256"] for n in (54, 55))
    if change == "missing_history":
        del new["autograde/instructor_account_history.py"]
    elif change == "extra":
        new["autograde/additional_file.py"] = "0" * 64
    elif change == "removed":
        del new["autograde/instructor_browser.py"]
    elif change == "other_change":
        new["autograde/instructor_browser.py"] = "0" * 64
    else:
        new[app.INFO + "RECORD"] = old[app.INFO + "RECORD"]
    monkeypatch.setattr(app, "_release", lambda media, board: reports[board.version])
    with pytest.raises(ValueError, match="변경 범위"):
        app.collect(tmp_path, number=55)


def test_every_installer_matches_its_update_and_wheel(result):
    assert (result["id"], result["name"], result["version"]) == ("component-0261", "school-autograde", "0.1.0")
    assert set(result["releases"]) == {"R10.49.53", "R10.49.54"}
    for n in (53, 54):
        board = app.for_number(n)
        report = result["releases"][board.version]
        assert report["review_sha256"] == board.review_sha256
        update, installers, wheel = report["update"], report["installers"], report["wheel"]
        assert len(installers) == 6 and set(update["servers"]) == {"standard", "google"}
        assert {r["file"]: r["sha256"] for r in [*installers.values(), update]} == app.catalog.expected(n)
        for profile, row in installers.items():
            edition, target = profile.split("/")
            server = update["servers"][edition]
            assert row["file"] == app.catalog.install(edition, target, n)
            assert server["sha256"] == row["server_sha256"] == board.release.ARCHIVES[edition]
            assert server["modified"] is True and server["source_files"] == 433
            # The Google edition also ships its operator guide outside the source manifest.
            assert server["verified_files"] == (446 if edition == "google" else 445)
        assert wheel["sha256"] == board.release.WHEEL
        members = wheel["member_sha256"]
        assert len(members) == 280 and wheel["record_verified_files"] == 279
        assert wheel["matched_source_files"] == 275
        assert members[app.INFO + "METADATA"] == wheel["metadata_sha256"]
        assert members[app.INFO + "RECORD"] == wheel["record_sha256"]
        assert wheel["entry_points"] == 8 and wheel["declared_dependencies"] == 12
        assert wheel["license_declared"] is False and wheel["bundled_license_files"] == 0
        assert all(not Path(name).is_absolute() and ".." not in Path(name).parts
                   and re.fullmatch("[0-9a-f]{64}", pin) for name, pin in members.items())


def test_adjacent_releases_are_not_inferred_from_version_or_old_board_reference(result):
    old, new = (result["releases"][f"R10.49.{n}"]["wheel"] for n in (53, 54))
    assert result["previous_wheel_sha256"] == old["sha256"] != new["sha256"] == result["wheel_sha256"]
    comparison = result["comparison"]
    assert comparison["same_version"] and comparison["same_metadata"]
    assert old["metadata_sha256"] == new["metadata_sha256"]
    assert comparison["unchanged_members"] == 277
    assert not comparison["added_members"] and not comparison["removed_members"]
    assert set(comparison["changed_payload_members"]) == {"autograde/instructor_browser.py", "autograde/web_tokens.css"}
    assert set(comparison["changed_metadata_members"]) == {app.INFO + "RECORD"}
    for name, pins in (comparison["changed_metadata_members"] | comparison["changed_payload_members"]).items():
        assert pins == {"previous_sha256": old["member_sha256"][name], "sha256": new["member_sha256"][name]}
        assert pins["previous_sha256"] != pins["sha256"]


def test_json_reproducible_without_cache_or_local_paths(media, result, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("AUTOGRADE_FOLLOWUP_CACHE", str(tmp_path / "missing"))
    repeated = app.collect(media)
    assert json.dumps(repeated) == json.dumps(result)
    assert json.loads(json.dumps(repeated)) == result
    assert not any(result[k] for k in ("signed", "license_review_complete", "production_approved",
                                      "redistribution_approved", "producer_build_attested", "ownership_verified"))
    text = json.dumps(result, ensure_ascii=False)
    for marker in (str(media), "/Users/", "/home/", "file://", "https://", "def ", "import ", "Requires-Dist:",
                   "[console_scripts]", "source_commit_time", "generated_at"):
        assert marker not in text
    assert not list(tmp_path.iterdir())


def test_incorrect_review_pin_stops_before_zip_processing(tmp_path, monkeypatch):
    board = app.for_number(53)
    root = tmp_path.resolve() / board.review
    root.mkdir()
    (root / (board.review + ".zip")).write_bytes(b"not a review")
    monkeypatch.setattr(app.ev, "ZipFile", lambda *_: pytest.fail("unverified ZIP opened"))
    with pytest.raises(ValueError, match="지문"):
        app.collect(tmp_path.resolve())


def test_server_fingerprint_precedes_tar_parsing(monkeypatch):
    monkeypatch.setattr(app.tarfile, "open", lambda *a, **kw: pytest.fail("unverified TAR opened"))
    with pytest.raises(ValueError, match="서버 지문"):
        app._server(b"not a tarball", app.for_number(54), "standard")


@pytest.fixture(scope="module")
def sample(media):
    board = app.for_number(54)
    pins = app.catalog.expected(54)
    with app.ev.original(media, board.release.UPDATE, pins, 54) as kit:
        files, _ = app._server(kit.read("server/standard.tar.gz"), board, "standard")
    return files, app._review(media, board, pins)


@pytest.mark.parametrize("change", ["source", "absent", "unexpected", "project", "metadata", "record"])
def test_mismatch_after_archive_check_is_rejected(sample, change):
    original, metadata = sample
    files = dict(original)
    path = "autograde/instructor_browser.py"
    if change == "source":
        files[app.SOURCE + path] += b"\n"
    elif change == "absent":
        del files[app.SOURCE + path]
    elif change == "unexpected":
        files[app.SOURCE + "autograde/unlisted.py"] = b""
    elif change == "project":
        project = "source/pyproject.toml"
        files[project] = files[project].replace(b"pyjevsim==2.1.1", b"pyjevsim==2.1.0")
    elif change == "metadata":
        metadata += b"\n"
    elif change == "record":
        buf = BytesIO()
        with ZipFile(BytesIO(files[app.WHEEL])) as source, ZipFile(buf, "w") as altered:
            for entry in source.infolist():
                body = source.read(entry)
                altered.writestr(entry, body + b"\n" if entry.filename == path else body)
        files[app.WHEEL] = buf.getvalue()
        files[app.SOURCE + path] += b"\n"  # Even a matching source cannot excuse an invalid RECORD.
    with pytest.raises(ValueError, match="RECORD" if change == "record" else None):
        app._wheel(files, metadata)
