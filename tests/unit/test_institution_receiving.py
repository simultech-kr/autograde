"""End-to-end receipt of seven small local artifacts. Never use an operator's signing key."""
from base64 import b64encode
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

import pytest

from scripts import build_institution_receiving as builder
from scripts import build_portal_ux_handoff as handoff
from scripts.institution_receiving import receive as check


PIN = "f9e671f5cacee5bd5f2abcf774f8d330aabca5710e605e708859b5798bdc82e6"
KEYGEN = "/usr/bin/ssh-keygen"
COMMENT = "test-private-comment@example.invalid"
FILES = {name: b"fixture:" + name.encode() for name in sorted([*handoff.NAMES.values(), "START.html", "SHA256SUMS"])}


def digest(data):
    return sha256(data).hexdigest()


def test_release_covers_exactly_the_issued_five_zips_and_two_instructions():
    raw = builder.manifest()
    assert digest(raw) == check.PIN == PIN
    rows = check.items(raw)
    expected = {name: handoff.PINS[k] for k, name in handoff.NAMES.items()}
    expected.update({name: digest(data) for name, data in handoff.pages().items()})
    assert {row["name"]: row["sha256"] for row in rows} == expected
    assert all(row["release"] == "R10.49.50" and row["audience"] == "institution" for row in rows)
    assert json.loads(raw)["production_approved"] is False
    for edited in [raw + b" ", raw.replace(b"10.49.50", b"10.49.49"), raw.replace(b"institution", b"instructor")]:
        with pytest.raises(ValueError):
            check.items(edited)
    page = builder.screen(raw)
    assert b"@@" not in page and b64encode(raw) in page


@pytest.mark.parametrize("fault", ["tail", "short", "long", "whole", "segment"])
def test_transfer_checks_chunk_boundaries_and_whole_digest(monkeypatch, fault):
    monkeypatch.setattr(check.verifier, "_CHUNK", 4)
    data = b"0123456789"
    row = dict(name="file", size=len(data), sha256=digest(data),
               chunks=[digest(data[offset:offset + 4]) for offset in range(0, len(data), 4)])
    check._transfer(BytesIO(data), row, None)
    if fault == "tail":
        data = data[:-1] + b"X"
    elif fault == "short":
        data = data[:-1]
    elif fault == "long":
        data += b"!"
    elif fault == "whole":
        row["sha256"] = digest(b"different")
    else:
        row["chunks"][1] = digest(b"different")
    with pytest.raises(ValueError):
        check._transfer(BytesIO(data), row, None)


@pytest.fixture(scope="module")
def signed():
    if not Path(KEYGEN).is_file() or sys.platform not in {"linux", "darwin"}:
        pytest.skip("Requires Ubuntu or macOS with OpenSSH")
    rows = [dict(name=name, audience="institution", release="R10.49.50", size=len(data),
                 chunks=[digest(data)], sha256=digest(data)) for name, data in FILES.items()]
    raw = json.dumps(dict(schema="autograde.delivery.v1", production_approved=False, artifacts=rows)).encode()
    with TemporaryDirectory() as folder:
        work = Path(folder).resolve()

        def ssh(*args, data=b""):
            return subprocess.run([KEYGEN, *args], input=data, capture_output=True, check=True, timeout=15, cwd=work,
                                  env={"HOME": str(work), "LC_ALL": "C", "SSH_ASKPASS_REQUIRE": "never"}).stdout

        ssh("-q", "-t", "ed25519", "-N", "", "-C", COMMENT, "-f", "temporary")
        pub = (work / "temporary.pub").read_bytes()
        pin = ssh("-lf", "temporary.pub", "-E", "sha256").decode().split()[1]

        def sign(data, namespace=check.NAMESPACE):
            return ssh("-Y", "sign", "-f", "temporary", "-n", namespace, "-O", "hashalg=sha512", data=data)

        proofs = {"ok": sign(raw), "other": sign(raw + b" "), "practice": sign(raw, "autograde-practice-v1@simultech-kr")}
    assert not work.exists()
    return raw, proofs, pub, pin


@pytest.fixture
def media(tmp_path, signed, monkeypatch):
    raw, proofs, public, pin = signed
    root = tmp_path.resolve()
    src, dest = root / "original", root / "received"
    src.mkdir()
    for name, data in FILES.items():
        (src / name).write_bytes(data)
    monkeypatch.setattr(check, "PIN", digest(raw))
    monkeypatch.setattr(builder, "manifest", lambda: raw)
    proof, key = root / "test.sig", root / "test.pub"
    proof.write_bytes(proofs["ok"])
    key.write_bytes(public)
    record = builder.stage(src, dest, proof, key, pin)
    assert record["signature_verified"] and not record["production_approved"] and record["files"] == 7
    assert COMMENT.encode() not in (dest / "publisher.pub").read_bytes()
    return dest, root / "verified"


def snapshot(folder):
    return {p.relative_to(folder): p.read_bytes() for p in folder.rglob("*") if p.is_file()}


