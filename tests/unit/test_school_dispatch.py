"""Signed per-school receipts over tiny synthetic orders. No deployed services or school data."""
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from zipfile import ZipFile

import pytest

if sys.platform not in ("darwin", "linux"):
    pytest.skip("Institutional intake requires POSIX", allow_module_level=True)

from scripts import build_school_dispatch as build
from scripts.school_dispatch import receipt
from test_offline_order import EDITION, TARGET, SCOPE, received, sample  # noqa: F401


ORG = "ORG-DEMO00000001"
ORD = "ORD-DEMO00000002"
TOOL = b"synthetic receiver"
DESK = receipt.DESK + ".zip"
PAGE = b"component notices"
TEMPLATE = (build.SOURCES / "start.html").read_text(encoding="utf-8")


def pin(raw):
    return sha256(raw).hexdigest()


@pytest.fixture
def prepared(received, monkeypatch):
    """Reuse the two-catalog payload, signing all three documents with one disposable signer."""
    root = received["delivery"].parent
    media = root / "media"
    shipment = root / "shipment"
    shipment.mkdir()
    order = received["delivery"].rename(shipment / "order")
    key = root / "test-signing-key"

    def ssh(*args, body=b""):
        return subprocess.run(["/usr/bin/ssh-keygen", *args], input=body, capture_output=True, cwd=root,
                              env={"HOME": str(root), "LC_ALL": "C"}, timeout=15, check=True).stdout

    def sign(path, body, namespace=receipt.NAMESPACE):
        path.write_bytes(ssh("-Y", "sign", "-n", namespace, "-f", key, body=body))

    ssh("-q", "-t", "ed25519", "-N", "", "-C", "temporary-test", "-f", key)
    try:
        pub = order / "portal/publisher.pub"
        key.with_suffix(".pub").replace(pub)
        fingerprint = ssh("-l", "-f", pub).decode().split()[1]
        base, supplement = received["base"], received["supplement"]
        sign(order / "portal/delivery.json.sig", base, SCOPE)
        sign(order / "offline/offline.json.sig", supplement, SCOPE)
        desk = BytesIO()
        with ZipFile(desk, "w") as z:
            z.writestr(receipt.DESK + "/START.html", b"local school desk")
        payload = desk.getvalue()
        (media / DESK).write_bytes(payload)
        (media / build.FOLDER).mkdir()
        (media / build.FOLDER / build.TOOL).write_bytes(TOOL)
        grades = {receipt.grader(TARGET): b"dummy grader", receipt.NOTICES: b"notices"}
        config = dict(entries={"START.html": pin(b"local school desk")}, school=receipt.item(payload),
                      pages={EDITION + "-" + TARGET: receipt.item(PAGE)},
                      graders={"arm64": {name: receipt.item(raw) for name, raw in grades.items()}},
                      images=build.school_grader.IMAGES)
        monkeypatch.setattr(build, "inputs", lambda m: (TOOL, config, base, supplement))
        monkeypatch.setattr(build.school_grader, "files", lambda m, target: grades.copy())

        def disclose(m, *, output, **kwargs):
            review = build.offline.receive(base, supplement, **kwargs)
            output.write_bytes(PAGE)
            return dict(order_signatures_verified=review["signature_verified"] and review["offline_signature_verified"])

        monkeypatch.setattr(build.disclosure, "publish", disclose)
        args = dict(shipment=shipment, institution=ORG, order_id=ORD, expect=EDITION, target=TARGET,
                    fingerprint=fingerprint)
        source = dict(base=base, supplement=supplement, config=config, template=TEMPLATE, tool=pin(TOOL))
        yield source, args, media, sign
    finally:
        key.unlink()


@pytest.fixture
def signed(prepared):
    source, args, media, sign = prepared
    result = build.draft(media, **args)
    support = args["shipment"] / "support"
    raw = (support / receipt.NOTE).read_bytes()
    assert result["signing_required"] and result["verified_signatures"] == 2 and not result["orders_created"]
    assert result["dispatch_sha256"] == pin(raw) and not (support / receipt.SIGNATURE).exists()
    sign(support / receipt.SIGNATURE, raw)
    return dict(**source, **args), support, sign


def test_two_catalog_signatures_are_not_a_signed_dispatch(prepared):
    source, args, media, _ = prepared
    build.draft(media, **args)
    note = args["shipment"] / "support" / receipt.NOTE
    saved = note.read_bytes()
    with pytest.raises(ValueError):
        build.draft(media, **args)
    with pytest.raises(ValueError, match=receipt.ADVICE["support"]):
        receipt.receive(**source, **args)
    assert note.read_bytes() == saved and not (note.parent / receipt.SIGNATURE).exists()


