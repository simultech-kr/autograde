"""Detached review receipts. Only disposable Ed25519 fixtures are used."""
from dataclasses import replace
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

from scripts.portal_followup import responses as app


SSH = "/usr/bin/ssh-keygen"
pytestmark = pytest.mark.skipif(os.name != "posix" or not Path(SSH).is_file(), reason="OpenSSH on macOS or Ubuntu")
FIRST, SECOND = "component-0093", "component-0043"


def _ssh(directory, *args):
    return subprocess.run([SSH, *args], cwd=directory, env={"LC_ALL": "C", "HOME": str(directory)},
                          capture_output=True, check=True, timeout=10).stdout


@pytest.fixture(scope="module")
def signer(tmp_path_factory):
    base = tmp_path_factory.mktemp("synthetic-reviewers").resolve()
    result = []
    for key in ("operator", "reviewer"):
        _ssh(base, "-q", "-t", "ed25519", "-N", "", "-C", "synthetic-only", "-f", key)
        pin = _ssh(base, "-lf", key + ".pub").decode().split()[1]
        result.append((base / (key + ".pub"), pin))
    return result


def _index_data(cases, number=53):
    spec = app.for_number(number)
    keys = [f"{e}/{p}" for e in ("standard", "google")
            for p in ("macos-arm64", "ubuntu-amd64", "ubuntu-arm64")]
    profiles = []
    for key in [*keys, "update"]:
        name = spec.release.UPDATE if key == "update" else f"Autograde-Server-{spec.version}-{key.replace('/', '-')}.zip"
        ids = [r["id"] for r in cases if (r["update"] if key == "update" else key in r["targets"])]
        profiles.append(dict(key=key, file=name, sha256=spec.release.DELIVERIES[name], cases=ids))
    return dict(cases=cases, profiles=profiles, release=spec.version, review_sha256=spec.review_sha256, **app.FLAGS)


def _write_index(path, data):
    path.parent.mkdir(exist_ok=True)
    path.write_bytes(app._encode(data))
    return path, sha256(path.read_bytes()).hexdigest()


@pytest.fixture
def board(tmp_path, monkeypatch):
    # Keep the unit suite independent of the separately delivered ZIPs.
    ids = [FIRST, SECOND, *(f"component-{n:04d}" for n in range(100, 141))]
    targets = [f"{e}/{p}" for e in ("standard", "google")
               for p in ("macos-arm64", "ubuntu-amd64", "ubuntu-arm64")]
    cases = [dict(id=k, sha256=sha256(k.encode()).hexdigest(), title="시험", update=i == 0,
                  targets=targets if i != 1 else ["google/ubuntu-arm64"]) for i, k in enumerate(ids)]
    scope = sorted([c["id"], c["sha256"], sorted(c["targets"]), c["update"]] for c in cases)
    monkeypatch.setattr(app, "SCOPE", sha256(json.dumps(scope, separators=(",", ":")).encode()).hexdigest())
    return _write_index(tmp_path.resolve() / "immutable/index.json", _index_data(cases))


@pytest.fixture
def pair(tmp_path, board, monkeypatch):
    # The same component and reply may exist in both releases. Only an unrelated
    # component changes, as in the reviewed .53 -> .54 package inventories.
    cases = json.loads(board[0].read_bytes())["cases"]
    cases[-1]["sha256"] = sha256(b"new synthetic server").hexdigest()
    scope = sorted([c["id"], c["sha256"], sorted(c["targets"]), c["update"]] for c in cases)
    pin = sha256(json.dumps(scope, separators=(",", ":")).encode()).hexdigest()
    spec = app.for_number(54)
    monkeypatch.setitem(app._SUPPORTED, spec.version, replace(spec, scope=pin))
    newer = _write_index(tmp_path.resolve() / "new/index.json", _index_data(cases, 54))
    return {53: board, 54: newer}


def _folder(tmp_path, name="round-1"):
    folder = tmp_path.resolve() / name
    folder.mkdir()
    (folder / "one.txt").write_text("모의 회신 A")
    (folder / "two.txt").write_text("모의 회신 B")
    return folder


def _sign(folder, inspector, namespace=app.NAMESPACE):
    pub, fp = inspector
    _ssh(folder, "-Y", "sign", "-f", str(pub.with_suffix("")), "-n", namespace, app.RECEIPT)
    return folder, pub, fp


def _items():
    return [(FIRST, "reviewed", "one.txt"), (SECOND, "needs-info", "two.txt")]


