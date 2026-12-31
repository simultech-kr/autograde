"""Offline publisher checks for the four .54 classroom rehearsal programs."""
import ast
from hashlib import file_digest, sha256
from io import BytesIO
import json
import os
from pathlib import Path
import sys
from zipfile import ZIP_STORED, ZipFile

import pytest

if sys.platform not in ("darwin", "linux"):
    pytest.skip("The offline builder uses POSIX file guards", allow_module_level=True)

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
try:
    from scripts import build_station_one as builder
finally:
    sys.path.pop(0)

SERVER = "Autograde-Server-R10.49.54"
TOOL = "Autograde-Station-R10.49.54"
FIELD = builder.station.FIELD
PROFILES = [(cpu, ed) for cpu in ("amd64", "arm64") for ed in ("standard", "google")]


def _pin(data):
    return sha256(data).hexdigest()


def _sumfile(path):
    with path.open("rb") as f:
        return file_digest(f, "sha256").hexdigest()


def _published(path):
    entries = (ROOT / "docs/testing/assets" / path).read_text().splitlines()
    return {name: pin for pin, name in (line.split("  ") for line in entries)}


def _server(cpu, edition):
    return f"{SERVER}-{edition}-ubuntu-{cpu}.zip"


@pytest.fixture
def inputs(tmp_path, monkeypatch):
    """Tiny trusted samples exercise staging and --check without allocating a full kit."""
    media = tmp_path.resolve() / "inputs"
    for directory in (TOOL, SERVER, FIELD):
        (media / directory).mkdir(parents=True)
    station = media / TOOL / (TOOL + ".pyz")
    station.write_bytes(b"test station")
    monkeypatch.setattr(builder, "STATION_PIN", _sumfile(station))
    for cpu, edition in PROFILES:
        name = _server(cpu, edition)
        (media / SERVER / name).write_bytes(name.encode())
        monkeypatch.setitem(builder.station.release.DELIVERIES, name, _pin(name.encode()))

    def subset(_, cpu):
        wheels = {f"wheels/sample{i}-1-py3-none-any.whl": f"{cpu}-{i}".encode() for i in range(25)}
        return {"grader.pyz": cpu.encode(), **wheels}

    def describe(files, cpu):
        return {"cpu": cpu, "qa_sha256": builder.station_media.digest(files), "release": builder.VERSION}

    monkeypatch.setattr(builder.station_media, "material", subset)
    monkeypatch.setattr(builder.station_media, "describe", describe)
    for cpu in ("amd64", "arm64"):
        qa = subset(media, cpu)
        monkeypatch.setitem(builder.station_media.MEDIA_PINS, cpu, builder.station_media.digest(qa))
        monkeypatch.setitem(builder.DETAIL_PINS, cpu, _pin(builder.encode(describe(qa, cpu))))
    return media, tmp_path.resolve() / "output"


def test_cli_rebuilds_exact_inventory_and_never_writes_when_checking(inputs, capsys, monkeypatch):
    media, output = inputs
    args = ["--media", str(media), "--output", str(output)]
    builder.main(args)
    created = json.loads(capsys.readouterr().out)
    assert created.pop("checked") is False
    assert created.pop("checksums_sha256") == _sumfile(output / "SHA256SUMS")
    assert created == json.loads((output / "manifest.json").read_bytes())
    assert created["trial"] and all(created[k] is False for k in (
        "signed", "external_google_account_tested", "production_approved", "license_review_complete",
        "redistribution_approved", "full_sbom"))
    assert len(created["files"]) == 4
    assert {(r["cpu"], r["edition"]) for r in created["files"]} == set(PROFILES)
    expected = {row["file"] for row in created["files"]} | {
        "START.html", "components-amd64.json", "components-arm64.json", "manifest.json"}
    assert sorted(p.name for p in output.iterdir()) == sorted(expected | {"SHA256SUMS"})
    assert (output / "SHA256SUMS").read_text() == "".join(
        f"{_sumfile(output / name)}  {name}\n" for name in sorted(expected))
    guide = (output / "START.html").read_text()
    assert all(r["file"] in guide and r["sha256"] in guide for r in created["files"])
    monkeypatch.setattr(builder.receive, "_write", lambda *_: pytest.fail("check attempted a write"))
    builder.main([*args, "--check"])
    assert json.loads(capsys.readouterr().out) == dict(
        created, checked=True, checksums_sha256=_sumfile(output / "SHA256SUMS"))


