"""Offline receiving checks. Default tests have no release media or Sigstore dependency."""
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import subprocess
import sys
from zipfile import BadZipFile, ZIP_DEFLATED, ZIP_STORED, ZipFile, ZipInfo

import pytest

from scripts import build_portal_sources as tool

RECORD = "registry/keys.json"
PROOF = "review/reference.txt"
PACKAGES = [{"name": "fixture", "version": "1.0"}]
DATA = b'{"keys":[]}'
UPDATE = b"synthetic seventh delivery"


def _pin(raw):
    return sha256(raw).hexdigest()


def _sums(files):
    return tool.sums({k: _pin(v) for k, v in files.items() if k != "SHA256SUMS"})


@pytest.fixture
def files(monkeypatch):
    bodies = {RECORD: DATA, PROOF: b"pinned evidence"}
    raw = tool.encode(dict(files={k: _pin(v) for k, v in bodies.items()}, profiles=list(range(7)),
                           packages=PACKAGES, summary={"packages": 1}))
    monkeypatch.setattr(tool, "INDEX_PIN", _pin(raw))
    bodies["index.json"] = raw
    bodies["README.md"] = (tool.HERE / "README.md").read_bytes()
    bodies["START.html"] = tool.render(raw, None)
    bodies["SHA256SUMS"] = _sums(bodies)
    return bodies


def test_contents_round_trip(files):
    assert tool.contents(tool.archive(files)) == files


@pytest.mark.parametrize("name", ["index.json", PROOF, RECORD, "README.md", "START.html", "SHA256SUMS"])
def test_contents_rejects_missing_member(files, name):
    del files[name]
    with pytest.raises((KeyError, ValueError)):
        tool.contents(tool.archive(files))


@pytest.mark.parametrize("name", ["index.json", PROOF, RECORD, "README.md", "START.html", "SHA256SUMS"])
def test_contents_rejects_changed_member_even_if_local_manifest_is_rewritten(files, name):
    files[name] += b" "
    if name != "SHA256SUMS":
        files["SHA256SUMS"] = _sums(files)
    with pytest.raises(ValueError, match="검토 목록|근거 원문|검토 화면"):
        tool.contents(tool.archive(files))


@pytest.mark.parametrize("name", ["extra.json", "../outside.txt", "registry/KEYS.json"])
def test_contents_allows_only_the_exact_pinned_member_set(files, name):
    with pytest.raises(ValueError, match="ZIP 목록"):
        tool.contents(tool.archive({**files, name: DATA}))


@pytest.mark.parametrize("fault", ["duplicate", "symlink", "executable", "stored", "too-many", "too-large"])
def test_zip_shape_checked_before_reading_entries(files, monkeypatch, fault):
    if fault == "too-many":
        files.update({f"{i}.txt": b"x" for i in range(1025)})
    elif fault == "too-large":
        # Simulate an oversized entry without allocating its contents.
        original = ZipFile.infolist

        def oversized(archive):
            entries = original(archive)
            entries[0].file_size = 24 << 20
            return entries

        monkeypatch.setattr(ZipFile, "infolist", oversized)
    elif fault != "duplicate":
        del files[PROOF]
    raw = BytesIO(tool.archive(files))
    if fault not in {"too-many", "too-large"}:
        with ZipFile(raw, "a") as z:
            entry = ZipInfo(PROOF)
            entry.external_attr = {"symlink": 0o120600, "executable": 0o100700}.get(fault, 0o100600) << 16
            if fault == "duplicate":
                with pytest.warns(UserWarning, match="Duplicate name"):
                    z.writestr(entry, files[PROOF], compress_type=ZIP_DEFLATED)
            else:
                z.writestr(entry, b"pinned evidence", compress_type=ZIP_STORED if fault == "stored" else ZIP_DEFLATED)
    with pytest.raises(ValueError, match="ZIP 구조"):
        tool.contents(raw.getvalue())


@pytest.fixture
def delivery(tmp_path, files, monkeypatch):
    if os.name != "posix":
        pytest.skip("The receiving tools require POSIX file handles")
    root = tmp_path.resolve()
    media = root / "media"
    update = tool.catalog.source(media, tool.catalog.update(53), 53)
    update.parent.mkdir(parents=True)
    update.write_bytes(UPDATE)
    monkeypatch.setattr(tool.catalog, "expected", lambda number: {tool.catalog.update(number): _pin(UPDATE)})
    kit = root / tool.NAME
    kit.write_bytes(tool.archive(files))
    unpacked = root / "unpacked"
    for name, raw in files.items():
        target = unpacked / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(raw)
    monkeypatch.setattr(tool.registry, "audit_records", lambda *_: pytest.fail("Invalid kit reached registry check"))
    return media, kit, _pin(kit.read_bytes()), unpacked