def clean(output):
    assert not os.path.lexists(output)
    assert not list(output.parent.glob(".ag-receive-*"))


def test_checked_copy_only_contains_reviewed_bytes_and_a_minimal_unsigned_record(media, signed):
    raw, proofs, public, pin = signed
    src, out = media
    for folder in (src, src / "artifacts"):
        (folder / ".DS_Store").write_bytes(b"folder metadata")
    before = snapshot(src)
    assert check.receive(raw, src, pin)["signature_verified"]
    clean(out)
    receipt = check.receive(raw, src, pin, out)
    assert snapshot(src) == before
    assert {p.name for p in out.iterdir()} == {"artifacts", "receipt.json"}
    assert {p.name: p.read_bytes() for p in (out / "artifacts").iterdir()} == FILES
    assert all(not p.stat().st_mode & 0o077 for p in [out, *out.rglob("*")])
    assert all(not p.samefile(src / "artifacts" / p.name) for p in (out / "artifacts").iterdir())
    record = (out / "receipt.json").read_bytes()
    assert json.loads(record) == receipt
    assert receipt["signature_verified"] is True and receipt["signer_fingerprint"] == pin
    assert receipt["manifest_sha256"] == digest(raw) and receipt["signature_sha256"] == digest(proofs["ok"])
    assert receipt["receipt_signed"] is receipt["production_approved"] is False
    assert receipt["artifacts"] == [{k: v for k, v in r.items() if k != "chunks"} for r in check.items(raw)]
    for private in [os.fsencode(src.parent), public.split()[1], COMMENT.encode(), b"folder metadata", b"fixture:", b"SSH SIGNATURE"]:
        assert private not in record


@pytest.mark.parametrize("name", sorted(FILES))
def test_same_size_change_in_any_of_seven_files_aborts_copy(media, signed, name):
    src, out = media
    path = src / "artifacts" / name
    path.write_bytes(b"!" + FILES[name][1:])
    with pytest.raises(ValueError) as error:
        check.receive(signed[0], src, signed[-1], out)
    assert name in str(error.value)
    clean(out)


@pytest.mark.parametrize("fault", ["practice", "other", "wrong-fingerprint", "different-list", "oversized"])
def test_authentication_failure_precedes_reading_any_artifact(media, signed, monkeypatch, fault):
    raw, proofs, _, pin = signed
    src, out = media
    if fault in proofs:
        (src / "delivery.json.sig").write_bytes(proofs[fault])
    elif fault == "wrong-fingerprint":
        pin = pin[:7] + ("A" if pin[7] != "A" else "B") + pin[8:]
    elif fault == "different-list":
        (src / "delivery.json").write_bytes(raw.replace(b"10.49.50", b"10.49.49"))
    else:
        (src / "delivery.json.sig").write_bytes(b"-" * 4097)
    monkeypatch.setattr(check, "inspect_files", lambda *args: pytest.fail("Read unsigned media"))
    with pytest.raises(ValueError):
        check.receive(raw, src, pin, out)
    clean(out)


@pytest.mark.parametrize("rel", [".", "artifacts"])
@pytest.mark.parametrize("fault", ["extra", "missing", "symlink", "hardlink", "linked-finder-file", "folder-link"])
def test_no_unexpected_or_aliased_objects(media, signed, fault, rel):
    src, out = media
    folder = src / rel
    item = folder / ("publisher.pub" if rel == "." else "SHA256SUMS")
    if fault == "extra":
        (folder / "extra.txt").write_text("do not copy")
    elif fault == "missing":
        item.unlink()
    elif fault == "linked-finder-file":
        (folder / ".DS_Store").symlink_to(src.parent / "test.pub")
    else:
        original = folder if fault == "folder-link" else item
        moved = original.rename(src.parent / "moved")
        (original.hardlink_to if fault == "hardlink" else original.symlink_to)(moved)
    with pytest.raises(ValueError):
        check.receive(signed[0], src, signed[-1], out)
    clean(out)


@pytest.mark.parametrize("phase", ["stage", "receive"])
def test_write_failure_rolls_back_and_preserves_input(media, signed, monkeypatch, phase):
    src, out = media
    before = snapshot(src.parent)
    sync = os.fsync
    writes = 0

    def interrupted(fd):
        nonlocal writes
        writes += 1
        if writes == 4:
            raise OSError("synthetic storage fault")
        sync(fd)

    monkeypatch.setattr(os, "fsync", interrupted)
    with pytest.raises(OSError, match="synthetic storage fault"):
        if phase == "receive":
            check.receive(signed[0], src, signed[-1], out)
        else:
            builder.stage(src.parent / "original", out, src.parent / "test.sig", src.parent / "test.pub", signed[-1])
    clean(out)
    assert snapshot(src.parent) == before