@pytest.mark.parametrize("fault", ["guide", "extra", "removed", "hardlink", "link", "directory", "root", "resealed"])
def test_check_refuses_mixed_or_modified_folder(inputs, fault, capsys):
    media, output = inputs
    report = builder.build(media, output)
    kit = output / report["files"][0]["file"]
    if fault == "guide":
        (output / "START.html").write_bytes(b"replacement")
    elif fault == "extra":
        (output / "README.old").write_bytes(b"not part of the kit")
    elif fault == "removed":
        (output / "components-arm64.json").unlink()
    elif fault == "hardlink":
        (media / "copy").hardlink_to(kit)
    elif fault == "link":
        kit.symlink_to(kit.rename(media / "copy"))
    elif fault == "directory":
        kit.unlink()
        kit.mkdir()
    elif fault == "root":
        output.symlink_to(output.rename(media / "copy"), target_is_directory=True)
    else:
        # A supplied manifest and SHA256SUMS agreeing with a replacement cannot bless it.
        kit.write_bytes(b"replacement")
        manifest = json.loads((output / "manifest.json").read_bytes())
        manifest["files"][0].update(size=kit.stat().st_size, sha256=_sumfile(kit))
        (output / "manifest.json").write_bytes(builder.encode(manifest))
        (output / "SHA256SUMS").write_text("".join(
            f"{_sumfile(p)}  {p.name}\n" for p in sorted(output.iterdir()) if p.name != "SHA256SUMS"))
    with pytest.raises(SystemExit) as err:
        builder.main(["--media", str(media), "--output", str(output), "--check"])
    assert err.value.code == 1
    result = capsys.readouterr()
    assert not result.out and "시험 자료 조립 중단" in result.err


@pytest.mark.parametrize("fault", [TOOL, SERVER, FIELD, "input-link", "parent-link", "occupied"])
def test_output_guard_precedes_extraction(inputs, monkeypatch, fault):
    media, output = inputs
    if fault in (TOOL, SERVER, FIELD):
        output = media / fault / "output"
    elif fault == "input-link":
        alias = media.with_name("alias")
        alias.symlink_to(media, target_is_directory=True)
        media = alias
    elif fault == "parent-link":
        alias = media.with_name("alias")
        alias.symlink_to(media / SERVER, target_is_directory=True)
        output = alias / "output"
    else:
        output.mkdir()
        (output / "keep").write_bytes(b"preserved")
    monkeypatch.setattr(builder, "assemble", lambda *_: pytest.fail("started building into an unsafe path"))
    with pytest.raises(ValueError):
        builder.build(media, output)
    if fault == "occupied":
        assert (output / "keep").read_bytes() == b"preserved"
    else:
        assert not output.exists()


@pytest.mark.parametrize("fault", ["station", "edition", "swapped-cpu", "details", "wheel", "late-failure"])
def test_bad_input_or_late_failure_never_publishes_partial_media(inputs, monkeypatch, fault):
    media, output = inputs
    if fault == "station":
        (media / TOOL / (TOOL + ".pyz")).write_bytes(b"previous station")
    elif fault == "edition":
        (media / SERVER / _server("arm64", "google")).write_bytes(_server("arm64", "standard").encode())
    elif fault == "details":
        amd = builder.station_media.material(media, "amd64")
        description = builder.station_media.describe(amd, "amd64")
        monkeypatch.setattr(builder.station_media, "describe", lambda *_: description)
    elif fault == "late-failure":
        def fail(_):
            raise ValueError("guide incomplete")
        monkeypatch.setattr(builder.station_one_guide, "render", fail)
    else:
        original = builder.station_media.material

        def changed(root, cpu):
            if fault == "swapped-cpu":
                return original(root, "amd64")
            data = original(root, cpu)
            data["wheels/sample0-1-py3-none-any.whl"] += b"changed"
            return data

        monkeypatch.setattr(builder.station_media, "material", changed)
    with pytest.raises(ValueError):
        builder.build(media, output)
    assert list(media.parent.iterdir()) == [media]


