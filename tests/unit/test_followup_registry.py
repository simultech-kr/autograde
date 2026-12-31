"""Independent guards for the 96 fixed .53 dependency payloads and publisher proof.

Normal unit cases need no network or media. For the full offline checks set
AUTOGRADE_SOURCE_TEST_KITS to the directory holding the six installation ZIPs'
parent folder, and AUTOGRADE_REGISTRY_EVIDENCE to the 97-document directory.
"""
from base64 import b64encode
from collections import Counter
from copy import deepcopy
from hashlib import sha512
import json
import os
from pathlib import Path
import socket
from types import SimpleNamespace

import pytest

from scripts.build_compact_portal import archive
from scripts.portal_followup import registry as reg


ROOT = Path(__file__).resolve().parents[2]


def test_authoritative_lock():
    raw = reg.LOCK.read_bytes()
    assert reg.digest(raw) == reg.LOCK_PIN
    policy = json.loads(raw)
    assert len(policy) == 96
    assert len({r["snapshot"] for r in policy.values()}) == 96
    assert sum(r["publisher"] is not None for r in policy.values()) == 51


@pytest.mark.parametrize("status,code,optional,expected", [
    (200, 0, False, b"data"), (404, 0, True, None),
    (404, 0, False, "error"), (404, 28, True, "error"), (401, 0, True, "error"),
    (302, 0, True, "error"), (500, 0, True, "error"), (200, 18, False, "error"),
])
def test_only_a_real_optional_404_is_absence(monkeypatch, status, code, optional, expected):
    url = "https://pypi.org/integrity/example/1/test.whl/provenance"

    def run(command, **kwargs):
        assert command[-1] == url and command[0] == "curl" and not kwargs.get("shell")
        assert command[command.index("--proto") + 1] == "=https" and "--max-filesize" in command
        assert not {"-L", "--location", "-k", "--insecure"}.intersection(command)
        return SimpleNamespace(returncode=code, stdout=b"data" + str(status).encode())

    monkeypatch.setattr(reg.subprocess, "run", run)
    if expected == "error":
        with pytest.raises(ValueError):
            reg._download(url, optional=optional)
    else:
        assert reg._download(url, optional=optional) == expected


def _npm():
    row = dict(kind="npm", name="@example/pkg", version="1.2.3", sha256=reg.digest(b"npm"))
    meta, att = reg.endpoints(row)
    assert meta == "https://registry.npmjs.org/@example%2fpkg/1.2.3"
    assert att == "https://registry.npmjs.org/-/npm/v1/attestations/@example%2fpkg@1.2.3"
    dist = dict(attestations={"url": att}, integrity="sha512-value", signatures=[{"sig": "one"}])
    meta = {"name": row["name"], "version": row["version"], "dist": dist, "private": "exclude"}
    proof = {"attestations": [{"predicateType": reg.SLSA, "bundle": {"entry": "data"}}]}
    return row, meta, proof


@pytest.mark.parametrize("change", ["name", "version", "url", "missing", "duplicate", "predicate", "empty"])
def test_extract_npm_proof_fails_closed(change):
    row, meta, proof = _npm()
    assert reg.snapshot(row, meta, proof) == {
        "integrity": "sha512-value", "signatures": [{"sig": "one"}], "bundle": {"entry": "data"},
    }
    if change in ("name", "version"):
        meta[change] += "-changed"
    elif change == "url":
        meta["dist"]["attestations"]["url"] = "https://not-npm.invalid/public"
    elif change == "missing":
        proof = None
    elif change == "duplicate":
        proof["attestations"] *= 2
    elif change == "predicate":
        proof["attestations"][0]["predicateType"] = "not-slsa"
    else:
        proof["attestations"][0]["bundle"] = {}
    with pytest.raises(ValueError):
        reg.snapshot(row, meta, proof)


def _wheel():
    row = dict(kind="wheel", name="demo-app", version="1.2.3", size=42,
               sha256=reg.digest(b"wheel"), member="wheels/demo_app-1.2.3-py3-none-any.whl")
    filename = Path(row["member"]).name
    doc = dict(filename=filename, size=42, packagetype="bdist_wheel", digests={"sha256": row["sha256"]},
               upload_time_iso_8601="2026-12-27T12:34:56Z", yanked=False)
    meta = dict(urls=[doc], info={"name": "Demo_App", "version": "1.2.3", "private": "exclude"})
    return row, meta


