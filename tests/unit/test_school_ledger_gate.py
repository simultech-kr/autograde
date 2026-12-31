"""Use the existing small signed dispatch to test the last check before publication."""
from datetime import timedelta
from hashlib import sha256
import json
import sqlite3
import sys

import pytest

if sys.platform not in ("darwin", "linux"):
    pytest.skip("School intake requires POSIX", allow_module_level=True)

from scripts.school_ledger import status, gate, store
from test_school_dispatch import sample, received, prepared, signed  # noqa: F401


@pytest.fixture
def scenario(signed):
    options, support, sign = signed
    root = support.parent.parent
    inputs = tuple(options.pop(k) for k in ("base", "supplement", "config", "template", "tool"))
    request = root / "request.json"
    response = root / "response.json"
    sig = root / "response.sig"
    action = dict(action="prepare", request=request, response=response, signature=sig, output=root / "result")
    report = gate.run(inputs, action="request", request=request, **options)
    assert report["verified_signatures"] == 3 and report["action"] == "request"
    raw = request.read_bytes()
    assert status.read_request(raw)["dispatch_sha256"] == sha256((support / "dispatch.json").read_bytes()).hexdigest()
    assert all(options[k].encode() not in raw for k in ("institution", "order_id", "fingerprint"))
    response.write_bytes(status.response(raw, "active"))
    sign(sig, response.read_bytes(), status.NAMESPACE)
    return inputs, options, action


@pytest.mark.parametrize("change", ["request", "response", "signature", "public_key", "expired", "occupied"])
def test_changes_during_preparation_never_leave_classroom(scenario, change, monkeypatch):
    inputs, options, action = scenario
    receive = gate.receipt.receive
    output = action["output"]
    files = dict(action, public_key=options["shipment"] / "order/portal/publisher.pub")
    now = status._now()
    called = []

    def race(*args, **kwargs):
        result = receive(*args, **kwargs)
        assert (kwargs["output"] / "START.html").is_file()
        called.append(True)
        if change == "expired":
            monkeypatch.setattr(status, "_now", lambda: now + timedelta(days=2))
        elif change == "occupied":
            output.mkdir()
            (output / "keep").write_bytes(b"keep")
        else:
            files[change].write_bytes(b"changed")
        return result

    monkeypatch.setattr(gate.receipt, "receive", race)
    with pytest.raises((ValueError, OSError)):
        gate.run(inputs, **options, **action)
    assert called == [True] and not any(output.parent.glob(".ag-receive-*"))
    if change == "occupied":
        assert list(output.iterdir()) == [output / "keep"] and (output / "keep").read_bytes() == b"keep"
    else:
        assert not output.exists()


def test_status_stays_separate_from_receipt_and_old_destination_is_preserved(scenario):
    inputs, options, action = scenario
    result = gate.run(inputs, **options, **action)
    root = action["output"]
    record = json.loads((root / "status.json").read_bytes())
    assert result["status_at"] == record["issued_at"] and result["verified_signatures"] == 4
    assert record["dispatch_sha256"] == result["dispatch_sha256"]
    old = (root / "classroom/receipt.json").read_bytes()
    assert json.loads(old)["verified_signatures"] == 3
    with pytest.raises((ValueError, OSError)):
        gate.run(inputs, **options, **action)
    assert old == (root / "classroom/receipt.json").read_bytes()


@pytest.mark.parametrize("sql", ["UPDATE history SET at='2026-02-30T01:02:03Z'", "CREATE TABLE unexpected(value)"])
def test_reject_bad_dates_or_wrong_schema(tmp_path, sql):
    root = tmp_path.resolve() / "ledger"
    root.mkdir(mode=0o700)
    db = root / "tmp.db"
    store.init(db)
    store.register(db, order_id="ORD-TEST00000001", actor="OP-TEST", institution="ORG-TEST00000001",
                   edition="standard", target="macos-arm64", fingerprint="SHA256:" + "A"*43, bind=lambda: "a"*64)
    con = sqlite3.connect(db)
    try:
        with con:
            con.execute(sql)
    finally:
        con.close()
    with pytest.raises(ValueError, match=store.ADVICE["database"]):
        store.listing(db)