def test_offline_status_and_two_independent_signers(tmp_path, board, signer):
    assert len(app.status(*board, [])["pending"]) == 43
    first, second = _folder(tmp_path), _folder(tmp_path, "round-2")
    app.prepare(*board, first, signer[0][1], _items())
    app.prepare(*board, second, signer[1][1], [("component-0100", "received", "two.txt")])
    assert (first / app.RECEIPT).stat().st_mode & 0o077 == 0
    batches = [_sign(first, signer[0]), _sign(second, signer[1])]
    with pytest.raises(ValueError):
        app.prepare(*board, first, signer[0][1], _items())
    status = app.status(*board, batches)
    assert status["verified_batches"] == 2 and len(status["pending"]) == 42
    assert all(status[k] is False for k in app.FLAGS)
    assert [r["state"] for r in status["cases"][:4]] == ["reviewed", "needs-info", "received", "missing"]
    assert status["profiles"][-1]["pending"] == []
    assert SECOND in status["profiles"][-2]["pending"] and SECOND not in status["profiles"][0]["pending"]
    assert not any(x in str(status) for x in ["모의 회신", str(tmp_path), "synthetic-only", "one.txt"])
    assert status == app.status(*board, batches[::-1])


def test_all_answered_still_not_authorized(tmp_path, board, signer):
    folder = _folder(tmp_path)
    app.prepare(*board, folder, signer[0][1], [(c["id"], "reviewed", "one.txt")
                                              for c in json.loads(board[0].read_bytes())["cases"]])
    result = app.status(*board, [_sign(folder, signer[0])])
    assert result["pending"] == [] and all(not p["pending"] for p in result["profiles"])
    assert all(result[k] is False for k in app.FLAGS)


@pytest.mark.parametrize("fault", ["tampered", "changed-document", "missing", "wrong-public", "wrong-pin",
                                   "wrong-purpose", "wrong-index", "stale-receipt", "duplicate", "missing-signature",
                                   "missing-key", "missing-response", "conflicting", "document-link", "signature-link"])
def test_response_rejections(tmp_path, board, signer, fault):
    folder = _folder(tmp_path)
    app.prepare(*board, folder, signer[0][1], _items())
    manifest, signature = folder / app.RECEIPT, folder / (app.RECEIPT + ".sig")
    batch = _sign(folder, signer[0], "autograde-evaluation-v1@simultech-kr" if fault == "wrong-purpose" else app.NAMESPACE)
    batches = [batch]
    if fault == "tampered":
        manifest.write_bytes(manifest.read_bytes().replace(b"needs-info", b"reviewed"))
    if fault == "changed-document":
        (folder / "one.txt").write_text("모의 회신 C")
    if fault == "missing":
        (folder / "one.txt").unlink()
    if fault == "wrong-public":
        batches = [(folder, *signer[1])]
    if fault == "wrong-pin":
        batches = [(folder, signer[0][0], signer[1][1])]
    if fault == "wrong-index":
        board = (board[0], "0" * 64)
    if fault == "stale-receipt":
        board = _write_index(board[0], dict(json.loads(board[0].read_bytes()), revision=2))
    if fault == "duplicate":
        batches.append(batch)
    if fault == "conflicting":
        other = _folder(tmp_path, "conflict")
        app.prepare(*board, other, signer[1][1], [(FIRST, "received", "two.txt")])
        batches.append(_sign(other, signer[1]))
    if fault == "missing-key":
        batches = [(folder, folder / "absent.pub", signer[0][1])]
    if fault == "missing-signature":
        signature.unlink()
    if fault == "missing-response":
        manifest.unlink()
    if fault in ("document-link", "signature-link"):
        dest = signature if fault == "signature-link" else folder / "one.txt"
        link = dest.rename(folder / "backup")
        dest.symlink_to(link)
    with pytest.raises((ValueError, OSError)):
        app.status(*board, batches)


@pytest.mark.parametrize("fault", ["unknown", "duplicate", "unauthorized", "nested", "absolute", "case",
                                   "inside", "empty", "no-rows", "hardlink", "link-dir", "signature", "sparse"])
def test_refuse_unsafe_or_invalid_preparation(tmp_path, board, signer, fault):
    folder = _folder(tmp_path)
    items = _items()
    if fault == "unknown":
        items[1] = ("unknown", "reviewed", "two.txt")
    if fault == "duplicate":
        items.append(items[0])
    if fault == "unauthorized":
        items[0] = (FIRST, "approved", "one.txt")
    if fault == "nested":
        items[0] = (FIRST, "reviewed", "../round-1/one.txt")
    if fault == "absolute":
        items[0] = (FIRST, "reviewed", str(folder / "one.txt"))
    if fault == "case":
        items[1] = (SECOND, "reviewed", "ONE.TXT")
    if fault == "inside":
        folder = _folder(tmp_path, "immutable/sub")
    if fault == "empty":
        (folder / "one.txt").write_bytes(b"")
    if fault == "sparse":
        with (folder / "one.txt").open("wb") as out:
            out.truncate((128 << 20) + 1)
    if fault == "no-rows":
        items = []
    if fault == "hardlink":
        os.link(folder / "one.txt", folder / "alias")
    if fault == "link-dir":
        link = folder.parent / "alias"
        link.symlink_to(folder)
        folder = link
    if fault == "signature":
        (folder / (app.RECEIPT + ".sig")).write_bytes(b"keep")
    with pytest.raises(ValueError):
        app.prepare(*board, folder, signer[0][1], items)
    assert not (folder / app.RECEIPT).exists()


