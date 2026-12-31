"""Exercise disclosure publication with tiny local inputs, no keys or orders."""
from base64 import b64decode
import json
import os
import sys

import pytest

if sys.platform not in ("darwin", "linux"):
    pytest.skip("Institutional intake requires POSIX", allow_module_level=True)

from scripts import build_offline_disclosure as page

order = page.order
EDITION, TARGET = "standard", "ubuntu-amd64"
KEY = EDITION + "-" + TARGET
KIT, GUIDE = order.offline.names(EDITION, TARGET)
SERVER = order.intake.server(EDITION)


@pytest.fixture
def sample(tmp_path, monkeypatch):
    root = tmp_path.resolve()
    media, delivery = root / "media", root / "delivery"
    args = dict(media=media, delivery=delivery, output=root / "result.html",
                expect=EDITION, target=TARGET, fingerprint="test-only")
    for folder, names in {
        delivery / "portal": [SERVER, order.intake.ARCHIVE, *order.intake.shared.HEADER],
        delivery / "offline": [KIT, GUIDE, order.offline.SIGNATURE],
        media / order.original.FOLDER: ["delivery.json"],
        media / order.FOLDER: ["offline.json"],
        media / page.history.base.FOLDER: ["input.json"],
    }.items():
        folder.mkdir(parents=True)
        for name in names:
            (folder / name).write_bytes(name.encode())

    def pin(name):
        return page.digest(name.encode())

    signed = dict(release=page.VERSION, edition=EDITION, target=TARGET,
                  signature_verified=True, offline_signature_verified=True,
                  artifacts={name: pin(name) for name in (SERVER, GUIDE, KIT)})
    monkeypatch.setattr(order, "handout", lambda _: {"offline.json": b"offline.json"})
    monkeypatch.setattr(order.offline, "receive", lambda *args, **kwargs: signed)
    monkeypatch.setattr(order, "guide", lambda *_: GUIDE.encode())
    monkeypatch.setitem(order.original.INSTALLERS, (EDITION, 2), pin(SERVER))
    kit = dict(edition=EDITION, target=TARGET, release=page.VERSION, installer_sha256=pin(SERVER), sha256=pin(KIT))
    row = dict(edition=EDITION, target=TARGET, source_commit=page.VERSION + "0" * 28, python=1, npm=1,
               installer_sha256=pin(SERVER), bom="input.json", bom_sha256=pin("input.json"),
               bundle_sha256=pin("bundle"), missing_direct_notice=["vips"], dependencies=["client"])
    body = "검토 · 공급사 내부용 · 배포 승인 전\n".encode() + b"original notice\r\n"
    proof = dict(bom_sha256=row["bom_sha256"], report_sha256=page.digest(body), text_count=3)
    monkeypatch.setattr(page.history.notices, "_profile",
                        lambda *_: ({"review": []}, body, {"notice", "versions", "readme"}))
    data = dict(inv={"profiles": {KEY: row}}, proof={"profiles": {KEY: proof}}, kits={KEY: kit}, refs={}, texts={},
                markers={"client-only": {"sha256": "client"}, "server-only": {"sha256": "server"}},
                vips={TARGET: dict(sha256="vips", notice_sha256="notice", versions_sha256="versions",
                                   readme_sha256="readme")})
    monkeypatch.setattr(page, "inputs", lambda _: data)
    props = {"release": page.VERSION, "edition": EDITION, "target": TARGET,
             "kit-sha256": pin(SERVER), "input-bom-sha256": row["bom_sha256"]}

    def reference(source, inv, key):
        assert source == media and inv == data["inv"] and key == KEY
        return {"metadata": {"properties": [{"name": "autograde:" + k, "value": v} for k, v in props.items()]}}

    monkeypatch.setattr(page.installed_reference, "reference", reference)
    monkeypatch.setattr(page, "ASSETS", root)
    (root / "institution.html").write_text("{{css}} {{css_hash}} {{js}} {{js_hash}}\n{{packet}}")
    (root / "institution.css").write_text("body{}")
    (root / "institution.js").write_text("void 0")
    return args, signed, data, props


def test_prepare_then_check_without_writing(sample, monkeypatch):
    args, *_ = sample
    result = page.publish(**args)
    output = args["output"]
    raw, before = output.read_bytes(), output.stat()
    assert result["html_sha256"] == page.digest(raw) and result["html_bytes"] == len(raw)
    assert result["order_signatures_verified"] and result["orders_created"] == 0
    assert not result["document_signed"] and not result["production_approved"]
    downloads = json.loads(b64decode(raw.splitlines()[-1]))["files"]
    assert set(downloads) == {"notices", "bom", "details"}
    for kind, entry in downloads.items():
        assert page.digest(b64decode(entry["data"])) == entry["sha256"] == result["downloads"][kind]
    assert b64decode(downloads["notices"]["data"]).endswith(b"original notice\r\n")
    monkeypatch.setattr(order.io, "_write", lambda *_: pytest.fail("check attempted to write"))
    assert page.publish(**args, check=True) == dict(result, action="check")
    assert output.read_bytes() == raw and output.stat().st_mtime_ns == before.st_mtime_ns
    assert os.path.samestat(before, output.stat())


