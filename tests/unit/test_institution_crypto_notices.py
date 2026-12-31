"""Synthetic supplier inventories with equal names but different source versions."""
from io import BytesIO
import json
from pathlib import Path
import sys
from zipfile import ZipFile

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import institution_crypto_notices as notices
finally:
    sys.path.pop(0)


def archive(files):
    blob = BytesIO()
    with ZipFile(blob, "w") as bundle:
        for name, data in files.items():
            bundle.writestr(name, data)
    return blob.getvalue()


def package(name, version, scope):
    return dict(name=name, version=version, purl=f"pkg:cargo/{name}@{version}", scope=scope,
                licenses=[{"expression": "MIT"}], hashes=[{"alg": "SHA-256", "content": notices.digest(name.encode())}])


def wheel(rust, openssl, platform, *, content=b"same text"):
    docs = {v: content for v in notices.PARENT.values()}
    docs[notices.supplier.RUST] = json.dumps(dict(metadata=dict(component=rust[0], host=platform),
                                                    components=rust[1:])).encode()
    docs[notices.supplier.SSL] = json.dumps(dict(components=[dict(openssl, platform=platform)])).encode()
    return archive(docs)


@pytest.fixture
def data(tmp_path, monkeypatch):
    root = tmp_path.resolve()
    rust = [package(f"crate-{i}" if i else "openssl", "0.10.81", "required" if i < 33 else "excluded")
            for i in range(40)]
    openssl = dict(name="openssl", version="4.0.3", purl="pkg:generic/openssl@4.0.3",
                   hashes=[dict(alg="SHA-256", content=notices.digest(b"openssl-4.0.3"))],
                   externalReferences=[dict(url="https://example.test/openssl")])
    reference = [notices._projection(entry) for entry in rust + [openssl]]
    monkeypatch.setattr(notices.supplier, "components", lambda _: reference)
    monkeypatch.setattr(notices.prior, "_inventory", lambda _: rust + [openssl])
    archives, rows = {}, []
    for system, platform in notices.SYSTEMS.items():
        raw = wheel(rust, openssl, system)
        name = f"{system}.whl"
        rows.append(dict(name="cryptography", version="50.0.2", origin=name, evidence=notices.digest(raw),
                         group="python", targets=[f"{e} · {platform}" for e in notices.EDITIONS.values()]))
        for edition in notices.EDITIONS:
            path = f"{edition}/{system}.zip"
            payload = archive({"wheels/" + name: raw})
            (root / edition).mkdir(exist_ok=True)
            (root / path).write_bytes(payload)
            archives[path] = notices.digest(payload)
    report = json.dumps(dict(release="R10.49.16", components=rows, dependency_archives=archives)).encode()
    (root / "report.json").write_bytes(report)
    monkeypatch.setitem(notices.pins.REPORTS, notices.pins.DEFAULT, notices.digest(report))
    return root, rust, openssl


def test_compares_declarations_even_with_distinct_builds_and_same_package_name(data):
    root, _, _ = data
    expected, parents, bindings = notices._inventory(notices._wheels(root, root))
    assert len(expected) == 41 and len(parents) == 3
    assert expected["openssl", "0.10.81"]["ecosystem"] == "cargo"
    assert expected["openssl", "4.0.3"]["ecosystem"] == "generic"
    assert bindings["macos-arm64"]["sboms"] != bindings["ubuntu-amd64"]["sboms"]
    assert all(
        "host" not in row for row in expected.values())


@pytest.mark.parametrize("target", [
    "report.json", "standard/ubuntu-amd64.zip", "standard/macos-arm64.zip",
    "google/ubuntu-amd64.zip", "google/macos-arm64.zip",
])
def test_verifies_all_four_carriers_before_using_them(data, target):
    root, _, _ = data
    (root / target).write_bytes(b"substituted release")
    with pytest.raises(ValueError):
        notices._wheels(root, root)


@pytest.mark.parametrize("field,value", [
    ("licenses", [dict(expression="other")]), ("scope", "excluded"),
    ("version", "other-version"), ("hashes", [dict(alg="SHA-256", content="0" * 64)]),
    ("hashes", [dict(alg="MD5", content="a" * 32)]), ("extra", "duplicate"),
    ("externalReferences", [dict(url="https://example.test/unexpected")]),
    ("parent", "different"),
])
def test_linux_cannot_inherit_mismatched_mac_references(data, field, value):
    root, rust, openssl = data
    wheels = notices._wheels(root, root)
    rust = list(rust)
    if field == "extra":
        rust.append(rust[0])
    elif field == "externalReferences":
        openssl = dict(openssl, externalReferences=value)
    elif field != "parent":
        rust[1] = {**rust[1], field: value}
    text = b"other text" if field == "parent" else b"same text"
    wheels["ubuntu-amd64"] = wheel(rust, openssl, "ubuntu-amd64", content=text)
    with pytest.raises(ValueError):
        notices._inventory(wheels)


@pytest.mark.parametrize("failure", ["receipt", "absent", "replaced", "link"])
def test_no_mismatched_supplement(data, monkeypatch, failure):
    root, _, _ = data
    payload = b"reviewed text"
    pin = notices.digest(payload)
    receipt = json.dumps({"documents": {"one source": pin}}).encode()
    monkeypatch.setattr(notices, "PIN", notices.digest(receipt))
    monkeypatch.setattr(notices, "_verify", lambda *_: None)
    (root / notices.RECEIPT).write_bytes(receipt)
    text = root / (pin + ".txt")
    text.write_bytes(payload)
    results, proof = notices.collect(root, root, root)
    assert len(results) == 2 and proof[text.name] == payload
    if failure == "receipt":
        (root / notices.RECEIPT).write_bytes(b"altered")
    elif failure == "replaced":
        text.write_bytes(b"changed text")
    else:
        text.unlink()
        if failure == "link":
            (root / "outside").write_bytes(payload)
            text.symlink_to(root / "outside")
    with pytest.raises(ValueError):
        notices.collect(root, root, root)
