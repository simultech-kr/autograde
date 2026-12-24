"""Exercise the Mac notice chain without a real signing identity or any downloads."""
import base64
import copy
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import sys
from zipfile import ZipFile

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import mac_trial_native_evidence as native
finally:
    sys.path.pop(0)


def bundle(files):
    stream = BytesIO()
    with ZipFile(stream, "w") as archive:
        for name, data in files.items():
            archive.writestr(name, data)
    return stream.getvalue()


def wheel(specs, binary=b"test native payload", metadata=b"test metadata"):
    files = {**specs, native._RUST: binary, "module.py": metadata}
    record = []
    for path, raw in files.items():
        token = base64.urlsafe_b64encode(sha256(raw).digest()).rstrip(b"=").decode()
        record.append(f"{path},sha256={token},{len(raw)}\n".encode())
    record.append(f"{native._RECORD},,\n".encode())
    stable = b"".join(row for row in record if not row.startswith((native._RUST + ",").encode()))
    files[native._RECORD] = b"".join(record)
    return bundle(files), sha256(stable).hexdigest()


def component(name, version="1.0", *, workspace=False, scope="required"):
    item = dict(name=name, version="0.50.2" if workspace else version, scope=scope,
                purl="pkg:cargo/" + name, licenses=[dict(expression="MIT OR Apache-2.0")],
                **{"bom-ref": "file:///private/do-not-disclose"})
    if not workspace:
        item["hashes"] = [dict(alg="SHA-256", content=sha256(name.encode()).hexdigest())]
    return item


def row(item):
    name, version = item["name"], item["version"]
    folder = f"native/{name}-{version}" if "hashes" in item else "wheels/parent"
    return dict(group="native", name=name, version=version, source=native.WHEEL,
                notices=[folder + "/LICENSE.txt"], license="fixture")


@pytest.fixture
def payload(monkeypatch):
    workspace = [component("cryptography-" + n, workspace=True)
                 for n in ("rust", "cffi", "crypto", "keepalive", "key-parsing", "openssl", "x509", "x509-verification")]
    crates = [component("excluded-" + str(i), scope="excluded") for i in range(7)]
    crates += [component("crate-" + str(i)) for i in range(24)] + [component("openssl", "0.10.81")]
    ssl = dict(name="openssl", version="4.0.3", purl="pkg:generic/openssl@4.0.3",
               hashes=[dict(alg="SHA-256", content="a" * 64)],
               externalReferences=[dict(url="https://github.com/openssl/openssl/releases/download/"
                                             "openssl-4.0.3/openssl-4.0.3.tar.gz")])
    rust = dict(metadata=dict(component=workspace[0]), components=workspace[1:] + crates)
    specs = {native.supplier.RUST: json.dumps(rust).encode(), native.supplier.SSL: json.dumps(dict(components=[ssl])).encode()}
    monkeypatch.setattr(native, "_SBOMS", {path: sha256(data).hexdigest() for path, data in specs.items()})
    rows = [row(entry) for entry in workspace + crates + [ssl]]
    monkeypatch.setattr(native, "_ROWS", native._pin(sorted(rows, key=lambda r: (r["name"], r["version"]))))
    texts = {"notices/" + name: name.encode() for r in rows for name in r["notices"]}
    monkeypatch.setattr(native, "_TEXTS", native._pin({key: sha256(raw).hexdigest() for key, raw in texts.items()}))
    authors = b"A" * 1022
    monkeypatch.setattr(native, "_AUTHORS_PIN", sha256(authors).hexdigest())
    data, stable = wheel(specs)
    monkeypatch.setattr(native, "_STABLE", stable)
    files = {**texts, native.WHEEL: data, "notices/" + native._AUTHORS: authors}
    return files, rows, specs


def attach(files, rows, *, stale=None):
    index = {name: [sha256(data).hexdigest(), False] for name, data in files.items()}
    if stale is not None:
        index[stale][0] = "e" * 64
    with ZipFile(BytesIO(bundle(files))) as archive:
        native.attach(archive, index, rows)