@pytest.mark.parametrize("stage", ["publisher", "offline_signature"])
def test_signature_rejection_precedes_disclosure_inputs(sample, monkeypatch, stage):
    args, *_ = sample

    def refuse(base, supplement, **options):
        assert (base, supplement) == (b"delivery.json", b"offline.json")
        assert options == {key: args[key] for key in ("delivery", "expect", "fingerprint", "target")}
        raise ValueError(order.offline.ADVICE[stage])

    monkeypatch.setattr(order.offline, "receive", refuse)
    monkeypatch.setattr(page, "inputs", lambda _: pytest.fail("loaded disclosure before signature verification"))
    with pytest.raises(ValueError) as error:
        page.publish(**args)
    assert str(error.value) == order.offline.ADVICE[stage] and not args["output"].exists()


@pytest.mark.parametrize("flag", ["signature_verified", "offline_signature_verified"])
@pytest.mark.parametrize("value", [False, "false"])
def test_only_explicit_signature_success_allows_reading_inputs(sample, monkeypatch, flag, value):
    args, signed, *_ = sample
    signed[flag] = value
    monkeypatch.setattr(page, "inputs", lambda _: pytest.fail("loaded disclosure before signature verification"))
    with pytest.raises(ValueError) as error:
        page.publish(**args)
    assert str(error.value) == page.ERROR and not args["output"].exists()


@pytest.mark.parametrize("defect", ["edition", "target", "release", KIT, GUIDE, SERVER, "kit-target",
                                    "report_sha256", "bom_sha256", "reference"])
def test_refuse_mixed_profile_or_inconsistent_digest(sample, defect):
    args, signed, data, props = sample
    if defect in signed:
        signed[defect] = "other"
    elif defect in signed["artifacts"]:
        signed["artifacts"][defect] = "0" * 64
    elif defect == "kit-target":
        data["kits"][KEY]["target"] = "macos-arm64"
    elif defect == "reference":
        props["edition"] = "google"
    else:
        data["proof"]["profiles"][KEY][defect] = "0" * 64
    with pytest.raises(ValueError) as error:
        page.publish(**args)
    assert str(error.value) == page.ERROR and not args["output"].exists()


@pytest.mark.parametrize("kind", ["bom", "notices"])
def test_reject_download_that_no_longer_matches_its_details(sample, monkeypatch, kind):
    args, *_ = sample
    files = page.files

    def mixed(*params):
        return {**files(*params), kind: b"other profile"}

    monkeypatch.setattr(page, "files", mixed)
    with pytest.raises(ValueError) as error:
        page.publish(**args)
    assert str(error.value) == page.ERROR and not args["output"].exists()


@pytest.mark.parametrize("change", ["receipt", "partial", "destination"])
def test_change_while_staging_leaves_no_partial_output(sample, monkeypatch, change):
    args, *_ = sample
    output = args["output"]
    write = order.io._write

    def interrupted(path, body):
        write(path, body)
        if change == "receipt":
            (args["delivery"] / "offline" / order.offline.SIGNATURE).write_bytes(b"changed")
        elif change == "destination":
            output.write_bytes(b"unrelated")
        else:
            path.write_bytes(body[:10])

    monkeypatch.setattr(order.io, "_write", interrupted)
    with pytest.raises((ValueError, OSError)):
        page.publish(**args)
    if change == "destination":
        assert output.read_bytes() == b"unrelated"
    else:
        assert not output.exists()
    assert not list(output.parent.glob(".disclosure-*"))


def test_prepare_and_check_preserve_unrelated_output(sample):
    args, *_ = sample
    output = args["output"]
    output.write_bytes(b"other edition")
    for check in (False, True):
        with pytest.raises(ValueError):
            page.publish(**args, check=check)
        assert output.read_bytes() == b"other edition"


@pytest.mark.parametrize("parent", ["media", "delivery"])
def test_output_must_not_overlap_inputs(sample, parent):
    args, *_ = sample
    args["output"] = args[parent] / "inside.html"
    with pytest.raises(ValueError) as error:
        page.publish(**args)
    assert str(error.value) == page.PATH_ERROR and not args["output"].exists()


@pytest.mark.parametrize("option", ["media", "delivery", "output", "expect", "target", "fingerprint"])
def test_duplicate_arguments_stop_before_reading_inputs(sample, monkeypatch, option):
    args, *_ = sample
    argv = ["tool", "prepare"]
    for key, value in args.items():
        argv.extend(["--" + key, str(value)])
    monkeypatch.setattr(sys, "argv", argv + ["--" + option, str(args[option])])
    monkeypatch.setattr(os, "umask", lambda _: None)
    monkeypatch.setattr(order.intake, "environment", lambda: pytest.fail("unexpected host check"))
    with pytest.raises(SystemExit) as error:
        page.main()
    assert error.value.code == 2 and not args["output"].exists()