def test_signed_order_prepares_exact_links_and_receipt_without_customer_data(signed):
    options, support, _ = signed
    manifest = json.loads((support / receipt.NOTE).read_bytes())
    assert manifest["receiver_sha256"] == pin(TOOL)
    assert len(manifest["files"]) == 11
    for name, item in manifest["files"].items():
        assert receipt.item((options["shipment"] / name).read_bytes()) == item
    checked = receipt.receive(**options)
    assert checked["action"] == "check" and checked["prepared_server_files"] == 0
    dest = support.parent.parent / "classroom"
    report = receipt.receive(**options, output=dest, expected_dispatch=checked["dispatch_sha256"])
    assert report["verified_signatures"] == 3 and report["verified_files"] == 11 and report["recipient_matched"]
    assert report["prepared_server_files"] == 3 and report["action"] == "prepare"
    assert not any(report[k] for k in ("production_approved", "redistribution_approved", "installed", "service_started"))
    saved = (dest / "receipt.json").read_text()
    assert json.loads(saved) == report
    html = (dest / "START.html").read_text()
    assert "{{" not in html and report["dispatch_sha256"] in html and report["runner_image"] in html
    assert "default-src 'none'" in html and "<script" not in html
    for private in (ORG, ORD, options["fingerprint"], str(dest)):
        assert private not in saved + html
    links = re.findall(r'href="([^"]+)"', html)
    assert "school/START.html" in links and "ready/portal-offline.html" in links
    for href in links:
        assert (dest / href).resolve(strict=True).is_relative_to(dest)
    for name in (receipt.grader(TARGET), receipt.NOTICES, receipt.COMPONENTS):
        assert (dest / name).read_bytes() == (support / name).read_bytes()
    assert all(not f.stat().st_mode & 0o077 for f in dest.rglob("*"))


@pytest.mark.parametrize("invalid", [None, True, "234567890000", "ORG-FEW", "ORG-" + "A" * 25, ORD,
                                     "ORG-lowercase000", ORG + "\n", "ORG-guest@x.test", "../" + ORG])
def test_invalid_recipient_fails_before_reading_school_data(invalid):
    with pytest.raises(ValueError, match=receipt.ADVICE["recipient"]):
        receipt.identity(invalid, ORD)
    with pytest.raises(ValueError, match=receipt.ADVICE["recipient"]):
        receipt.identity(ORG, invalid if invalid != ORD else ORG)


@pytest.mark.parametrize("field,value,stage", [
    ("institution", "ORG-OTHER0000001", "match"), ("order_id", "ORD-OTHER0000002", "match"),
    ("tool", "b" * 64, "match"), ("expected_dispatch", "f" * 64, "changed"),
    ("expect", "other", "target"), ("target", "ubuntu-amd64", "target"),
    ("fingerprint", "SHA256:" + "B" * 43, "signature"),
])
def test_receiver_rejects_other_customer_or_receiver(signed, field, value, stage):
    opts, support, _ = signed
    dest = support.parent.parent / "prepared"
    with pytest.raises(ValueError) as error:
        receipt.receive(**dict(opts, **{field: value}), output=dest)
    assert str(error.value) == receipt.ADVICE[stage] and not dest.exists()


@pytest.mark.parametrize("case,stage", [
    ("namespace", "signature"), ("unsigned-change", "signature"), ("duplicate", "signature"),
    ("bad-day", "signature"), ("non-utc", "signature"), ("invalid-type", "signature"),
    ("malformed", "signature"), ("production_approved", "match"), ("redistribution_approved", "match"),
    ("unknown", "match"), ("omit-file", "match"), ("image", "match"), ("noncanonical", "match"),
    ("edition", "match"), ("target", "match"), ("catalog", "match"),
])
def test_signed_bytes_must_also_meet_canonical_dispatch_contract(signed, case, stage):
    opts, support, sign = signed
    note = support / receipt.NOTE
    fields = json.loads(note.read_bytes())
    if case in ("production_approved", "redistribution_approved", "unknown"):
        fields[case] = True
    elif case in ("edition", "target"):
        fields[case] = "standard" if case == "edition" else "macos-arm64"
    elif case == "catalog":
        fields["catalogs"]["delivery.json"]["sha256"] = "a" * 64
    elif case == "omit-file":
        del fields["files"]["order/portal/publisher.pub"]
    elif case == "image":
        fields["runner_image"] = "other"
    elif case in ("bad-day", "non-utc", "invalid-type"):
        fields["issued_at"] = {"bad-day": "2026-02-30T12:00:00Z", "non-utc": "2026-02-03T12:00:00+09:00",
                               "invalid-type": []}[case]
    body = receipt.encode(fields)
    if case == "duplicate":
        body = b'{"issued_at":null,' + body[1:]
    elif case == "malformed":
        body = b"{"
    elif case in ("noncanonical", "unsigned-change"):
        body += b" "
    note.write_bytes(body)
    if case != "unsigned-change":
        sign(support / receipt.SIGNATURE, body, SCOPE if case == "namespace" else receipt.NAMESPACE)
    with pytest.raises(ValueError) as error:
        receipt.receive(**opts)
    assert str(error.value) == receipt.ADVICE[stage]