def test_only_native_supplier_rows_enriched_and_resigning_preserves_evidence(payload):
    files, rows, specs = payload
    other = dict(group="runtime", name="OpenSSL", version="4.1.0", notices=[native._AUTHORS])
    rows.append(other.copy())
    signed = copy.deepcopy(rows)
    attach(files, rows)
    files[native.WHEEL] = wheel(specs, binary=b"changed native signature")[0]
    attach(files, signed)
    assert signed == rows and rows.pop() == other
    assert sum(r["evidence"]["scope"] == "bundle" for r in rows) == 8
    assert sum(r["evidence"]["supplier_scope"] == "excluded" for r in rows) == 7
    assert "file:///private" not in json.dumps(rows)
    root, cffi = rows[:2]
    assert root["evidence"]["sources"][1]["member"] == "cryptography-50.0.2/src/rust/Cargo.toml"
    assert cffi["evidence"]["sources"][1]["member"].endswith("src/rust/cryptography-cffi/Cargo.toml")
    assert cffi["evidence"]["sources"][2]["member"] == "cryptography-50.0.2/Cargo.toml"
    assert cffi["evidence"]["sources"][0]["member"] == native.supplier.RUST
    crate, openssl = rows[-2:]
    assert crate["evidence"]["declared"] == "MIT OR Apache-2.0"
    assert crate["evidence"]["ecosystem"] == "cargo"
    assert native._AUTHORS not in crate["notices"]
    assert crate["evidence"]["sources"][1]["member"] == "openssl-0.10.81/LICENSE"
    assert openssl["notices"][-1] == native._AUTHORS
    evidence = openssl["evidence"]
    assert evidence["scope"] == "direct" and evidence["supplier_scope"] == "unspecified"
    assert evidence["ecosystem"] == "generic" and evidence["declared"] == ""
    assert [s["member"] for s in evidence["sources"]] == [
        native.supplier.SSL, "openssl-4.0.3/LICENSE.txt", "openssl-4.0.3/AUTHORS.md"]
    assert all(set(s) == {"name", "url", "member", "sha256"} for r in rows for s in r["evidence"]["sources"])


@pytest.mark.parametrize("problem", [
    "wheel-index", "damaged-wheel", "rust-sbom", "openssl-sbom", "other-record",
    "missing", "duplicate", "license", "scope", "source", "swapped", "missing-notice", "wrong-notice",
    "missing-authors", "long-authors", "different-authors", "authors-index",
])
def test_tamper_or_unsupported_source_rejected_before_row_changes(payload, monkeypatch, problem):
    files, rows, specs = payload
    authors = "notices/" + native._AUTHORS
    notice = "notices/" + rows[-1]["notices"][0]
    stale = None
    if problem == "wheel-index":
        stale = native.WHEEL
    elif problem == "authors-index":
        stale = authors
    elif problem == "damaged-wheel":
        files[native.WHEEL] = b"not a wheel"
    elif problem in ("rust-sbom", "openssl-sbom"):
        path = native.supplier.RUST if problem == "rust-sbom" else native.supplier.SSL
        specs[path] += b" "
        files[native.WHEEL], stable = wheel(specs)
        # Even after regenerating all wheel and installer records, the two
        # separately pinned inventories are authoritative.
        monkeypatch.setattr(native, "_STABLE", stable)
    elif problem == "other-record":
        files[native.WHEEL] = wheel(specs, metadata=b"wrong module")[0]
    elif problem == "missing":
        rows.pop()
    elif problem == "duplicate":
        rows[0] = rows[1].copy()
    elif problem == "license":
        rows[0]["license"] = "MIT"
    elif problem == "scope":
        rows[0]["group"] = "runtime"
    elif problem == "source":
        rows[-1]["source"] = "wheels/other.whl"
    elif problem == "swapped":
        rows[-2]["notices"], rows[-1]["notices"] = rows[-1]["notices"], rows[-2]["notices"]
    elif problem == "missing-notice":
        files.pop(notice)
    elif problem == "wrong-notice":
        files[notice] += b" "
    elif problem == "missing-authors":
        files.pop(authors)
    elif problem == "long-authors":
        files[authors] += b" "
    elif problem == "different-authors":
        files[authors] = b"B" * 1022
    before = copy.deepcopy(rows)
    with pytest.raises(ValueError):
        attach(files, rows, stale=stale)
    assert before == rows
