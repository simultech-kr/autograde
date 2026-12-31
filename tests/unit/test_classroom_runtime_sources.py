"""Trust boundaries of the R10.49.27 offline Python source comparison."""
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import check_classroom_runtime_sources as audit
finally:
    sys.path.pop(0)


@pytest.mark.parametrize("key, size, deleted, change", [
    ("karamel", 384, {*range(85, 160), *range(181, 197)}, None),
    ("hacl", 734, set(), None),
    ("blake2", 386, set(range(147, 154)), 343),
])
def test_source_changes_are_exact_bytes_including_line_endings(key, size, deleted, change):
    original = [f"row{i}\n".encode() for i in range(1, size + 1)]
    upstream = b"".join(original)
    updated = b"".join(b"changed\n" if i == change else row
                       for i, row in enumerate(original, 1) if i not in deleted)
    audit._check_lines(key, upstream, updated)
    for wrong in (updated + b"extra", updated[:-1], updated.replace(b"\n", b"\r\n", 1)):
        with pytest.raises(ValueError):
            audit._check_lines(key, upstream, wrong)
    if change:
        with pytest.raises(ValueError, match="변경 행"):
            audit._check_lines(key, upstream, updated.replace(b"changed\n", original[change - 1]))


def test_changed_public_source_never_reaches_delta_check(monkeypatch):
    monkeypatch.setattr(audit.origin, "_refresh_sources", lambda: None)
    monkeypatch.setattr(audit.evidence.upstream.lab, "_fetch", lambda url: b"wrong source")
    monkeypatch.setattr(audit, "_check_lines", lambda *args: pytest.fail("unpinned bytes"))
    with pytest.raises(ValueError, match="원문"):
        audit._refresh()


def test_known_zip_pin_required_before_opening(tmp_path, monkeypatch):
    (tmp_path / audit.faculty.POINTS_DISTRIBUTION).write_bytes(b"damaged")
    monkeypatch.setattr(audit, "ZipFile", lambda *args: pytest.fail("ZIP reader must not open this"))
    with pytest.raises(ValueError, match="SHA-256"):
        audit._faculty(tmp_path)


@pytest.mark.parametrize("bad", ["server", "notice", "component", "lock"])
def test_both_server_editions_must_match(tmp_path, monkeypatch, bad):
    root = tmp_path / "server"
    root.mkdir()
    inventory = dict(components=["base"], notices=["approved"])
    report = dict(components=["base"], server={})
    pins = {}
    for name in ("standard", "google"):
        raw = name.encode()
        pins[name] = audit.digest(raw)
        (root / f"{name}.tar.gz").write_bytes(raw)
        report["server"][name] = dict(sha256=pins[name], browser=name, locks={"web": audit.digest(raw)})
    monkeypatch.setattr(audit, "SERVERS", pins)
    if bad == "server":
        (root / "google.tar.gz").write_bytes(b"standard")

    def extract(data, name):
        assert data == name.encode()
        notice = ["wrong"] if bad == "notice" and name == "google" else ["approved"]
        components = ["wrong"] if bad == "component" and name == "google" else ["base"]
        return name, notice, components

    def locks(raw, name):
        return {"web": b"wrong" if bad == "lock" and name == "google" else raw}

    monkeypatch.setattr(audit.evidence.opening, "_browser", extract)
    monkeypatch.setattr(audit.evidence.opening, "_locks", locks)
    monkeypatch.setattr(audit.browser, "notice_files", lambda items: (items, {}))
    with pytest.raises(ValueError, match="google|SHA-256"):
        audit._servers(tmp_path, inventory, report)


@pytest.fixture
def local(tmp_path, monkeypatch):
    folder, ref = tmp_path / "delivery", tmp_path / "reference"
    folder.mkdir()
    ref.mkdir()
    monkeypatch.setattr(audit, "inspect", lambda *args: {"production_approved": False})
    return folder, ref, tmp_path / "receipt.json"


def test_offline_check_never_contacts_network_and_rejects_changed_report(local, monkeypatch):
    monkeypatch.setattr(audit, "_refresh", lambda: None)
    pin = audit.run(*local, collect=True)
    monkeypatch.setattr(audit, "_refresh", lambda: pytest.fail("offline mode"))
    assert pin == audit.run(*local)
    changed = local[2]
    changed.write_bytes(changed.read_bytes().replace(b"false", b"true"))
    with pytest.raises(ValueError, match="기존 대조"):
        audit.run(*local)
    with pytest.raises(ValueError, match="새 결과"):
        audit.run(*local, collect=True)


def test_failed_collection_never_writes_inside_sources_or_leaves_false_receipt(local, monkeypatch):
    folder, ref, path = local

    def stop():
        raise ValueError("source digest differs")

    monkeypatch.setattr(audit, "_refresh", stop)
    for root in (folder, ref):
        with pytest.raises(ValueError, match="폴더 밖"):
            audit.run(folder, ref, root / path.name, collect=True)
        assert not list(root.iterdir())
    with pytest.raises(ValueError, match="source digest"):
        audit.run(*local, collect=True)
    assert not path.exists()