@pytest.mark.parametrize("change", ["name", "version", "size", "filename", "sha", "type", "yanked", "duplicate"])
def test_exact_wheel_only(change):
    row, meta = _wheel()
    filename = Path(row["member"]).name
    assert reg.endpoints(row) == ("https://pypi.org/pypi/demo-app/1.2.3/json",
                                  f"https://pypi.org/integrity/demo-app/1.2.3/{filename}/provenance")
    doc = reg.snapshot(row, meta, None)
    assert doc == dict(file=filename, digest=row["sha256"], size=42,
                       published="2026-12-27T12:34:56Z", bundle=None)
    assert reg.verify_one(row, doc, None, None, {})["basis"] == "file-index"
    item = meta["urls"][0]
    if change in ("name", "version"):
        meta["info"][change] += "-changed"
    elif change == "sha":
        item["digests"]["sha256"] = "0" * 64
    elif change == "duplicate":
        meta["urls"] *= 2
    else:
        item.update({"size": {"size": 43}, "filename": {"filename": "another.whl"},
                     "type": {"packagetype": "sdist"}, "yanked": {"yanked": True}}[change])
    with pytest.raises(ValueError):
        reg.snapshot(row, meta, None)


@pytest.mark.parametrize("bundle,expected", [(None, {}), ({"entry": {}}, None), ({}, {"signer": "required"}),
                                               ([], {"signer": "required"}), ("", {"signer": "required"})])
@pytest.mark.parametrize("kind", ["npm", "wheel"])
def test_empty_proof_does_not_downgrade_required_verification(kind, bundle, expected, monkeypatch):
    row, meta = _wheel()
    doc = reg.snapshot(row, meta, None)
    doc.update(bundle=bundle, signatures=[{}])
    monkeypatch.setattr(reg, "verify_registry", lambda *args: "registry-key")
    with pytest.raises(ValueError):
        reg.verify_one(dict(row, kind=kind), doc, expected, None, {})


def _tiny_install(tmp_path, monkeypatch, fault=None):
    root = tmp_path.resolve()
    name = reg.catalog.install("standard", "ubuntu-arm64", 53)
    entries, content = [], {}
    for index in range(96):
        key = f"package-{index}"
        raw = key.encode()
        content[key] = raw
        entries.append(dict(sha256=reg.digest(raw), member=key, sha512=sha512(raw).hexdigest(),
                            kind="npm" if index < 72 else "wheel", size=len(raw)))
    if fault in ("member", "sha256", "sha512", "size", "kind"):
        entries[1][fault] = "not-equal"
    if fault == "missing":
        entries.pop()
    if fault == "extra":
        content["other"] = b"unlisted"
    data = archive(content)
    if fault == "member-data":
        data = archive(dict(content, **{"package-3": b"package-4"}))
    manifest = dict(edition="standard", target="ubuntu-arm64", release="R10.49.53", packages=entries,
                    files={"packages.zip": {"sha256": reg.digest(data), "size": len(data)}})
    if fault == "zip":
        data = archive(dict(content, **{"package-3": b"package-4"}))
    if fault in ("edition", "target", "release"):
        manifest[fault] = {"edition": "google", "target": "macos-arm64", "release": "R10.49.52"}[fault]
    compact = archive({"manifest.json": reg.encode(manifest), "packages.zip": data})
    outer = archive({"Autograde-Compact-standard-ubuntu-arm64.zip": compact})
    dest = root / name
    dest.write_bytes(outer + (b"changed" if fault == "outer" else b""))
    monkeypatch.setattr(reg.catalog, "expected", lambda version: {
        name: reg.digest(outer), reg.catalog.update(version): "0" * 64})
    monkeypatch.setattr(reg.catalog, "source", lambda base, path, version: base / path)
    return root


