"""Offline file handoff without a running deployment, student records or network."""
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
from types import SimpleNamespace
from zipfile import ZipFile

import pytest

if os.name != "posix":
    pytest.skip("Replacement is a Mac/Ubuntu tool", allow_module_level=True)

from scripts import build_receipt_replacement as pack
from scripts import check_receipt_replacement as trial
from scripts.portal_compact import replacement
from scripts.portal_update import receipt_install as spec


def pin(b):
    return sha256(b).hexdigest()


def test_matrix_uses_the_pinned_tool_even_if_original_is_replaced(monkeypatch, tmp_path):
    media = tmp_path.resolve() / "media"
    media.mkdir()
    tool = media / pack.TOOL
    tool.write_bytes(b"verified helper")
    monkeypatch.setattr(pack, "build", lambda *a, **kw: {"sha256": {pack.NAME: spec.REPLACEMENT_ZIP_PIN}})
    monkeypatch.setattr(pack.rebuild, "_pins", lambda *_: {})
    monkeypatch.setattr(spec, "REPLACEMENT_PIN", pin(tool.read_bytes()))
    visited = []

    def check(work, copy, *args):
        assert copy.parent.parent == tmp_path.resolve() / "output"
        assert copy != tool
        tool.write_bytes(b"changed original")
        assert copy.read_bytes() == b"verified helper"
        visited.append(copy)
        return dict(passed=True, production_approved=False, files={}, temporary_file_bytes=0)

    monkeypatch.setattr(trial, "check_one", check)
    trial.check(media, media, tmp_path.resolve() / "output")
    assert len(visited) == 6 and not visited[0].exists()
    assert tool.read_bytes() == b"changed original"
    with pytest.raises(ValueError, match="digest"):
        trial.check(media, media, tmp_path.resolve() / "changed")
    assert len(visited) == 6


@pytest.fixture
def sample(tmp_path):
    work = tmp_path.resolve()
    zip_bytes = pack.compact.archive
    old_name, name = "old.zip", "test.zip"
    unchanged, server = b"cached resources", b"new program"
    previous = zip_bytes({"packages.zip": unchanged})
    old = zip_bytes({name: previous})
    upd = zip_bytes({"server/standard.tar.gz": server})
    result = b"head" + unchanged + b"mid" + server + b"tail"
    tools = {"Autograde-Setup.pyz": b"setup", "Autograde-Operate.pyz": b"operator"}
    index = dict(update="update.zip", update_pin=pin(upd), release=spec.VERSION,
                 tools={k: pin(v) for k, v in tools.items()},
                 kits={name: dict(input=pin(previous), output=pin(result), edition="standard",
                                  outer=old_name, outer_pin=pin(old), target="ubuntu-arm64")})
    chunks = {name + "." + str(i): b for i, b in enumerate((b"head", b"mid", b"tail"))}
    (work / name).write_bytes(previous)
    (work / old_name).write_bytes(old)
    (work / "update.zip").write_bytes(upd)
    with ZipFile(BytesIO(zip_bytes({**tools, **chunks}))) as helper:
        args = SimpleNamespace(work=work, output=work / "result", old=work / old_name, inner=work / name,
                               update=work / "update.zip", index=index, expected={**tools, name: result})
        args.create = lambda: replacement.prepare(helper, args.old, args.update, args.output, index)
        yield args


@pytest.mark.parametrize("format", ["old", "inner"])
def test_prepared_then_verified(sample, format):
    sample.old = getattr(sample, format)
    reply = sample.create()
    assert reply == replacement.verify(sample.output, sample.index)
    assert reply["ok"] and not reply["installation_changed"] and not reply["production_approved"]
    assert {f.name: f.read_bytes() for f in sample.output.iterdir()} == sample.expected
    with pytest.raises(ValueError):
        sample.create()


@pytest.mark.parametrize("file", ["old", "update", "inner"])
@pytest.mark.parametrize("condition", ["changed", "link", "alias"])
def test_input_rejected_before_publish(sample, file, condition):
    source = getattr(sample, file)
    if file == "inner":
        sample.old = source
    if condition == "changed":
        source.write_bytes(b"!" + source.read_bytes()[1:])
    else:
        other = sample.work / "other"
        source.rename(other)
        if condition == "link":
            source.symlink_to(other)
        else:
            os.link(other, source)
    with pytest.raises(ValueError):
        sample.create()
    assert not sample.output.exists()
    assert not list(sample.work.glob(".ag-replacement-*"))


@pytest.mark.parametrize("entry", ["test.zip", "Autograde-Operate.pyz", "Autograde-Setup.pyz", "extra"])
def test_verify_refuses_changed_or_extra_files(sample, entry):
    sample.create()
    f = sample.output / entry
    f.write_bytes(b"bad")
    with pytest.raises(ValueError):
        replacement.verify(sample.output, sample.index)
    assert f.read_bytes() == b"bad"


@pytest.mark.parametrize("where", ["kit", "tools"])
def test_mismatched_internal_pin_leaves_no_output(sample, where):
    if where == "kit":
        sample.index["kits"]["test.zip"]["output"] = "0" * 64
    else:
        sample.index["tools"]["Autograde-Setup.pyz"] = "0" * 64
    with pytest.raises(ValueError):
        sample.create()
    assert not sample.output.exists()
    assert not list(sample.work.glob(".ag-replacement-*"))


def test_never_replaces_a_concurrent_directory(sample, monkeypatch):
    publish = replacement._publish

    def race(temporary, final):
        final.mkdir()
        (final / "own-file").write_bytes(b"keep")
        publish(temporary, final)

    monkeypatch.setattr(replacement, "_publish", race)
    with pytest.raises(OSError):
        sample.create()
    assert [(p.name, p.read_bytes()) for p in sample.output.iterdir()] == [("own-file", b"keep")]


def test_earlier_tools_keep_their_original_bytes():
    for number, release in ((61, spec.previous), (62, spec)):
        assert pin(pack.build_server_setup.tool(number)) == release.SETUP_PIN
        raw = pack.build_server_operations.tool(number)
        assert pin(raw) == release.OPERATIONS_PIN
        with ZipFile(BytesIO(raw)) as z:
            assert "scripts/portal_setup/ide_recovery.py" in z.namelist()
            reader = z.read("scripts/portal_setup/operations.py")
            assert all(h.encode() in reader for h in release.MANIFESTS.values())


def test_package_rebuilds_from_originals():
    if "AUTOGRADE_SOURCE_TEST_KITS" not in os.environ:
        pytest.skip("Requires the sealed .61 installers and .62 update")
    data = pack.tool(Path(os.environ["AUTOGRADE_SOURCE_TEST_KITS"]))
    assert pin(data) == spec.REPLACEMENT_PIN
    with ZipFile(BytesIO(data)) as z:
        index = json.loads(z.read("index.json"))
        assert len(index["kits"]) == 6 and index["update_pin"] == spec.DELIVERIES[spec.UPDATE]
        assert all(pin(z.read(name)) == h for name, h in index["tools"].items())
        assert all("packages.zip" not in name and "server.tar.gz" not in name for name in z.namelist())
        assert {r["outer"] for r in index["kits"].values()} == set(spec.previous.DELIVERIES) - {spec.previous.UPDATE}