@pytest.mark.parametrize("name,stage", [(DESK, "school"), (receipt.COMPONENTS, "components"),
                                         (receipt.NOTICES, "grader"), (receipt.grader(TARGET), "grader")])
def test_support_mismatch_rolls_back_every_staged_file(signed, name, stage):
    opts, support, _ = signed
    path = support / name
    path.write_bytes(b"!" * path.stat().st_size)
    root = support.parent.parent
    before = set(root.iterdir())
    with pytest.raises(ValueError) as error:
        receipt.receive(**opts, output=root / "classroom")
    assert str(error.value) == receipt.ADVICE[stage] and set(root.iterdir()) == before


@pytest.mark.parametrize("kind", ["extra", "alias", "hardlink", "symlink"])
def test_only_exact_physical_shipment_accepted(signed, kind):
    opts, support, _ = signed
    dest = support.parent.parent / "classroom"
    original = support / receipt.COMPONENTS
    if kind == "extra":
        (support / ".DS_Store").touch()
    elif kind == "alias":
        link = dest.parent / "alias"
        link.symlink_to(support.parent)
        opts["shipment"] = link
    elif kind == "hardlink":
        (dest.parent / "copy").hardlink_to(original)
    else:
        original.symlink_to(original.rename(dest.parent / "original"))
    with pytest.raises(ValueError):
        receipt.receive(**opts, output=dest)
    assert not dest.exists()


def test_no_overwrite_and_no_output_inside_shipment(signed):
    opts, support, _ = signed
    root = support.parent.parent
    dest = root / "existing"
    dest.mkdir()
    (dest / "keep").write_text("preserve")
    link = root / "alias"
    link.symlink_to(root)
    for path in (dest, support / "copy", link / "copy", Path("relative")):
        with pytest.raises(ValueError, match=receipt.ADVICE["location"]):
            receipt.receive(**opts, output=path)
    assert (dest / "keep").read_text() == "preserve" and not (root / "copy").exists()


@pytest.mark.parametrize("race", ["changed", "new-output"])
def test_change_while_publishing_must_not_replace_output(signed, monkeypatch, race):
    opts, support, _ = signed
    root = support.parent.parent
    dest = root / "classroom"
    landing = receipt.landing

    def interrupted(template, report):
        if race == "changed":
            (support / receipt.NOTE).touch()
        else:
            dest.mkdir()
            (dest / "keep").write_text("preserve")
        return landing(template, report)

    monkeypatch.setattr(receipt, "landing", interrupted)
    with pytest.raises((ValueError, OSError)):
        receipt.receive(**opts, output=dest)
    assert not list(root.glob(".ag-receive-*"))
    if race == "changed":
        assert not dest.exists()
    else:
        assert sorted(f.name for f in dest.iterdir()) == ["keep"]


@pytest.mark.parametrize("answer,changed", [("", False), ("y", False), ("yes", True), ("yes", False)])
def test_guided_check_binds_confirmation_to_same_receipt(signed, monkeypatch, answer, changed, capsys):
    opts, support, sign = signed
    root = support.parent.parent
    monkeypatch.chdir(root)
    entered = iter([EDITION, ORG, ORD, opts["fingerprint"]])

    def respond(prompt):
        if "yes" not in prompt:
            return next(entered)
        if changed:
            note = support / receipt.NOTE
            body = receipt.encode(dict(json.loads(note.read_bytes()), issued_at="2024-01-01T00:00:00Z"))
            note.write_bytes(body)
            sign(support / receipt.SIGNATURE, body)
        return answer

    monkeypatch.setattr("builtins.input", respond)
    args = [opts[k] for k in ("base", "supplement", "config", "template", "tool")]
    if changed:
        with pytest.raises(ValueError, match=receipt.ADVICE["changed"]):
            receipt.guided(*args)
    else:
        receipt.guided(*args)
    message = capsys.readouterr().out
    assert "서명 3개" in message and ORD not in message and ORG not in message
    if answer == "yes" and not changed:
        assert "classroom/START.html" in message and (root / "classroom/START.html").is_file()
    else:
        assert "START.html" not in message and not (root / "classroom").exists()


def test_repeated_recipient_option_fails_before_io(monkeypatch):
    monkeypatch.setattr(os, "umask", lambda _: None)
    monkeypatch.setattr(receipt.offline.intake, "environment", lambda: pytest.fail("unexpected host check"))
    monkeypatch.setattr(sys, "argv", ["tool", "check", "--expect", EDITION, "--target", TARGET, "--shipment", "x",
                                      "--institution", ORG, "--institution", ORG, "--order-id", ORD, "--fingerprint", "x"])
    with pytest.raises(SystemExit) as error:
        receipt.main(b"", b"", {}, "")
    assert error.value.code == 2
