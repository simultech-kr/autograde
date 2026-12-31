"""Offline intake uses ephemeral QA keys. Never writes to the reviewed source media."""
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

import pytest

from scripts import build_assisted_delivery as build
from scripts.assisted_delivery import intake
from scripts.pack_assisted_update import kit

pytestmark = pytest.mark.skipif(sys.platform not in ("darwin", "linux"), reason="POSIX receipt")
SCOPE = "autograde-evaluation-v1@simultech-kr"


@pytest.fixture
def scratch():
    with TemporaryDirectory(prefix="ag-intake-test-") as folder:
        yield Path(folder).resolve()
    assert not os.path.lexists(folder)


def sign(folder, data, namespace=SCOPE):
    def ssh(*args, source=b""):
        return subprocess.run(["/usr/bin/ssh-keygen", *args], cwd=folder, input=source, capture_output=True,
                              env={"HOME": str(folder), "LC_ALL": "C"}, timeout=15, check=True).stdout
    secret = folder / "publisher"
    ssh("-q", "-t", "ed25519", "-N", "", "-C", "disposable-test-only", "-f", secret)
    try:
        (folder / "delivery.json.sig").write_bytes(ssh("-Y", "sign", "-n", namespace, "-f", secret, source=data))
        return ssh("-l", "-f", secret.with_suffix(".pub")).decode().split()[1]
    finally:
        secret.unlink()


def synthetic(scratch, monkeypatch, *, edition="standard", scope=SCOPE, foreign=False):
    """Trust a tiny local catalog in this test process only. No modified tool is ever issued."""
    delivery = scratch / "delivery"
    delivery.mkdir(mode=0o700)
    kit.build(delivery / intake.MAINTENANCE)
    build.maintenance.pack(delivery / intake.MAINTENANCE)
    # Retain the original guide and tool as independent references.
    (delivery / intake.MAINTENANCE).rename(scratch / intake.MAINTENANCE)
    server = intake.server(edition)
    (delivery / server).write_bytes(b"opaque server bytes, never executed")
    rows = []
    for name in (intake.server("standard"), intake.server("google"), intake.ARCHIVE):
        content = (delivery / name).read_bytes() if (delivery / name).exists() else b"unselected"
        digest = sha256(content).hexdigest()
        rows.append(dict(name=name, release=intake.RELEASE, size=len(content), sha256=digest,
                         audience="institution", chunks=[digest]))
    raw = json.dumps(dict(artifacts=rows, schema="autograde.delivery.v1", production_approved=False)).encode()
    pin = sign(delivery, raw + (b"\n" if foreign else b""), scope)
    monkeypatch.setattr(intake, "CATALOG", sha256(raw).hexdigest())
    return dict(raw=raw, delivery=delivery, expect=edition, fingerprint=pin)


def assert_untouched(scratch, request):
    entries = set(scratch.iterdir())
    for out in (None, scratch / "not-created"):
        with pytest.raises((ValueError, OSError)):
            intake.receive(**request, output=out)
        assert set(scratch.iterdir()) == entries


@pytest.mark.parametrize("edition", intake.EDITIONS)
def test_validate_without_opening_archives_and_only_prepare_expected_content(scratch, monkeypatch, edition):
    request = synthetic(scratch, monkeypatch, edition=edition)
    with monkeypatch.context() as m:
        m.setattr(intake.shared, "ZipFile", lambda *_a, **_kw: pytest.fail("check unpacked a file"))
        result = intake.receive(**request)
        assert result["signature_verified"] and result["prepared_files"] == 0
    prepared = scratch / "ready"
    result = intake.receive(**request, output=prepared)
    assert result["prepared_files"] == 5 and result["installed"] is result["production_approved"] is False
    assert result["edition"] == edition
    assert {p.name for p in prepared.iterdir()} == {intake.REVIEW, intake.MAINTENANCE}
    installer = intake.server(edition)
    assert (prepared / intake.PORTAL / installer).read_bytes() == (request["delivery"] / installer).read_bytes()
    kit.build(prepared / intake.MAINTENANCE, check=True)
    assert {p.name for p in prepared.rglob("*") if p.is_file()} == {installer, *intake.FILES}
    assert all(p.stat().st_mode & 0o077 == 0 for p in prepared.rglob("*"))
    with pytest.raises(ValueError):
        intake.receive(**request, output=prepared)


@pytest.mark.parametrize("defect", ["scope", "foreign", "signature", "key", "pin", "catalog", "edition",
                                     "extra", "missing", "server", "tools", "symlink", "hardlink"])
