"""One-profile reassembly with miniature media and no external dependency archive."""
from hashlib import sha256
import json
from pathlib import Path
import sys
from types import SimpleNamespace
from zipfile import ZipFile

import pytest

if sys.platform not in {"darwin", "linux"}:
    pytest.skip("The exclusive server publisher requires macOS or Linux", allow_module_level=True)

from scripts import rebuild_ide_server as tool


PROFILES = [(edition, target) for edition in ("standard", "google")
            for target in ("macos-arm64", "ubuntu-amd64", "ubuntu-arm64")]


def digest(data):
    return sha256(data).hexdigest()


def test_published_small_indexes_agree_without_reading_any_server_zip():
    compact, published = tool._pins()
    assert len(compact) == len(published) == 6
    for edition, target in PROFILES:
        assert f"Autograde-Compact-{edition}-{target}.zip" in compact
        name = f"Autograde-Server-R10.49.61-{edition}-{target}.zip"
        assert published[name] == tool.spec.DELIVERIES[name]


@pytest.fixture
def site(tmp_path, monkeypatch):
    root = tmp_path.resolve()
    media, assets = root / "media", root / "assets"
    assets.mkdir()
    patch = media / Path(tool.spec.UPDATE).stem / tool.spec.UPDATE
    patch.parent.mkdir(parents=True)
    servers = {ed: ("test-" + ed).encode() for ed in ("standard", "google")}
    update = tool.compact.archive({f"server/{ed}.tar.gz": data for ed, data in servers.items()})
    patch.write_bytes(update)
    monkeypatch.setattr(tool, "ASSETS", assets)
    monkeypatch.setattr(tool.spec, "ARCHIVES", {ed: digest(data) for ed, data in servers.items()})

    def commands(release):
        assert release == 61
        return {"Autograde-Setup.pyz": b"setup", "Autograde-Operate.pyz": b"operate"}

    monkeypatch.setattr(tool.server, "commands", commands)
    kits, expected, pins, deliveries = {}, {}, {}, {}
    for ed, cpu in PROFILES:
        inner = f"Autograde-Compact-{ed}-{cpu}.zip"
        name = f"Autograde-Server-R10.49.61-{ed}-{cpu}.zip"
        manifest = dict(edition=ed, target=cpu, release="R10.49.61", review_count=1,
                        files={"server.tar.gz": {"sha256": digest(servers[ed])}}, wheel_sha256=tool.spec.WHEEL)
        kits[inner] = tool.compact.archive({"manifest.json": json.dumps(manifest).encode(),
                                            "server.tar.gz": servers[ed], "NOTICES.txt": b"sample",
                                            "review.json": b"{}"})
        (assets / inner).write_bytes(kits[inner])
        pins[inner] = digest(kits[inner])
        expected[name], _ = tool.server.assemble(assets, pins, commands(61), ed, cpu, release=tool.spec)
        deliveries[name] = digest(expected[name])
    for path, key, rows in (("SHA256SUMS", "SUMS_PIN", pins), ("delivery.sha256", "DELIVERY_PIN", deliveries)):
        raw = tool.compact.sums({**rows, "START.html": digest(b"index")})
        (assets / path).write_bytes(raw)
        monkeypatch.setattr(tool.spec, key, digest(raw))
    monkeypatch.setattr(tool.spec, "DELIVERIES", {**deliveries, tool.spec.UPDATE: digest(update)})

    # Stub only the heavy dependency selection. Keep the update ZIP reader, both
    # signed-off reference indexes, final assembly, publication and cleanup real.
    calls = []

    def build(source, preview, output, *, release_number, edition, target):
        calls.append((edition, target))
        assert source == media and release_number == 61
        selected, = preview.iterdir()
        assert selected.name == f"Autograde-Operations-{edition}-trial.tar.gz"
        assert selected.read_bytes() == servers[edition]
        output.mkdir()
        inner = f"Autograde-Compact-{edition}-{target}.zip"
        (output / inner).write_bytes(kits[inner])

    monkeypatch.setattr(tool.compact, "build", build)
    return SimpleNamespace(media=media, output=root / "out", patch=patch, update=update, kits=kits,
                           expected=expected, calls=calls)


@pytest.mark.parametrize("edition,target", PROFILES)
def test_one_exact_zip_two_records_and_no_scratch(site, edition, target):
    result = tool.rebuild(site.media, site.output, edition=edition, target=target)
    name = f"Autograde-Server-R10.49.61-{edition}-{target}.zip"
    assert site.calls == [(edition, target)]
    assert {p.name for p in site.output.iterdir()} == {name, "verified.json", "summary.json"}
    archive = site.output / name
    assert archive.read_bytes() == site.expected[name]
    with ZipFile(archive) as bundle:
        assert {n for n in bundle.namelist() if n.endswith(".zip")} == {f"Autograde-Compact-{edition}-{target}.zip"}
    assert site.patch.read_bytes() == site.update
    assert json.loads((site.output / "summary.json").read_bytes()) == result
    assert json.loads((site.output / "verified.json").read_bytes()) == {
        k: v for k, v in result.items() if k != "scratch_removed"}
    assert result["file"] == name and result["sha256"] == digest(site.expected[name])
    assert result["temporary_file_bytes"] > 0 and result["passed"] and result["scratch_removed"]
    assert not result["production_approved"] and not result["signed"]