def test_valid_internal_package_set(tmp_path, monkeypatch):
    rows = reg.packages(_tiny_install(tmp_path, monkeypatch))
    assert len(rows) == 96
    assert all(r["targets"] == ["standard/ubuntu-arm64"] for r in rows.values())


@pytest.mark.parametrize("fault", ["edition", "target", "release", "member", "size", "kind", "sha512", "sha256",
                                   "missing", "extra", "member-data", "zip", "outer"])
def test_wrong_outer_and_repacked_valid_archives_are_rejected(tmp_path, fault, monkeypatch):
    root = _tiny_install(tmp_path, monkeypatch, fault)
    with pytest.raises(ValueError):
        reg.packages(root)


@pytest.fixture(scope="module")
def signed():
    pytest.importorskip("sigstore")
    pytest.importorskip("pypi_attestations")
    media = Path(os.environ.get("AUTOGRADE_SOURCE_TEST_KITS", ROOT.parent / "output")).resolve()
    default = media / "Autograde-Sources-R10.49.53" / "registry"
    if not default.is_dir():
        default = ROOT / "build/sources53/verified"
    evidence = Path(os.environ.get("AUTOGRADE_REGISTRY_EVIDENCE", default)).resolve()
    if "AUTOGRADE_REGISTRY_EVIDENCE" not in os.environ and not (evidence / "keys.json").is_file():
        pytest.skip("Set AUTOGRADE_REGISTRY_EVIDENCE to the pinned .53 registry directory")
    if "AUTOGRADE_SOURCE_TEST_KITS" not in os.environ and not (media / "Autograde-Server-R10.49.53").is_dir():
        pytest.skip("Set AUTOGRADE_SOURCE_TEST_KITS to the .53 media directory")
    with pytest.MonkeyPatch.context() as guard:
        def offline(*args, **kwargs):
            pytest.fail("The release audit must stay offline")
        guard.setattr(socket, "create_connection", offline)
        guard.setattr(socket.socket, "connect", offline)
        guard.setattr(reg, "_download", offline)
        rows, files = reg.audit(media, evidence)
    keys = {r["keyid"]: r for r in json.loads(files["registry/keys.json"])["keys"]}
    return SimpleNamespace(media=media, evidence=evidence, rows=rows, files=files, keys=keys,
                           lock=json.loads(reg.LOCK.read_bytes()))


def test_real_six_targets_and_receipt_counts(signed):
    assert len(signed.rows) == 96 and len(signed.files) == 97
    assert Counter((r["kind"], r["basis"], (r["attestation"] or {}).get("kind"))
                   for r in signed.rows) == {
        ("npm", "registry-key", "slsa"): 39, ("npm", "registry-key", None): 22,
        ("npm", "historical-key", None): 11, ("wheel", "file-index", "pypi-publish"): 12,
        ("wheel", "file-index", None): 12}
    assert sum(r["signatures"] for r in signed.rows) == 119
    assert Counter(target for row in signed.rows for target in row["targets"]) == {
        f"{edition}/{target}": count for edition, count in (("standard", 78), ("google", 86))
        for target in ("ubuntu-amd64", "ubuntu-arm64", "macos-arm64")}
    for row in signed.rows:
        assert reg.digest(signed.files[row["proof"]]) == row["proof_sha256"] == signed.lock[row["sha256"]]["snapshot"]


def _example(signed, kind, basis=None):
    row = next(r for r in signed.rows if r["kind"] == kind and
               (r["basis"] == basis if basis else r["attestation"]))
    return row.copy(), json.loads(signed.files[row["proof"]]), deepcopy(signed.lock[row["sha256"]]["publisher"])


@pytest.mark.parametrize("mode", ["wrong-name", "version", "wrong-file", "wrong-hash", "missing", "tamper",
                                  "expired", "unknown", "wrong-key-map", "historical-current"])