def test_destination_created_during_copy_is_not_replaced(media, signed, monkeypatch):
    src, out = media
    publish = check._publish

    def collision(stage, output):
        output.mkdir()
        publish(stage, output)

    monkeypatch.setattr(check, "_publish", collision)
    with pytest.raises(FileExistsError):
        check.receive(signed[0], src, signed[-1], out)
    assert out.is_dir() and not list(out.iterdir())
    assert not list(out.parent.glob(".ag-receive-*"))


@pytest.mark.parametrize("when", ["copy", "check-copy"])
def test_already_read_source_changed_before_verification_finishes(media, signed, monkeypatch, when):
    src, out = media
    name = next(iter(FILES))
    original = src / "artifacts" / name
    transfer = check._transfer
    changed = False

    def write_during_scan(source, row, dest):
        nonlocal changed
        transfer(source, row, dest)
        if row["name"] == name and ((dest is None) == (when == "check-copy")):
            changed = True
            original.write_bytes(b"!" + FILES[name][1:])

    monkeypatch.setattr(check, "_transfer", write_during_scan)
    with pytest.raises(ValueError):
        check.receive(signed[0], src, signed[-1], out)
    assert changed
    clean(out)


def test_publisher_aborts_if_original_changes_while_rechecking_delivery(media, signed, monkeypatch):
    src, out = media
    folder = src.parent / "original"
    recheck = check.receive

    def changed(*args):
        record = recheck(*args)
        path = folder / "START.html"
        path.write_bytes(b"!" + path.read_bytes()[1:])
        return record

    monkeypatch.setattr(check, "receive", changed)
    with pytest.raises(ValueError, match="원본"):
        builder.stage(folder, out, src.parent / "test.sig", src.parent / "test.pub", signed[-1])
    clean(out)


@pytest.mark.parametrize("command", ["prepare", "stage", "receive"])
def test_original_and_existing_destinations_are_never_modified(media, signed, command):
    src, out = media
    before = snapshot(src.parent)
    folder = src if command == "receive" else src.parent / "original"
    targets = [folder, folder / "nested", src.parent / "test.pub"]
    case_alias = folder.with_name(folder.name.upper())
    if case_alias.exists() and case_alias.samefile(folder):
        targets.append(case_alias / "nested")
    for dest in targets:
        with pytest.raises((FileExistsError, ValueError)):
            if command == "receive":
                check.receive(signed[0], folder, signed[-1], dest)
            elif command == "stage":
                builder.stage(folder, dest, src.parent / "test.sig", src.parent / "test.pub", signed[-1])
            else:
                builder.prepare(folder, dest)
        assert snapshot(src.parent) == before
    clean(out)


def test_zipapp_offline_accepts_only_explicit_modes_and_never_logs_the_inputs(media, signed, monkeypatch):
    raw, _, _, pin = signed
    src, out = media
    base = src.parent
    # Only this throwaway zipapp knows the fixture's manifest pin.
    here = shutil.copytree(builder.HERE, base / "source", ignore=shutil.ignore_patterns("__pycache__"))
    code = here / "receive.py"
    code.write_text(code.read_text().replace(PIN, digest(raw)))
    monkeypatch.setattr(builder, "HERE", here)
    tools = base / "tools"
    report = builder.prepare(base / "original", tools)
    assert report == builder.prepare(base / "original", tools, check_only=True)
    assert report["production_approved"] is report["signed"] is False
    with ZipFile(tools / builder.TOOL) as archive:
        assert archive.read("delivery.json") == raw
        assert not any(n.endswith((".sig", ".pub")) for n in archive.namelist())
    args = [sys.executable, "-ISB", tools / "Autograde-Receive.pyz", "--received", src, "--fingerprint", pin]

    def run(options, code):
        result = subprocess.run([*args, *options], capture_output=True, timeout=15, cwd=base)
        assert result.returncode == code, result.stderr.decode()
        assert (not result.stdout if code else not result.stderr)
        for private in [pin.encode(), os.fsencode(base), COMMENT.encode(), b"fixture:"]:
            assert private not in result.stdout + result.stderr

    for invalid in [[], ["--check", "--output", out], ["--check", "--received", src],
                    ["--check", "--fingerprint", pin], ["--output", out, "--output", out]]:
        run(invalid, 2)
    run(["--check"], 0)
    clean(out)
    run(["--output", out], 0)
    assert (out / "receipt.json").is_file()
    run(["--output", out], 1)
    (tools / "VERIFY.html").write_text("changed")
    with pytest.raises(ValueError):
        builder.prepare(base / "original", tools, check_only=True)


@pytest.mark.parametrize("command", ["prepare", "stage"])
def test_publisher_rejects_duplicate_arguments(tmp_path, command):
    args = [sys.executable, "-ISB", builder.__file__, command, "--folder", ".", "--output", "out", "--folder", "alias"]
    if command == "stage":
        args.extend(["--signature", "proof", "--public-key", "key", "--fingerprint", "dummy"])
    result = subprocess.run(args, cwd=tmp_path, timeout=15, capture_output=True)
    assert result.returncode == 2 and not result.stdout and "한 번만" in result.stderr.decode()
    assert not list(tmp_path.iterdir())