@pytest.mark.parametrize("case", ["file", "folder", "output-link", "linked-parent", "source", "in-source", "source-link"])
def test_refuses_existing_linked_or_media_locations_before_build(site, case):
    media, output = site.media, site.output
    if case == "file":
        output.write_bytes(b"keep")
    elif case == "folder":
        output.mkdir()
    elif case == "output-link":
        output.symlink_to(output.with_name("missing"))
    elif case == "linked-parent":
        output.symlink_to(media, target_is_directory=True)
        output = output / "new"
    elif case == "source":
        output = media
    elif case == "in-source":
        output = site.patch.parent / "new"
    else:
        media = output.with_name("alias")
        media.symlink_to(site.media, target_is_directory=True)
    before = {p.relative_to(site.media.parent) for p in site.media.parent.rglob("*")}
    with pytest.raises(ValueError):
        tool.rebuild(media, output, edition="standard", target="macos-arm64")
    assert before == {p.relative_to(site.media.parent) for p in site.media.parent.rglob("*")}
    assert not site.calls and site.patch.read_bytes() == site.update
    if case == "file":
        assert output.read_bytes() == b"keep"


@pytest.mark.parametrize("fault", ["update", "index", "edition", "target", "outer", "stored"])
def test_wrong_input_or_digest_keeps_work_and_never_publishes(site, fault, monkeypatch):
    inner, name = tool._names("standard", "ubuntu-amd64")
    if fault == "update":
        site.patch.write_bytes(site.update + b"changed")
    elif fault == "index":
        (tool.ASSETS / "delivery.sha256").write_bytes(b"changed")
    elif fault in ("edition", "target"):
        other = inner.replace("standard", "google") if fault == "edition" else inner.replace("amd64", "arm64")
        site.kits[inner] = site.kits[other]
    elif fault == "outer":
        assemble = tool.server.assemble

        def corrupt(*args, **kwargs):
            raw, report = assemble(*args, **kwargs)
            return raw + b"extra", report

        monkeypatch.setattr(tool.server, "assemble", corrupt)
    else:
        write = tool.receive._write

        def corrupt(path, data):
            write(path, bytes([data[0] ^ 1]) + data[1:] if path.name == name else data)

        monkeypatch.setattr(tool.receive, "_write", corrupt)
    before = site.patch.read_bytes()
    with pytest.raises(ValueError):
        tool.rebuild(site.media, site.output, edition="standard", target="ubuntu-amd64")
    work, = site.output.iterdir()
    assert work.name.startswith("work-") and site.patch.read_bytes() == before
    if fault in ("outer", "stored"):
        assert (work / name).read_bytes() != site.expected[name]
    if fault in ("edition", "target"):
        assert (work / "kits" / inner).read_bytes() == site.kits[inner]


def test_verification_only_keeps_the_receipts_without_publishing_a_zip(site, monkeypatch):
    def unexpected(*_):
        pytest.fail("verification should never publish a ZIP")

    monkeypatch.setattr(tool.receive, "_publish", unexpected)
    result = tool.rebuild(site.media, site.output, edition="google", target="ubuntu-arm64", verify_only=True)
    assert result["passed"] and result["scratch_removed"] and not result["zip_retained"]
    assert {file.name for file in site.output.iterdir()} == {"verified.json", "summary.json"}
    assert json.loads((site.output / "summary.json").read_bytes()) == result
    assert result["temporary_file_bytes"] > result["size"]
    assert site.patch.read_bytes() == site.update


def test_verification_only_still_keeps_failed_diagnostics(site):
    site.patch.write_bytes(b"corrupt")
    with pytest.raises(ValueError):
        tool.rebuild(site.media, site.output, edition="standard", target="macos-arm64", verify_only=True)
    assert len(list(site.output.glob("work-*"))) == 1
    assert not (site.output / "summary.json").exists()
    assert site.patch.read_bytes() == b"corrupt"


def test_file_appearing_during_publication_is_not_replaced(site, monkeypatch):
    publish = tool.receive._publish

    def compete(source, destination):
        if destination.suffix == ".zip":
            destination.write_bytes(b"other process")
        publish(source, destination)

    monkeypatch.setattr(tool.receive, "_publish", compete)
    with pytest.raises(FileExistsError):
        tool.rebuild(site.media, site.output, edition="google", target="macos-arm64")
    name = "Autograde-Server-R10.49.61-google-macos-arm64.zip"
    work, = site.output.glob("work-*")
    assert (site.output / name).read_bytes() == b"other process"
    assert (work / name).read_bytes() == site.expected[name]
    assert not (site.output / "summary.json").exists()