@pytest.mark.parametrize("fault", ["release", "rights", "missing-case", "duplicate", "target", "patch", "package",
                                   "profile-cases", "profile-digest", "profile-removed", "wrong-id", "board"])
def test_reject_inconsistent_index_even_with_new_pin(board, fault):
    content = json.loads(board[0].read_bytes())
    first = content["cases"][0]
    if fault == "release":
        content["release"] = "R10.49.54"
    if fault == "rights":
        content["production_approved"] = True
    if fault == "missing-case":
        content["cases"].pop()
    if fault == "duplicate":
        content["cases"].append(first)
    if fault == "target":
        first["targets"].pop()
    if fault == "patch":
        first["update"] = False
    if fault == "package":
        first["sha256"] = "0" * 64
    if fault == "profile-cases":
        content["profiles"][0]["cases"].pop()
    if fault == "profile-digest":
        content["profiles"][0]["sha256"] = "0" * 64
    if fault == "profile-removed":
        content["profiles"].pop()
    if fault == "wrong-id":
        first["id"] = "component-0099"
    if fault == "board":
        content["review_sha256"] = "0" * 64
    with pytest.raises(ValueError):
        app.status(*_write_index(board[0], content), [])


@pytest.mark.parametrize("source,target", [(53, 54), (54, 53)])
def test_signed_receipt_bound_to_its_release(tmp_path, pair, signer, source, target):
    folder = _folder(tmp_path)
    app.prepare(*pair[source], folder, signer[0][1], _items())
    manifest = json.loads((folder / app.RECEIPT).read_bytes())
    assert manifest["release"] == app.for_number(source).version
    assert manifest["index_sha256"] == pair[source][1]
    batch = _sign(folder, signer[0])
    result = app.status(*pair[source], [batch])
    assert result["release"] == manifest["release"] and len(result["pending"]) == 42
    assert result["profiles"][-1]["file"] == app.for_number(source).release.UPDATE
    assert all(result[k] is False for k in app.FLAGS)
    with pytest.raises(ValueError):
        app.status(*pair[target], [batch])
    # A valid signature for the wrong release fails even with the correct index pin.
    other = _folder(tmp_path, "signed-for-wrong-release")
    manifest["index_sha256"] = pair[target][1]
    (other / app.RECEIPT).write_bytes(app._encode(manifest))
    other_batch = _sign(other, signer[0])
    with pytest.raises(ValueError):
        app.status(*pair[target], [other_batch])
    assert app.status(*pair[target], [])["verified_batches"] == 0


@pytest.mark.parametrize("part", ["release", "review_sha256", "cases", "installer", "update"])
def test_reject_legacy_parts_in_new_index(pair, part):
    older, newer = [json.loads(pair[n][0].read_bytes()) for n in (53, 54)]
    if part in ("installer", "update"):
        index = 0 if part == "installer" else -1
        newer["profiles"][index] = older["profiles"][index]
    else:
        newer[part] = older[part]
    with pytest.raises(ValueError):
        app.status(*_write_index(pair[54][0], newer), [])


@pytest.mark.parametrize("number", [53, 54])
def test_real_catalog_cli_and_exact_namespace(tmp_path, signer, number):
    media = Path(os.environ.get("AUTOGRADE_SOURCE_TEST_KITS", Path(__file__).resolve().parents[3] / "output"))
    spec = app.for_number(number)
    source = media / spec.review / "index.json"
    if not source.exists() and "AUTOGRADE_SOURCE_TEST_KITS" not in os.environ:
        pytest.skip(f"Supply {spec.version} review kit")
    path, pin = _write_index(tmp_path.resolve() / "immutable/index.json",
                             _index_data(json.loads(source.read_bytes())["rows"], number))
    folder = _folder(tmp_path)
    pub, fingerprint = signer[0]

    def cli(action, *extra):
        return subprocess.run([sys.executable, "-ISB", app.__file__, action, "--index", str(path), "--index-sha256",
                               pin, *extra], capture_output=True, timeout=12)

    prepared = cli("prepare", "--directory", str(folder), "--fingerprint", fingerprint,
                   "--item", FIRST, "reviewed", "one.txt", "--item", SECOND, "received", "two.txt")
    assert prepared.returncode == 0, prepared.stderr.decode()
    _sign(folder, signer[0])
    params = ("--batch", str(folder), str(pub), fingerprint)
    checked = cli("status", *params, "--json")
    assert checked.returncode == 0, checked.stderr.decode()
    report = json.loads(checked.stdout)
    assert report["release"] == spec.version
    assert [p["total"] for p in report["profiles"]] == [33, 33, 34, 34, 34, 35, 8]
    assert len(report["cases"]) == 43 and len(report["pending"]) == 42
    assert all(not report[key] for key in app.FLAGS)
    assert "미완료" in cli("status", *params).stdout.decode()
    failed = cli("status", *params, "--json", "--index-sha256", pin)
    assert failed.returncode != 0 and not failed.stdout
