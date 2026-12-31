"""Pin the .62 → .63 update to the reviewed development-86 server changes."""
from hashlib import sha256
import json
import os
from pathlib import Path
import sys

import pytest

if sys.platform == "win32":
    pytest.skip("Institutional update tooling uses POSIX paths", allow_module_level=True)

from scripts import check_lookup_update as audit


def test_exact_source_and_previous_archive_contract():
    changes, target = audit.reviewed()
    assert len(target) == 457
    assert changes.keys() == {f"src/autograde/platform_{n}.py" for n in ("http", "portal", "service", "state")}
    assert all(target[n] == pins["sha256"] != pins["previous_sha256"] for n, pins in changes.items())
    assert audit.PORTAL_63.release.previous is audit.receipt.current
    assert audit.current.ARCHIVES.keys() == audit.current.previous.ARCHIVES.keys() == {"standard", "google"}
    assert audit.current.WHEEL != audit.current.previous.WHEEL


def test_a_changed_review_record_cannot_approve_different_sources(monkeypatch, tmp_path):
    record = tmp_path.resolve() / "review.json"
    record.write_bytes(audit.DELTA.read_bytes() + b"\n")
    monkeypatch.setattr(audit, "DELTA", record)
    with pytest.raises(ValueError):
        audit.reviewed()


def _program(changes, old):
    key = "previous_sha256" if old else "sha256"
    wheel = audit.first_party.WHEEL.removeprefix("source/")
    info = audit.first_party.INFO
    source = {k: v[key] for k, v in changes.items()}
    members = {name.removeprefix("src/"): digest for name, digest in source.items()}
    members.update({info + "RECORD": key, info + "METADATA": "same"})
    source.update({wheel: key, "web/app.ts": "same", "uv.lock": "same"})
    return dict(source=source, checks=dict(member_sha256=members, sha256=key, matched_source_files=4,
                                          record_verified_files=5, metadata_sha256="same"))


@pytest.mark.parametrize("fault", ["added", "removed", "web", "metadata", "record", "unchanged",
                                  "wrong old bytes", "wrong new bytes", "wheel only", "source only"])
def test_rejects_unreviewed_source_or_wheel_differences(fault):
    changes, _ = audit.reviewed()
    before, after = _program(changes, True), _program(changes, False)
    assert audit.compare(before, after, changes) is None
    member = "autograde/platform_service.py"
    path = "src/" + member
    source, wheel = after["source"], after["checks"]["member_sha256"]
    if fault == "added":
        wheel["autograde/unexpected.py"] = "added"
    if fault == "removed":
        del source["uv.lock"]
    if fault == "web":
        source["web/app.ts"] = "changed"
    if fault == "metadata":
        wheel[audit.first_party.INFO + "METADATA"] = "changed"
    if fault == "record":
        wheel[audit.first_party.INFO + "RECORD"] = "previous_sha256"
    if fault == "unchanged":
        source[path] = wheel[member] = before["source"][path]
    if fault == "wrong old bytes":
        before["source"][path] = before["checks"]["member_sha256"][member] = "0" * 64
    if fault == "wrong new bytes":
        source[path] = wheel[member] = "0" * 64
    if fault == "wheel only":
        wheel[member] = "0" * 64
    if fault == "source only":
        source[path] = "0" * 64
    with pytest.raises(ValueError):
        audit.compare(before, after, changes)


@pytest.mark.parametrize("fault", ["missing edition", "different editions"])
def test_neither_single_nor_mismatched_success_can_start_reproduction(tmp_path, monkeypatch, fault):
    changes, _ = audit.reviewed()

    def archives(folder, release):
        yield "standard", b"one"
        if fault != "missing edition" or release is audit.current.previous:
            yield "google", b"two"

    def program(raw, release, edition):
        value = _program(changes, release is audit.current.previous)
        if release is audit.current and edition == "google":
            value["checks"]["sha256"] = "other"
        return value

    monkeypatch.setattr(audit.base, "_archives", archives)
    monkeypatch.setattr(audit.receipt, "_program", program)
    monkeypatch.setattr(audit.base, "reproduce", lambda *a, **kw: pytest.fail("unchecked updater"))
    with pytest.raises(ValueError):
        audit.check(tmp_path, tmp_path, tmp_path)


def test_source_mode_compares_supplemental_inputs_and_preserves_privacy(monkeypatch):
    _, expected = audit.reviewed()
    selected = {k: h for k, h in expected.items() if audit.builder.deploy._source_name(k)}
    extra = set(expected) - set(selected)
    assert extra
    monkeypatch.setattr(audit.builder, "snapshot", lambda *a, **kw: (selected, "trial", True))
    monkeypatch.setattr(audit, "_read", lambda *a: b"private synthetic extra")
    with pytest.raises(audit.SourceDrift) as error:
        audit._snapshot(expected)
    assert error.value.count == len(extra)
    assert "private" not in str(error.value)


def test_failure_preserves_private_attempt_and_never_reuses_output(tmp_path):
    root = tmp_path.resolve()
    media, updates, result = root / "prior", root / "staging", root / "result"
    media.mkdir()
    updates.mkdir()
    args = ["--media", str(media), "--update-media", str(updates), "--output", str(result)]
    for _ in range(2):
        with pytest.raises(SystemExit) as error:
            audit.main(args)
        assert error.value.code == 1
        assert [entry.name.startswith("work-") for entry in result.iterdir()] == [True]


def test_verify_both_staged_archives_and_recreated_zip_without_checkout_build(tmp_path, monkeypatch):
    media = Path(os.environ.get("AUTOGRADE_SOURCE_TEST_KITS", audit.ROOT.parent / "output")).resolve()
    updates = Path(os.environ.get("AUTOGRADE_LOOKUP_TEST_KITS", media)).resolve()
    if not (updates / Path(audit.current.UPDATE).stem / audit.current.UPDATE).exists() and not (
            "AUTOGRADE_LOOKUP_TEST_KITS" in os.environ or "AUTOGRADE_SOURCE_TEST_KITS" in os.environ):
        pytest.skip("Provide the reviewed .62 and .63 update archives")
    monkeypatch.setattr(audit.builder, "build", lambda *a, **kw: pytest.fail("unrequested checkout build"))
    result = tmp_path.resolve() / "verified"
    args = ["--media", str(media), "--update-media", str(updates), "--output", str(result)]
    audit.main(args)
    summary = json.loads((result / "summary.json").read_bytes())
    assert summary == dict(json.loads((result / "verified.json").read_bytes()), scratch_removed=True)
    assert {p.name for p in result.iterdir()} == {"summary.json", "verified.json"}
    assert summary["passed"] and not summary["from_source"] and not summary["checkout_compared"]
    assert not summary["production_approved"] and not summary["signed"] and not summary["redistribution_approved"]
    assert summary["changed_inputs"] == sorted(audit.INPUTS)
    assert summary["delta_sha256"] == sha256(audit.DELTA.read_bytes()).hexdigest()
    assert summary["update_sha256"] == audit.current.DELIVERIES[audit.current.UPDATE]
    for ed in ("standard", "google"):
        assert summary["servers"][ed]["archive_sha256"] == audit.current.ARCHIVES[ed]
        assert summary["servers"][ed]["previous"] == audit.current.previous.ARCHIVES[ed]
        assert summary["editions"][ed]["wheel_sha256"] == audit.current.WHEEL
        assert summary["editions"][ed]["requirements_unchanged"]
