"""Regression checks for the standalone .62 admin verifier. No issuer keys are required."""
from base64 import b64decode, b64encode
from hashlib import sha256
from html.parser import HTMLParser
from io import BytesIO
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from zipfile import ZipFile

import pytest

if os.name != "posix":
    pytest.skip("The recipient checks require POSIX file handles", allow_module_level=True)

from scripts import build_admin_verifier as builder
from scripts.receipt_source import institution, recipient


PIN = "8b82f8f632452dfaddd364b5f4d159ab47c0ea9bb95d41ec1b82c9c7cd0c7db3"
NAMES = {"START.html", "SHA256SUMS", "UPDATE.md", "REPLACEMENT.md", *institution.ISSUED}


def unpack(raw):
    with ZipFile(BytesIO(raw)) as archive:
        assert len(archive.namelist()) == len(set(archive.namelist()))
        return {n: archive.read(n) for n in archive.namelist()}


def test_fixed_inventory_and_reproducible_standalone_tools():
    raw = builder.manifest()
    assert sha256(raw).hexdigest() == recipient.PIN == PIN
    rows = {r["name"]: r for r in recipient.catalog(raw)}
    assert rows.keys() == NAMES
    assert all(r["audience"] == "institution" and r["release"] == "R10.49.62" for r in rows.values())
    assert rows["SHA256SUMS"]["sha256"] == institution.HANDOFF
    for name, pin in institution.ISSUED.items():
        assert rows[name]["sha256"] == pin
    files = builder.contents()
    assert files == builder.contents()
    assert files.keys() == {"VERIFY.html", "delivery.json", "README.md", builder.CLI, builder.TOOL, "SHA256SUMS"}
    outer = unpack(files[builder.TOOL])
    assert sha256(files[builder.TOOL]).hexdigest() == institution.VERIFIER
    assert outer == {k: v for k, v in files.items() if k != builder.TOOL}
    listing = "".join(f"{sha256(outer[k]).hexdigest()}  {k}\n" for k in sorted(outer) if k != "SHA256SUMS")
    assert listing.encode() == outer["SHA256SUMS"]
    assert outer["delivery.json"] == raw
    cli = unpack(outer[builder.CLI])
    assert cli.keys() == {"__main__.py", "receive.py", "verifier.py", "recipient.py"}
    assert b64encode(raw) in cli["__main__.py"] and PIN.encode() in cli["recipient.py"]


@pytest.mark.parametrize("operation", [recipient.catalog, builder.browser, builder.terminal])
def test_semantically_equivalent_but_unreviewed_manifest_rejected(operation):
    raw = builder.manifest()
    assert json.loads(raw) == json.loads(raw + b"\n")
    with pytest.raises(ValueError):
        operation(raw + b"\n")


class OfflinePage(HTMLParser):
    def __init__(self):
        super().__init__()
        self.csp = []
        self.script_types = []

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        assert tag not in {"base", "object", "iframe", "form", "link", "embed"}
        assert not any(n.startswith("on") or n in {"src", "style", "srcset", "action"} for n in values)
        if "href" in values:
            assert values["href"].startswith("#")
        if tag == "script":
            self.script_types.append(values.get("type"))
        if tag == "meta" and "http-equiv" in values:
            assert values["http-equiv"].lower() == "content-security-policy"
            self.csp.append(values["content"])


def test_no_external_resources_and_csp_binds_both_exact_blocks():
    raw = builder.manifest()
    page = builder.browser(raw).decode()
    check = OfflinePage()
    check.feed(page)
    check.close()
    assert check.script_types == ["application/octet-stream", None]
    policy, = check.csp
    expected = {"default-src 'none'", "object-src 'none'", "base-uri 'none'", "form-action 'none'"}
    for tag in ("script", "style"):
        block, = re.findall(f"<{tag}>(.*?)</{tag}>", page, flags=re.S)
        expected.add(f"{tag}-src 'sha256-{b64encode(sha256(block.encode()).digest()).decode()}'")
    assert set(policy.split("; ")) == expected
    payload, = re.findall('<script type="application/octet-stream" id="manifest">([^<]*)</script>', page)
    assert b64decode(payload, validate=True) == raw
    assert PIN in page and builder.receive.NAMESPACE in page
    assert not re.search("__(CSS|CSP|MANIFEST|SCRIPT)__", page)


@pytest.fixture
def tiny(tmp_path, monkeypatch):
    # Only the in-process recipient uses this miniature, test-specific pin.
    # Standalone products and CLI tests above and below use the reviewed manifest.
    folder = tmp_path.resolve() / "received"
    folder.mkdir()
    data = json.loads(builder.manifest())
    for row in data["artifacts"]:
        blob = ("mock " + row["name"]).encode()
        pin = sha256(blob).hexdigest()
        row.update(size=len(blob), sha256=pin, chunks=[pin])
        (folder / row["name"]).write_bytes(blob)
    raw = json.dumps(data).encode()
    monkeypatch.setattr(recipient, "PIN", sha256(raw).hexdigest())
    return folder, raw


def test_files_only_reports_scope_without_a_receipt(tiny):
    folder, raw = tiny
    (folder / ".DS_Store").write_bytes(b"finder")
    result = recipient.accept(raw, folder, files_only=True)
    assert result["files"] == 6 and result["files_matched"] and result["internal_only"]
    assert result["includes_server_source"] and result["includes_private_grading_material"]
    assert all(result[k] is False for k in ("signature_verified", "receipt_signed", "copied",
                                            "production_approved", "redistribution_approved"))
    assert {p.name for p in folder.iterdir()} == NAMES | {".DS_Store"}