@pytest.mark.parametrize("change", ["replace", "add"])
def test_recheck_refuses_mutation_of_a_previously_verified_member(inputs, change, monkeypatch):
    media, output = inputs
    builder.build(media, output)
    observed = 0

    def change_after_first_digest(*args):
        nonlocal observed
        observed += 1
        if observed == 2:
            if change == "replace":
                replacement = media / "replacement"
                replacement.write_bytes(b"other")
                replacement.replace(output / "components-amd64.json")
            else:
                (output / "unverified").touch()
        return file_digest(*args)

    monkeypatch.setattr(builder, "file_digest", change_after_first_digest)
    with pytest.raises(ValueError):
        builder.build(media, output, check=True)
    assert observed >= 2


@pytest.mark.parametrize("cpu", ["amd64", "arm64"])
def test_actual_offline_profiles_against_separate_installer_and_grader_evidence(cpu):
    media = Path(os.environ.get("AUTOGRADE_SOURCE_TEST_KITS", ROOT.parent / "output")).resolve()
    if "AUTOGRADE_SOURCE_TEST_KITS" not in os.environ and not all(
            (media / key).is_dir() for key in (SERVER, TOOL, FIELD)):
        pytest.skip("Supply the server, station and archived Ubuntu field inputs")
    tool = (media / TOOL / (TOOL + ".pyz")).read_bytes()
    assert _pin(tool) == _published("x86-room54/tools.sha256")[TOOL + ".pyz"]
    installer_pins = _published("compact54/delivery.sha256")
    qa = builder.station_media.material(media, cpu)
    details = builder.encode(builder.station_media.describe(qa, cpu))
    assert _pin(details) == builder.DETAIL_PINS[cpu]
    # Read independently from the original cache. No old runner, app or ZIP is in the new QA set.
    with ZipFile(media / FIELD / (FIELD + ".zip")) as outer:
        with ZipFile(BytesIO(outer.read(f"{FIELD}/offline/google/ubuntu-{cpu}.zip"))) as packages:
            wheel_paths = {p for p in packages.namelist() if p.endswith(".whl")}
            assert len(wheel_paths) == 25 and set(qa) == wheel_paths | {"grader.pyz"}
            assert all(qa[p] == packages.read(p) for p in wheel_paths)
        with ZipFile(BytesIO(outer.read(f"{FIELD}/{cpu}/{FIELD}-{cpu}.zip"))) as tools:
            assert qa["grader.pyz"] == tools.read("grader.pyz")
    for edition in ("standard", "google"):
        server = _server(cpu, edition)
        name = f"Autograde-Practice-R10.49.54-{edition}-ubuntu-{cpu}.pyz"
        record, raw = builder.profile(media, cpu, edition, tool, qa, details)
        assert record == dict(edition=edition, cpu=cpu, file=name, size=len(raw), sha256=_pin(raw))
        assert len(raw) < 210 << 20
        with ZipFile(BytesIO(raw)) as z:
            assert z.namelist() == ["__main__.py", *sorted([server, "components.json", "station.pyz", *qa])]
            assert all(i.compress_type == ZIP_STORED and i.external_attr >> 16 == 0o100600 for i in z.infolist())
            assert z.read("station.pyz") == tool and z.read("components.json") == details
            assert all(z.read(path) == data for path, data in qa.items())
            with z.open(server) as installer:
                assert file_digest(installer, "sha256").hexdigest() == installer_pins[server]
            # Parse PACK as a literal, never import the .pyz or run its grader.
            spec, = [ast.literal_eval(node.value) for node in ast.parse(z.read("__main__.py")).body
                     if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "PACK"
                                                            for t in node.targets)]
            assert (spec["file"], spec["cpu"], spec["edition"], spec["installer"]) == (name, cpu, edition, server)
            assert spec["release"] == "R10.49.54" and spec["runner_image"] == builder.station.image_for(cpu)
            assert set(spec["pins"]) == set(z.namelist()) - {"__main__.py"}
            for member, (size, pin) in spec["pins"].items():
                with z.open(member) as f:
                    assert size == z.getinfo(member).file_size and file_digest(f, "sha256").hexdigest() == pin
        del raw
