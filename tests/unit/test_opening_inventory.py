"""Pinned opening inventory tests. No shipping archives or network required."""
from base64 import b64encode
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import re
import sys
from zipfile import ZipFile

import pytest
from test_institution_semver_inventory import material

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import build_opening_inventory as inv
finally:
    sys.path.pop(0)

pytestmark = pytest.mark.skipif(os.name != "posix", reason="Institution delivery runs on macOS and Ubuntu")


VERSIONS = [
    ({}, inv.handoff.OPENING, inv.handoff.OPENING_REVIEW, inv.handoff.OPENING_PINS, inv.update.OPENING),
    ({"readiness": True}, inv.handoff.READINESS, inv.handoff.READINESS_REVIEW, inv.handoff.READINESS_PINS, inv.READINESS),
    ({"delivery": True}, inv.handoff.DELIVERY_KIT, inv.handoff.DELIVERY_REVIEW, inv.handoff.DELIVERY_PINS, inv.DELIVERY),
]


@pytest.mark.parametrize("options,archive_name,_,pins,expected", VERSIONS)
def test_opening_authenticates_the_outer_file_then_checks_both_editions(
        tmp_path, monkeypatch, options, archive_name, _, pins, expected):
    kits = {"standard": b"standard kit", "google": b"google kit"}
    path = tmp_path.resolve() / archive_name
    with ZipFile(path, "x") as archive:
        for edition, payload in kits.items():
            archive.writestr(edition + "/" + inv.offline.KIT, payload)
    raw = path.read_bytes()
    with pytest.raises(ValueError, match="ZIP"):
        inv._opening(path, **options)
    pin = inv.digest(raw)
    monkeypatch.setitem(pins, path.name, (len(raw), pin))
    monkeypatch.setitem(expected, "google", inv.digest(kits["google"]))
    with pytest.raises(ValueError, match="설치판"):
        inv._opening(path, **options)
    monkeypatch.setitem(expected, "standard", inv.digest(kits["standard"]))
    assert inv._opening(path, **options) == (pin, kits)
    for other, *_ in VERSIONS:
        if other != options:
            with pytest.raises(ValueError, match="ZIP"):
                inv._opening(path, **other)
    path.write_bytes(b"z" + raw[1:])
    with pytest.raises(ValueError, match="ZIP"):
        inv._opening(path, **options)


def test_no_transfer_read_before_platform_and_edition_match(tmp_path, monkeypatch):
    path = tmp_path.resolve() / "wrong.zip"
    path.write_bytes(b"not the reviewed transfer")
    monkeypatch.setattr(inv.offline, "baseline", lambda locks: "R10.49.18-standard")
    monkeypatch.setattr(inv.offline, "verify", lambda *a: pytest.fail("untrusted bytes parsed"))
    with pytest.raises(ValueError, match="기종"):
        inv._transfer(path, b"kit", "standard", "ubuntu-amd64", {}, None, {})


def test_rejects_unrelated_supplements_before_reading_notice_files(tmp_path):
    root = tmp_path.resolve()
    (root / "evidence.json").write_bytes(b"[]")
    with pytest.raises(ValueError, match="보충 근거"):
        inv._supplement([], root, {})
    (root / "babel").mkdir()
    (root / "babel" / inv.babel.inputs.FILE).write_bytes(b"{}")
    with pytest.raises(ValueError, match="Babel"):
        inv._babel(root, root)


def test_html_escapes_json_and_has_offline_script_and_style_policies():
    probe = "</script><img onerror=alert(1)>&"
    page = inv.render({"name": probe}).decode()
    assert probe not in page and "default-src 'none'" in page and "unsafe-inline" not in page
    escaped, = re.findall(r'<script type="application/json" id="report">(.*?)</script>', page, re.S)
    assert json.loads(escaped)["name"] == probe
    for tag in ("style", "script"):
        source, = re.findall(f"<{tag}>(.*?)</{tag}>", page, re.S)
        pin = b64encode(sha256(source.encode()).digest()).decode()
        assert f"{tag}-src 'sha256-{pin}'" in page


@pytest.mark.parametrize("release, archive", [(inv.EDITION, inv.handoff.OPENING),
                                             (inv.handoff.READINESS_RELEASE, inv.handoff.READINESS),
                                             (inv.handoff.DELIVERY_RELEASE, inv.handoff.DELIVERY_KIT)])