@pytest.mark.parametrize("issue", ["changed", "size", "missing", "extra", "soft", "hard", "folder-link"])
def test_reject_extra_changed_or_aliased_files(tiny, issue):
    folder, raw = tiny
    start = folder / "START.html"
    outside = folder.parent / "untouched"
    outside.write_bytes(start.read_bytes())
    if issue == "changed":
        start.write_bytes(b"X" + start.read_bytes()[1:])
    elif issue == "size":
        start.write_bytes(b"")
    elif issue == "extra":
        (folder / "delivery.json.sig").write_bytes(b"extra")
    elif issue == "folder-link":
        link = folder.parent / "alias"
        link.symlink_to(folder, target_is_directory=True)
        folder = link
    else:
        start.unlink()
        if issue == "soft":
            start.symlink_to(outside)
        if issue == "hard":
            os.link(outside, start)
    with pytest.raises(ValueError):
        recipient.accept(raw, folder, files_only=True)
    assert outside.read_bytes() == b"mock START.html"


def test_original_changed_during_scan_cannot_pass(tiny, monkeypatch):
    folder, raw = tiny
    transfer = recipient.receive._transfer

    def move_after_read(stream, row, dest):
        transfer(stream, row, dest)
        if row["name"] == "START.html":
            (folder / "START.html").rename(folder.parent / "saved")

    monkeypatch.setattr(recipient.receive, "_transfer", move_after_read)
    with pytest.raises((ValueError, OSError)):
        recipient.accept(raw, folder, files_only=True)
    assert (folder.parent / "saved").read_bytes() == b"mock START.html"


def test_bad_proof_never_publishes_or_leaves_staging_files(tiny):
    folder, raw = tiny
    proof, key = folder.parent / "delivery.json.sig", folder.parent / "publisher.pub"
    proof.write_bytes(b"invalid")
    key.write_bytes(b"invalid")
    output = folder.parent / "copy"
    with pytest.raises(ValueError):
        recipient.accept(raw, folder, files_only=False, signature=proof, public_key=key,
                         fingerprint="SHA256:" + "a" * 43, output=output)
    assert not output.exists() and not list(folder.parent.glob(".ag-receive-*"))
    assert proof.read_bytes() == key.read_bytes() == b"invalid"


@pytest.mark.parametrize("args, code", [
    (["--files-only", "--signature", "proof"], 2),
    (["--files-only", "--files-only"], 2),
    (["--files-only", "--public-key", "key"], 1),
    (["--files-only", "--fingerprint", "pin"], 1),
    (["--files-only", "--output", "copy"], 1),
    (["--signature", "proof"], 1),
])
def test_cli_cannot_mix_modes_or_fall_back_to_unsigned(tmp_path, args, code):
    work = tmp_path.resolve()
    cli = work / builder.CLI
    cli.write_bytes(builder.terminal(builder.manifest()))
    # No package is needed to reject these invocations.
    result = subprocess.run([sys.executable, "-ISB", str(cli), "--folder", "absent", "--json", *args],
                            cwd=work, capture_output=True, timeout=15, check=False)
    assert result.returncode == code and result.stdout == b"" and b"Traceback" not in result.stderr
    if code == 1:
        assert "파일 경로" not in result.stderr.decode()
    assert list(work.iterdir()) == [cli]


def test_actual_media_build_recheck_no_clobber_and_cleanup(tmp_path, monkeypatch):
    media = os.environ.get("AUTOGRADE_SOURCE_TEST_KITS")
    if not media:
        pytest.skip("Set AUTOGRADE_SOURCE_TEST_KITS to the original product media")
    root = tmp_path.resolve()
    source, output, failed = root / "admin", root / "tools", root / "failed"
    source.mkdir()
    for name, data in institution.delivery(Path(media).resolve(strict=True)).items():
        (source / name).write_bytes(data)
    first = builder.build(source, output)
    second = builder.build(source, output, check=True)
    assert institution.check_pair(source, output) == second
    assert first["sha256"] == second["sha256"] and second["checked"] and not first["checked"]
    assert not first["publisher_verified"] and not first["production_approved"]
    with pytest.raises(ValueError):
        builder.build(source, output)
    assert builder.build(source, output, check=True) == second
    page = output / "VERIFY.html"
    page.write_bytes(b"edited")
    with pytest.raises(ValueError):
        builder.build(source, output, check=True)
    with pytest.raises(ValueError):
        institution.check_pair(source, output)
    assert page.read_bytes() == b"edited"

    write = builder.receive._write

    def fail_after_write(path, data):
        write(path, data)
        if path.name == "delivery.json":
            raise OSError("interrupted")

    monkeypatch.setattr(builder.receive, "_write", fail_after_write)
    with pytest.raises(OSError, match="interrupted"):
        builder.build(source, failed)
    assert not failed.exists() and not list(root.glob(".ag-receive-*"))
    assert {p.name for p in source.iterdir()} == NAMES


@pytest.mark.parametrize("arguments", [["--release", "61"], ["--release", "62", "--internal-copy", "new"]])
def test_pair_check_cannot_create_files_or_inspect_other_releases(monkeypatch, arguments, tmp_path):
    from scripts import check_institution_release as command
    monkeypatch.setattr(sys, "argv", ["check", "--media", str(tmp_path), *arguments,
                                     "--check-admin", "handout", "verifier"])
    monkeypatch.setattr(command, "verify", lambda *a, **kw: pytest.fail("should reject before reading media"))
    with pytest.raises(SystemExit) as error:
        command.main()
    assert error.value.code == 2 and not list(tmp_path.iterdir())