def test_wrong_edition_signature_or_changed_files_are_never_accepted(scratch, monkeypatch, defect):
    request = synthetic(scratch, monkeypatch, scope="autograde-practice-v1@simultech-kr" if defect == "scope" else SCOPE,
                        foreign=defect == "foreign")
    delivery = request["delivery"]
    server = delivery / intake.server("standard")
    if defect == "signature":
        (delivery / "delivery.json.sig").write_bytes(b"not a signature")
    elif defect == "key":
        (delivery / "publisher.pub").write_bytes(b"unrecognized")
    elif defect == "pin":
        request["fingerprint"] = "SHA256:" + "A" * 43
    elif defect == "catalog":
        request["raw"] += b"\n"
    elif defect == "edition":
        request["expect"] = "google"
    elif defect == "extra":
        (delivery / intake.server("google")).write_bytes(b"unselected")
    elif defect == "missing":
        (delivery / intake.ARCHIVE).unlink()
    elif defect in ("server", "tools"):
        path = server if defect == "server" else delivery / intake.ARCHIVE
        data = path.read_bytes()
        path.write_bytes(bytes([data[0] ^ 1]) + data[1:])
    elif defect == "symlink":
        target = server.rename(scratch / "outside")
        server.symlink_to(target)
    elif defect == "hardlink":
        os.link(server, scratch / "outside")
    assert_untouched(scratch, request)


@pytest.mark.parametrize("target", ["inside", "link", "relative", "existing"])
def test_output_must_be_new_absolute_and_private(scratch, monkeypatch, target):
    request = synthetic(scratch, monkeypatch)
    alias = scratch / "link"
    alias.symlink_to(scratch, target_is_directory=True)
    output = {"inside": request["delivery"] / "new", "link": alias / "new",
              "relative": Path("new"), "existing": scratch}[target]
    before = set(scratch.iterdir())
    with pytest.raises((ValueError, OSError)):
        intake.receive(**request, output=output)
    assert set(scratch.iterdir()) == before


@pytest.mark.parametrize("change", ["server", "tool", "header", "unexpected", "destination", "member"])
def test_nothing_published_when_evidence_changes(scratch, monkeypatch, change):
    request = synthetic(scratch, monkeypatch)
    out = scratch / "prepared"
    orig = intake.shared._copy

    def interfere(stream, names, mapping, pins, stage):
        orig(stream, names, mapping, pins, stage)
        if change == "server":
            (stage.parent / intake.PORTAL / intake.server("standard")).write_bytes(b"changed")
        if change == "tool":
            (stage / "START.html").write_bytes(b"changed")
        if change == "header":
            (request["delivery"] / "publisher.pub").write_bytes(b"changed")
        if change == "unexpected":
            (stage.parent / "added").touch()
        if change == "destination":
            out.mkdir()

    monkeypatch.setattr(intake.shared, "_copy", interfere)
    if change == "member":
        monkeypatch.setitem(intake.FILES, "Mac.html", "a" * 64)
    with pytest.raises((OSError, ValueError)):
        intake.receive(**request, output=out)
    assert (out.exists() and not list(out.iterdir())) if change == "destination" else not os.path.lexists(out)
    assert not list(scratch.glob(".ag-receive-*"))


def invoke(executable, *args, rc=0):
    proc = subprocess.run([sys.executable, "-ISB", executable, *args], capture_output=True, timeout=30)
    assert proc.returncode == rc, (proc.stdout[:300], proc.stderr[:300])
    if rc == 2:
        assert proc.stderr and not proc.stdout
        return
    assert not proc.stderr
    return json.loads(proc.stdout)