def test_real_npm_rejects_mismatched_material(signed, mode):
    row, doc, _ = _example(signed, "npm", "historical-key" if mode == "historical-current" else "registry-key")
    keys = deepcopy(signed.keys)
    if mode in ("wrong-name", "version"):
        row["name" if mode == "wrong-name" else "version"] += "x"
    if mode == "wrong-file":
        doc = next(json.loads(signed.files[other["proof"]]) for other in signed.rows
                   if other["kind"] == "npm" and other["sha256"] != row["sha256"])
    if mode == "wrong-hash":
        row["sha512"] = "f" * 128
    if mode == "missing":
        doc["signatures"] = []
    if mode == "tamper":
        doc["signatures"][-1]["sig"] = b64encode(b"changed").decode()
    if mode == "unknown":
        doc["signatures"][0]["keyid"] = "unknown"
    if mode == "wrong-key-map":
        keys["alias"] = keys[reg.CURRENT_KEY]
        for signature in doc["signatures"]:
            signature["keyid"] = "alias"
    if mode == "expired":
        keys[reg.CURRENT_KEY]["expires"] = "2000-01-01T00:00:00Z"
    if mode == "historical-current":
        keys[reg.HISTORICAL_KEY]["expires"] = None
    with pytest.raises(ValueError):
        reg.verify_registry(row, doc, keys)


@pytest.mark.parametrize("mode", ["issuer", "identity", "workflow", "commit", "hash", "package", "signature"])
def test_real_slsa_rejects_mismatched_material(signed, mode, monkeypatch):
    from sigstore.errors import VerificationError
    from sigstore.verify import Verifier
    row, doc, policy = _example(signed, "npm")
    bundle = doc["bundle"]
    if mode == "issuer":
        monkeypatch.setattr(reg, "OIDC", "https://example.invalid")
    if mode == "identity":
        policy["signer"] += "-other"
    if mode == "workflow":
        policy["workflow"]["ref"] = "refs/tags/wrong"
    if mode == "commit":
        policy["commit"] = "0" * 40
    if mode == "hash":
        row["sha512"] = "f" * 128
    if mode == "package":
        row["name"] += "x"
    if mode == "signature":
        bundle["dsseEnvelope"]["signatures"][0]["sig"] = b64encode(b"invalid").decode()
    with pytest.raises((VerificationError, ValueError)):
        reg.verify_slsa(Verifier.production(offline=True), bundle, row, policy)


@pytest.mark.parametrize("mode", ["identity", "name", "hash", "missing", "different"])
def test_real_wheel_rejects_mismatched_material(signed, mode):
    from pypi_attestations import VerificationError
    row, doc, policy = _example(signed, "wheel")
    if mode == "identity":
        policy["repository"] += "-other"
    if mode == "name":
        row["member"] = "wheels/other-0.9-py3-none-any.whl"
    if mode == "hash":
        row["sha256"] = "0" * 64
    if mode == "missing":
        doc["bundle"]["attestation_bundles"] = []
    if mode == "different":
        doc = next(json.loads(signed.files[other["proof"]]) for other in signed.rows
                   if other["kind"] == "wheel" and other["attestation"] and other["sha256"] != row["sha256"])
    with pytest.raises((VerificationError, ValueError)):
        reg.verify_publish(doc["bundle"], row, policy)


@pytest.mark.parametrize("case", ["keys", "lock", "replaced", "missing"])
def test_audit_refuses_inconsistent_inputs(tmp_path, signed, case, monkeypatch):
    # Use already authenticated payload rows to isolate evidence pinning.
    monkeypatch.setattr(reg, "packages", lambda _, *, number: {r["sha256"]: r for r in signed.rows})
    root = tmp_path.resolve()
    for name, data in signed.files.items():
        (root / Path(name).name).write_bytes(data)
    if case == "keys":
        (root / "keys.json").write_bytes(signed.files["registry/keys.json"] + b"\n")
    if case == "lock":
        bad = root / "lock.json"
        bad.write_bytes(reg.LOCK.read_bytes() + b"\n")
        monkeypatch.setattr(reg, "LOCK", bad)
    first, second = sorted(r["proof"] for r in signed.rows)[:2]
    if case == "replaced":
        (root / Path(first).name).write_bytes(signed.files[second])
    if case == "missing":
        (root / Path(first).name).unlink()
        with pytest.raises(FileNotFoundError):
            reg.audit(signed.media, root)
        return
    with pytest.raises(ValueError, match="지문"):
        reg.audit(signed.media, root)
