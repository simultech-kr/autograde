"""Offline checks with two real npm registry signature examples and no source code."""
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import receipt_registry_evidence as app
finally:
    sys.path.pop(0)


OLD = "SHA256:jl3bwswu80PjjokCgh0o2w5c2U4LhQAE57gj9cz1kzA"
NEW = "SHA256:DhQ8wR5APBvFHLF/+Tc+AYvPOdTpcIDqOhxsBHRwC7U"


@pytest.fixture
def keys():
    scheme = "ecdsa-sha2-nistp256"
    return [
        dict(keyid=OLD, expires="2025-01-29T00:00:00.000Z", scheme=scheme, keytype=scheme,
             key="MFkwEwYHKoZIzj0CAQYIKoZIzj0DAQcDQgAE1Olb3zMAFFxXKHiIkQO5cJ3Yhl5i6UPp+IhuteBJbuHcA5Uog"
                 "Ko0EWtlWwW6KSaKoTNEYL7JlCQiVnkhBktUgg=="),
        dict(keyid=NEW, expires=None, scheme=scheme, keytype=scheme,
             key="MFkwEwYHKoZIzj0CAQYIKoZIzj0DAQcDQgAEY6Ya7W++7aUPzvMTrezH6Ycx3c+HOKYCcNGybJZSCJq/fd7Qa"
                 "8uuAKtdIkUQtQiEKERhAmE5lMMJhP8OkDOa2g=="),
    ]


@pytest.fixture
def rows():
    return [
        dict(name="client-only", version="0.0.1",
             source_url="https://registry.npmjs.org/client-only/-/client-only-0.0.1.tgz",
             evidence="dcd7bc3868e2d3518d08944559952e4a68f581d89a84b6892de9fd8f40860b19",
             integrity="sha512-IV3Ou0jSMzZrd3pZ48nLkT9DA7Ag1pnPzaiQhpW7c3RbcqqzvzzVu+L8gfqMp/8IM2MQtSiqaCxrrcfu8I8rMA=="),
        dict(name="react", version="19.3.0", source_url="https://registry.npmjs.org/react/-/react-19.3.0.tgz",
             evidence="5a4024110c49476e1538a70fd65b9e59d038fcc280b78eb933c24e10453afbf9",
             integrity="sha512-E8LUcbtBWt20bbl2YoHfx4ZDBdxVTfOKtCZn9cDSJ4l6/nuoApcpIBcj47t2wZoVX8g2ZHuMHbiShgCR1T5Sog=="),
    ]


@pytest.fixture
def signatures():
    return [
        [dict(keyid=OLD, sig="MEYCIQCONIkLr5EhLzm5+uEnLCRP+UKwk93KtwvJPN0ngV7N1AIhAPEGlYfT5k5SZ5auol+Ox76phWquF/2i9g4NJ0VtB47O")],
        [dict(keyid=NEW, sig="MEUCIALru2uJjzTwQTeh/ax6FRZSyVBDySuUEr4k+TiaANpDAiEAgJVCX1upjcvo4FzKCrJW9vcVnWVJwMbuM4Wsc4UM61o="),
         dict(keyid=NEW, sig="MEYCIQCLRI5uegHedldoJjX7BioMz8AnR5jZmFZB2+1PMyrFagIhAMlHH0dBWncX0Nq4vSqkVKZtP7Jolgae2aodnOtIRrQK")],
    ]


def test_two_distinct_signatures_under_one_key_are_one_package(rows, keys, signatures):
    evidence = app._document(rows, keys, signatures)
    assert evidence["summary"] == dict(packages=2, signatures=3, current=1, historical=1, unsigned=0,
                                       scopes=4, production_approved=False, license_review_complete=False)
    assert [row["status"] for row in evidence["packages"]] == ["historical", "current"]
    assert app._document(rows, keys, [[], []])["summary"]["unsigned"] == 2


@pytest.mark.parametrize("field", ["key", "expires", "keyid", "scheme", "keytype"])
def test_cannot_replace_snapshot_or_extend_key_lifetime(keys, field):
    keys[0][field] = None if field == "expires" else "changed"
    with pytest.raises(ValueError, match="키 목록"):
        app._keys(keys)


@pytest.mark.parametrize("change", ["name", "version", "integrity", "first", "second", "unknown", "duplicate", "missing"])
def test_invalid_signatures_fail_closed(keys, rows, signatures, change):
    if change in ("name", "version", "integrity"):
        rows[1][change] += "-changed"
    elif change in ("first", "second"):
        signatures[1][int(change == "second")]["sig"] = signatures[0][0]["sig"]
    elif change == "unknown":
        signatures[1][1]["keyid"] = "other"
    elif change == "duplicate":
        signatures[1][0] = signatures[1][1]
    else:
        signatures.pop()
    with pytest.raises(ValueError):
        app._document(rows, keys, signatures)


@pytest.mark.parametrize("change", ["summary", "approval", "subject", "status", "unsigned", "source", "duplicate"])
def test_verify_reconstructs_record_instead_of_trusting_claims(tmp_path, monkeypatch, keys, rows, signatures, change):
    report = app._document(rows, keys, signatures)
    monkeypatch.setattr(app, "_reference", lambda path: (rows, {}))
    evidence = tmp_path / "registry.json"
    payload = app._encode(report)
    monkeypatch.setattr(app, "EVIDENCE", app._sha(payload))
    evidence.write_bytes(payload)
    assert app.verify(tmp_path, evidence) == report["summary"]
    if change == "summary":
        report["summary"]["unsigned"] = 1
    elif change == "approval":
        report["summary"]["production_approved"] = True
    elif change == "subject":
        report["packages"][1]["version"] = "19.4.0"
    elif change == "status":
        report["packages"][0]["status"] = "current"
    elif change == "unsigned":
        report["packages"][0]["signatures"] = []
    elif change == "source":
        report["packages"][1]["tarball"] = "https://example.invalid/"
    elif change == "duplicate":
        report["packages"].append(report["packages"][0])
    changed = app._encode(report)
    evidence.write_bytes(changed)
    with pytest.raises(ValueError, match="지문"):
        app.verify(tmp_path, evidence)
    # Even a mistakenly re-pinned receipt cannot substitute a false status.
    monkeypatch.setattr(app, "EVIDENCE", app._sha(changed))
    with pytest.raises(ValueError):
        app.verify(tmp_path, evidence)


def test_refuses_unrelated_review_zip_before_parsing(tmp_path):
    review = tmp_path / "wrong.zip"
    review.write_bytes(b"not the review archive")
    with pytest.raises(ValueError, match="지문"):
        app.verify(review, tmp_path / "missing.json")
