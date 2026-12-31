"""The upgrade and login pressure trials must never accept each other's records."""
import os

import pytest

if os.name != "posix":
    pytest.skip("POSIX host tools", allow_module_level=True)

from test_ubuntu_login_host import PINS, host, transcript, fixture as previous
from test_retry_update_proof import fixture


@pytest.mark.parametrize("edition", ["standard", "google"])
def test_recovery_transport_uses_its_own_release_and_edition(tmp_path, monkeypatch, edition):
    record = tmp_path.resolve() / "update.json"
    result = fixture(edition)
    record.write_bytes(host.encode(host.receipt(PINS, result)))
    calls = []

    def manifest(media, name, *, retry=False):
        calls.append((media, name, retry))
        return PINS

    monkeypatch.setattr(host, "manifest", manifest)
    assert host.verify(tmp_path, edition, record, retry=True) == result
    assert calls == [(tmp_path, edition, True)]
    with pytest.raises(ValueError):
        host.verify(tmp_path, edition, record)
    with pytest.raises(ValueError):
        host.verify(tmp_path, "standard" if edition == "google" else "google", record, retry=True)
    monkeypatch.setattr(host, "manifest", lambda *a, **k: {**PINS, "new.zip": "f" * 64})
    with pytest.raises(ValueError):
        host.verify(tmp_path, edition, record, retry=True)


def test_login_receipt_cannot_authorize_recovery(tmp_path, monkeypatch):
    path = tmp_path.resolve() / "previous.json"
    path.write_bytes(host.encode(host.receipt(PINS, previous())))
    monkeypatch.setattr(host, "manifest", lambda *a, **k: PINS)
    with pytest.raises(ValueError):
        host.verify(tmp_path, "standard", path, retry=True)


def test_console_digest_and_guest_report_are_both_required(tmp_path):
    home = tmp_path.resolve()
    result = fixture()
    log = home / "guest.log"
    log.write_text("\n".join(transcript(result)))
    with (home / "report.raw").open("xb") as disk:
        disk.write(b"1785000000")
        disk.seek(host.OFFSET)
        disk.write(host._raw(result))
        disk.truncate(host.arm.run.DISK_SIZE)
    assert host.recover(home, PINS, "standard", retry=True) == result
    with pytest.raises(ValueError):
        host.recover(home, PINS, "standard")
    log.write_text("\n".join(transcript(previous())))
    with pytest.raises(ValueError):
        host.recover(home, PINS, "standard", retry=True)