@pytest.mark.parametrize("edition", intake.EDITIONS)
def test_frozen_delivery_issue_and_standalone_intake(scratch, edition):
    """Explicitly opt in to the supplier's real local media. All receipts are temporary."""
    if not os.environ.get("AUTOGRADE_ASSISTED_MEDIA"):
        pytest.skip("set AUTOGRADE_ASSISTED_MEDIA to the inspected release directory")
    media = Path(os.environ["AUTOGRADE_ASSISTED_MEDIA"]).resolve(strict=True)
    desk, order, ready = scratch / "read only", scratch / "issued", scratch / "new output"
    builder = Path(build.__file__).resolve()
    paths = ["--media", media, "--desk", desk]
    created = invoke(builder, "catalog", *paths)
    assert created["orders_created"] == 0 and created["manifest_sha256"] == intake.CATALOG
    assert invoke(builder, "verify", *paths) == dict(created, action="verify")
    assert invoke(builder, "catalog", *paths, rc=1)["ok"] is False
    pin = sign(scratch, (desk / "delivery.json").read_bytes())
    assert not (scratch / "publisher").exists()
    selected = ["--expect", edition, "--fingerprint", pin]
    args = ["issue", *paths, *selected, "--signature", scratch / "delivery.json.sig",
            "--public-key", scratch / "publisher.pub", "--output", order]
    assert invoke(builder, *args, "--expect", edition, rc=2) is None
    bad = args.copy()
    bad[bad.index(pin)] = "SHA256:" + "A" * 43
    assert invoke(builder, *bad, rc=1)["ok"] is False and not order.exists()
    issued = invoke(builder, *args)
    assert issued["orders_created"] == 1 and issued["signature_verified"] and not issued["production_approved"]
    assert not invoke(builder, *args, rc=1)["ok"]
    assert {f.name for f in order.iterdir()} == {intake.server(edition), intake.ARCHIVE, *intake.shared.HEADER}
    assert b"disposable-test-only" not in (order / "publisher.pub").read_bytes()
    app = desk / build.TOOL
    cli = [*selected, "--delivery", order, "--json"]
    checked = invoke(app, "check", *cli)
    assert checked["signature_verified"] and checked["prepared_files"] == 0 and checked["edition"] == edition
    invoke(app, "check", *cli, "--expect", edition, rc=2)
    assert not invoke(app, "prepare", *cli, "--output", desk / "ignored", rc=1)["ok"]
    prepared = invoke(app, "prepare", *cli, "--output", ready)
    assert prepared == dict(checked, action="prepare", prepared_files=5)
    installer = ready / intake.PORTAL / intake.server(edition)
    assert sha256(installer.read_bytes()).hexdigest() == build.INSTALLERS[edition, 2]
    kit.build(ready / intake.MAINTENANCE, check=True)
    fresh = scratch / "설치 준비"
    new = invoke(app, "prepare-new", *cli, "--output", fresh)
    count = 499 if edition == "standard" else 500
    assert new == dict(checked, action="prepare-new", prepared_files=count)
    assert new["installed"] is False and new["production_approved"] is False
    root = fresh / "Autograde-Institution-Python"
    assert set(fresh.iterdir()) == {root}
    assert (root / "START-HERE.md").is_file()
    with installer.open("rb") as stream:
        expected = intake.installer_reader.verified_server(stream, edition, intake.SERVER_PINS[edition])
    assert len(expected) == count
    assert {p.relative_to(root).as_posix(): p.read_bytes() for p in root.rglob("*") if p.is_file()} == expected
    assert all((p.stat().st_mode & 0o077) == 0 for p in fresh.rglob("*"))
    assert invoke(app, "prepare-new", *cli, "--output", fresh, rc=1)["stage"] == "location"
    (order / intake.ARCHIVE).write_bytes(b"changed")
    failure = invoke(app, "prepare", *cli, "--output", scratch / "second", rc=1)
    assert failure["stage"] == "maintenance" and not (scratch / "second").exists()
    assert invoke(app, "prepare-new", *cli, "--output", scratch / "rejected", rc=1)["stage"] == "maintenance"
    assert not (scratch / "rejected").exists()
    (desk / "delivery.json").write_bytes(b"changed")
    assert invoke(app, "check", *cli, rc=1)["stage"] == "catalog"
    assert invoke(builder, "verify", *paths, rc=1)["ok"] is False


@pytest.mark.parametrize("change", ["file", "unexpected", "wrong_count", "link", "directory", "output"])
def test_new_install_checks_all_prepared_files_before_atomic_publication(scratch, monkeypatch, change):
    request = synthetic(scratch, monkeypatch)
    out = scratch / "new"
    fake = {"START-HERE.md": b"one", "src/a.sh": b"two", "src/sub/__init__.py": b""}
    monkeypatch.setitem(intake.COUNTS, "standard", len(fake) + (change == "wrong_count"))
    monkeypatch.setattr(intake.installer_reader, "verified_server", lambda *a: fake)
    original = intake.io._write

    def stage(path, data):
        original(path, data)
        if path.name != "__init__.py":
            return
        if change == "file":
            path.write_bytes(b"replacement")
        if change == "unexpected":
            (path.parent / "extra").mkdir()
        if change == "directory":
            path.parent.chmod(0o755)
        if change == "link":
            path.unlink()
            path.symlink_to(scratch / "private.txt")
        if change == "output":
            out.mkdir()

    monkeypatch.setattr(intake.io, "_write", stage)
    with pytest.raises((ValueError, OSError)):
        intake.receive(**request, output=out, new=True)
    assert not list(scratch.glob(".ag-receive-*"))
    assert (out.exists() and not list(out.iterdir())) if change == "output" else not os.path.lexists(out)


def test_distributable_receiver_bundle_only_contains_the_public_desk(scratch):
    from zipfile import ZipFile

    if not os.environ.get("AUTOGRADE_ASSISTED_MEDIA"):
        pytest.skip("set AUTOGRADE_ASSISTED_MEDIA to the inspected release directory")
    media = Path(os.environ["AUTOGRADE_ASSISTED_MEDIA"]).resolve(strict=True)
    desk = scratch / build.FOLDER
    (scratch / "private.txt").write_text("never send")
    build.publish(media, desk)
    result = build.bundle(media, desk)
    assert result["orders_created"] == 0 and result["production_approved"] is False and result["reused"] is False
    archive = desk.with_suffix(".zip")
    mark = (archive.stat().st_ino, archive.stat().st_mtime_ns)
    assert result["archive_sha256"] == sha256(archive.read_bytes()).hexdigest()
    with ZipFile(archive) as data:
        assert len(data.infolist()) == 4 and data.testzip() is None
        assert {i.filename: data.read(i) for i in data.infolist()} == {
            f"{desk.name}/{name}": payload for name, payload in build.handout(media).items()}
    assert build.bundle(media, desk) == dict(result, reused=True)
    assert mark == (archive.stat().st_ino, archive.stat().st_mtime_ns)
    archive.write_bytes(b"interrupted")
    with pytest.raises((ValueError, OSError)):
        build.bundle(media, desk)
    assert archive.read_bytes() == b"interrupted"