def test_machine_readable_report_binds_notices_and_marks_incomplete_scope(release, archive):
    original = b"license"
    name = inv.inventory._text(original)
    row = dict(name="@scope/package", version="1.0", evidence="f" * 64, group="npm", origin="node_modules/x",
               declared="MIT", notices=[name], issues=["review"], targets=["standard/macos-arm64"], note="npm")
    report = dict(release=release, opening_sha256="a" * 64, sha256sums="e" * 64,
                  components=[row], scope="not installed", production_approved=False)
    for texts in ({}, {name: b"changed"}, {name: original, "extra": b"unused"}):
        with pytest.raises(ValueError, match="고지"):
            inv.bundle(report, texts, {})
    blob = inv.bundle(report, {name: original}, {})
    assert blob == inv.bundle(report, {name: original}, {})
    with ZipFile(BytesIO(blob)) as files:
        assert archive in files.read("README.md").decode()
        if release != inv.EDITION:
            assert inv.EDITION not in files.read("README.md").decode()
        assert files.read(name) == original
        assert files.read("report.json") == inv.encode(report)
        assert b"'@scope" in files.read("issues.csv")
        bom = json.loads(files.read("software.cdx.json"))
        assert bom["metadata"]["component"]["version"] == release
        assert bom["compositions"] == [{"aggregate": "incomplete"}]
        props = {item["name"]: item["value"] for item in bom["metadata"]["properties"]}
        assert props["autograde:opening-sha256"] == report["opening_sha256"]
        assert props["autograde:report-sha256"] == inv.digest(inv.encode(report))
        assert props["autograde:production-approved"] == "false"
        assert props["autograde:license-review-complete"] == "false"
        assert files.read("SHA256SUMS") == inv.checksums({k: files.read(k) for k in files.namelist() if k != "SHA256SUMS"})


@pytest.mark.parametrize("options,_,name,pins,_kits", VERSIONS)
def test_no_unsigned_replacement_or_mixed_output(tmp_path, monkeypatch, options, _, name, pins, _kits):
    dest = tmp_path.resolve() / name
    payload = b"original review"
    with pytest.raises(ValueError):
        inv.publish(payload, dest, check=False, **options)
    assert not dest.exists()
    monkeypatch.setitem(pins, dest.name, (len(payload), inv.digest(payload)))
    for other, *_ in VERSIONS:
        if other != options:
            with pytest.raises(ValueError, match="파일명"):
                inv.publish(payload, dest, check=False, **other)
    inv.publish(payload, dest, check=False, **options)
    inv.publish(payload, dest, check=True, **options)
    with pytest.raises(inv.offline.Stop):
        inv.publish(payload, dest, check=False, **options)
    dest.write_bytes(b"z" + payload[1:])
    with pytest.raises(ValueError):
        inv.publish(payload, dest, check=True, **options)


def test_conflicting_versions_are_rejected_before_reading_inputs(tmp_path):
    with pytest.raises(ValueError, match="한 버전"):
        inv.collect(tmp_path, tmp_path, tmp_path, readiness=True, delivery=True)
    for cli, inputs in ((inv.main, ["--opening", "a", "--offline", "b", "--evidence", "c"]),
                        (inv.semver.main, ["--candidate", "a", "--offline", "b", "--kit", "c"])):
        with pytest.raises(SystemExit) as error:
            cli([*inputs, "--output", str(tmp_path / "absent.zip"), "--readiness", "--delivery"])
        assert error.value.code == 2
        assert not (tmp_path / "absent.zip").exists()


@pytest.mark.parametrize("version,flag,kits", [
    ("R10.49.21", None, inv.update.OPENING),
    ("R10.49.22", "--readiness", inv.READINESS),
    ("R10.49.23", "--delivery", inv.DELIVERY),
])
def test_embedded_web_inventory_uses_kit_release_not_shared_lock_baseline(material, monkeypatch, version, flag, kits):
    m = material
    monkeypatch.delitem(inv.offline.WEB_RELEASES, "R10.49.19-standard")
    pin = inv.digest(m.kit.read_bytes())
    monkeypatch.setitem(kits, "standard", pin)
    raw = inv.semver.build(m.bundle, m.candidate, kit=m.kit)
    with ZipFile(BytesIO(raw)) as archive:
        report = json.loads(archive.read("report.json"))
        assert report["release"] == version + "-standard"
        assert report["kit"]["kit_sha256"] == pin
        assert report["dependency_baseline"] == "R10.49.18-standard"
    if flag:
        target = m.root / "review.zip"
        inv.semver.main([*m.args, flag, "--output", str(target)])
        assert target.read_bytes() == raw
    wrong = "R10.49.22" if version == "R10.49.23" else "R10.49.23"
    with pytest.raises(ValueError, match="선택한 버전"):
        inv.semver.build(m.bundle, m.candidate, kit=m.kit, kit_pin=pin, expected_release=wrong)
