"""Keep the field trial reproducible, version-specific and separate from the .54 kit."""
from io import BytesIO
import json
import os
from pathlib import Path
from zipfile import ZipFile

import pytest

from scripts import build_station55 as build
from scripts import station_one_entry as launcher


@pytest.fixture
def tiny(tmp_path, monkeypatch):
    media = tmp_path.resolve() / "media"
    (media / build.SERVER).mkdir(parents=True)
    monkeypatch.setattr(build, "bundle", lambda folder: b"test-only")
    monkeypatch.setattr(build, "STATION_PIN", build.digest(b"test-only"))
    monkeypatch.setattr(build.runner, "installer", lambda archive, edition: (archive.stem[-5:], archive.name.encode()))

    def material(folder, cpu):
        return {"grader.pyz": cpu.encode(),
                **{f"wheels/demo_{i}-1-py3-none-any.whl": f"{cpu}-{i}".encode() for i in range(25)}}

    def describe(qa, cpu):
        return dict(cpu=cpu, release="R10.49.54", qa_sha256=build.station_media.digest(qa), internal_only=True)

    monkeypatch.setattr(build.station_media, "material", material)
    monkeypatch.setattr(build.station_media, "describe", describe)
    for cpu in ("amd64", "arm64"):
        qa = material(media, cpu)
        monkeypatch.setitem(build.station_media.MEDIA_PINS, cpu, build.station_media.digest(qa))
        monkeypatch.setitem(build.outer.DETAIL_PINS, cpu, build.digest(build.encode(describe(qa, cpu))))
    return media, media / "trial"


def test_rebuild_matches_all_four_and_uses_static_diagnostics(tiny, tmp_path):
    media, output = tiny
    report = build.build(media, output)
    assert report["release"] == "R10.49.55" and report["trial"] and not report["production_approved"]
    assert not report["signed"] and not report["redistribution_approved"] and not report["external_google_account_tested"]
    assert dict(report, checked=True) == build.build(media, output, True)
    assert len(report["files"]) == 4
    for row in report["files"]:
        path = output / row["file"]
        raw = path.read_bytes()
        assert len(raw) == row["size"] and build.digest(raw) == row["sha256"]
        scope = {"__name__": "test"}
        with ZipFile(BytesIO(raw)) as z:
            exec(z.read("__main__.py"), scope)
            info = json.loads(z.read("components.json"))
            assert info["release"] == report["release"] and info["cpu"] == row["cpu"]
        assert scope["ERRORS"] == launcher.ERRORS | build.GUIDANCE
        assert scope["PACK"]["file"] == row["file"] and scope["PACK"]["release"] == report["release"]
        staging = tmp_path.resolve() / path.stem
        staging.mkdir()
        launcher.unpack(path, staging, scope["PACK"])
        assert (staging / "station.pyz").read_bytes() == b"test-only"


@pytest.mark.parametrize("fault", ["station", "launcher", "grader", "detail", "late"])
def test_changed_input_stops_publication(tiny, fault, monkeypatch):
    media, output = tiny
    if fault == "station":
        monkeypatch.setattr(build, "STATION_PIN", "0" * 64)
    elif fault == "launcher":
        monkeypatch.setattr(build, "LAUNCHER_PIN", "0" * 64)
    elif fault == "grader":
        monkeypatch.setitem(build.station_media.MEDIA_PINS, "arm64", "0" * 64)
    elif fault == "detail":
        monkeypatch.setitem(build.outer.DETAIL_PINS, "arm64", "0" * 64)
    else:
        def fail(*args):
            raise ValueError("Invalid page")
        monkeypatch.setattr(build.guide, "render", fail)
    with pytest.raises(ValueError):
        build.build(media, output)
    assert not output.exists() and list(media.iterdir()) == [media / build.SERVER]


@pytest.mark.parametrize("change", ["extra", "modified", "link", "missing"])
def test_check_refuses_changes_without_overwrite(tiny, change):
    media, output = tiny
    report = build.build(media, output)
    path = output / report["files"][-1]["file"]
    if change == "extra":
        (output / "teacher.json").write_bytes(b"private")
    if change == "modified":
        path.write_bytes(b"invalid")
    if change == "link":
        os.link(path, media / "other")
    if change == "missing":
        path.unlink()
    with pytest.raises(ValueError):
        build.build(media, output, True)
    with pytest.raises(ValueError):
        build.build(media, output)
    assert output.exists()


@pytest.mark.skipif(not os.environ.get("AUTOGRADE_SOURCE_TEST_KITS"), reason="Publisher media not mounted")
def test_real_inner_bundle_is_pinned_and_has_no_other_deployment():
    media = Path(os.environ["AUTOGRADE_SOURCE_TEST_KITS"])
    reviewed = build.source(media)
    raw = build.bundle(media)
    assert build.digest(raw) == build.STATION_PIN
    with ZipFile(BytesIO(raw)) as z:
        assert b"scripts/station55_check.py" in z.read("__main__.py")
        pins = json.loads(z.read("inventory.json"))
        assert "docs/testing/assets/compact55/SHA256SUMS" in pins
        assert {p for p in pins if p.startswith("src/")} == reviewed.keys()
        for path, pin in pins.items():
            assert not path.startswith(("media/", "docs/testing/assets/compact54/"))
            if path in reviewed:
                assert z.read(path) == reviewed[path]
            else:
                assert path.endswith(".py") or path == "docs/testing/assets/compact55/SHA256SUMS"
            assert build.digest(z.read(path)) == pin