@pytest.mark.parametrize("fault", ["wrong-pin", "malformed-pin", "tampered", "bad-zip", "symlink", "hardlink"])
def test_audit_rejects_nonoriginal_zip(delivery, fault):
    media, kit, pin, _ = delivery
    if fault == "wrong-pin":
        pin = _pin(b"other kit")
    elif fault == "malformed-pin":
        pin = pin[:63]
    elif fault == "tampered":
        kit.write_bytes(kit.read_bytes() + b"extra")
    elif fault == "bad-zip":
        kit.write_bytes(b"not a ZIP")
        pin = _pin(kit.read_bytes())
    else:
        backup = kit.rename(kit.with_name("original.zip"))
        if fault == "symlink":
            kit.symlink_to(backup)
        else:
            os.link(backup, kit)
    with pytest.raises((ValueError, BadZipFile)):
        tool.audit(media, kit, pin)


@pytest.mark.parametrize("fault", ["missing", "modified", "extra", "new-folder", "symlink", "hardlink",
                                   "aliased-root", "aliased-folder", "foreign-zip"])
def test_unpacked_tree_must_be_exact_and_link_free(delivery, fault):
    media, kit, pin, root = delivery
    path = root / PROOF
    if fault == "missing":
        path.unlink()
    elif fault == "modified":
        path.write_bytes(b"changed")
    elif fault == "extra":
        (path.parent / "extra.json").write_bytes(DATA)
    elif fault == "new-folder":
        (root / "empty").mkdir()
    elif fault == "foreign-zip":
        (root / tool.NAME).write_bytes(kit.read_bytes())
    elif fault in {"aliased-root", "aliased-folder"}:
        folder = root if fault == "aliased-root" else path.parent
        original = folder.rename(kit.parent / "elsewhere")
        folder.symlink_to(original, target_is_directory=True)
    else:
        original = path.rename(kit.parent / "unchanged")
        if fault == "symlink":
            path.symlink_to(original)
        else:
            os.link(original, path)
    with pytest.raises(ValueError):
        tool.audit(media, kit, pin, root)


@pytest.mark.parametrize("mode", ["archive", "unpacked", "together", "record-pin", "record-size", "package", "update"])
def test_registry_and_updater_verification(delivery, monkeypatch, mode):
    media, kit, pin, root = delivery

    def verify(actual_media, read, *, number):
        assert number == 53
        assert actual_media == media
        record_pin = _pin(b"foreign") if mode == "record-pin" else _pin(DATA)
        assert read("keys.json", record_pin, 1 if mode == "record-size" else len(DATA)) == DATA
        return ([] if mode == "package" else PACKAGES), {}

    monkeypatch.setattr(tool.registry, "audit_records", verify)
    if mode == "archive":
        root = None
    if mode == "together":
        kit = kit.rename(root / tool.NAME)
    if mode == "update":
        tool.catalog.source(media, tool.catalog.update(53), 53).write_bytes(b"unexpected replacement")
    if mode in {"record-pin", "record-size", "package", "update"}:
        with pytest.raises(ValueError, match="배포처 기록|실제 패키지|지문이 다릅니다"):
            tool.audit(media, kit, pin, root)
        return
    result = tool.audit(media, kit, pin, root)
    assert result["sha256"] == pin and result["checked"] and result["unpacked_checked"] == (root is not None)
    assert result["records"] == 2 and result["deliveries"] == 7 and result["summary"] == {"packages": 1}
    assert all(result[k] is v for k, v in tool.notices.FLAGS.items())


@pytest.mark.skipif(not all(os.environ.get(k) for k in ("AUTOGRADE_SOURCES_KIT", "AUTOGRADE_SOURCE_TEST_KITS")),
                    reason="Optional .53 kit, seven delivery archives and offline Sigstore environment")
def test_real_audit_cli():
    root = Path(os.environ["AUTOGRADE_SOURCES_KIT"]).resolve(strict=True)
    media = Path(os.environ["AUTOGRADE_SOURCE_TEST_KITS"]).resolve(strict=True)
    kit = root / tool.NAME
    # The default only checks test fixture consistency. Use an independent pin for acceptance.
    pin = os.environ.get("AUTOGRADE_SOURCES_SHA256") or _pin(kit.read_bytes())
    cmd = [sys.executable, "-IB", tool.__file__, "audit", "--media", media, "--kit", kit,
           "--sha256", pin, "--unpacked", root]
    result = subprocess.run(cmd, capture_output=True, timeout=120)
    assert result.returncode == 0, result.stderr.decode()
    status = json.loads(result.stdout)
    assert status["index_sha256"] == tool.INDEX_PIN and status["sha256"] == pin
    assert status["checked"] and status["unpacked_checked"] and status["deliveries"] == 7
    assert status["summary"]["packages"] == 96 and status["summary"]["cases"] == 43
    assert status["records"] == len(json.loads((root / "index.json").read_bytes())["files"])
    assert all(status[k] is v for k, v in tool.notices.FLAGS.items())
