"""First-install school disclosures must not inherit the earlier server or its approval."""
import json
import os
from pathlib import Path

import pytest

if os.name != "posix":
    pytest.skip("Institution receipt needs a POSIX host", allow_module_level=True)

from scripts.service_school import components as view

EDITION, TARGET = "standard", "macos-arm64"
KEY = EDITION + "-" + TARGET
order = view.order
KIT, GUIDE = order.offline.names(EDITION, TARGET)
SERVER = order.intake.server(EDITION)


@pytest.fixture(scope="module")
def inputs():
    base = os.getenv("AUTOGRADE_ASSISTED_MEDIA") or os.getenv("AUTOGRADE_SOURCE_TEST_KITS")
    media = Path(base or order.ROOT.parent / "output").resolve()
    if not base and not (media / order.original.FOLDER).is_dir():
        pytest.skip("Supply the reviewed school dependency and installation materials")
    return media, view.inputs(media)


@pytest.mark.parametrize("edition", sorted(order.offline.LABELS))
@pytest.mark.parametrize("target", sorted(order.offline.TARGETS))
def test_notice_and_catalog_evidence_is_current(inputs, edition, target):
    media, data = inputs
    key = edition + "-" + target
    parts = view.files(media, data, edition, target)
    details = json.loads(parts["details"])
    previous = data["archive"]["inv"]["profiles"][key]
    assert details["source_commit"] == view.lab.release.COMMITS[2]
    assert details["installer_sha256"] == view.lab.release.INSTALLERS[edition, 2] != previous["installer_sha256"]
    assert details["bom_sha256"] == view.digest(parts["bom"]) == view.lab.BOM_PINS[key] != previous["bom_sha256"]
    assert details["input_catalog_sha256"] == order.original.CATALOG != view.previous.order.original.CATALOG
    assert details["offline_catalog_sha256"] == order.CATALOG != view.previous.order.CATALOG
    assert details["notices_sha256"] == view.digest(parts["notices"])
    assert details["kit_sha256"] == order.profiles()[key]["sha256"]
    assert details["guide_sha256"] == view.digest(order.guide(edition, target))
    for field in ("source_commit", "installer_sha256", "bom_sha256", "kit_sha256"):
        assert details[field].encode() in parts["notices"]
    assert all(not details[k] for k in (*view.lab.school.base.FLAGS, "document_signed"))
    assert details["original_text_count"] == data["archive"]["proof"]["profiles"][key]["text_count"]
    assert len(details["embedded_markers"]) == 2 and len(details["vips"]["components"]) == 29
    assert len(details["missing_direct_notice"]) == 5
    assert all(view.previous.VERSION.encode() not in raw for raw in parts.values())


@pytest.mark.parametrize("field", ["bom", "installer_sha256", "source_commit", "original_text_count"])
def test_drift_refused(inputs, monkeypatch, field):
    media, data = inputs
    if field == "bom":
        monkeypatch.setitem(data["boms"], KEY, data["boms"]["google-macos-arm64"])
    elif field == "original_text_count":
        monkeypatch.setitem(data["archive"]["proof"]["profiles"][KEY], "text_count", 0)
    else:
        monkeypatch.setitem(data["inv"]["profiles"][KEY], field, data["archive"]["inv"]["profiles"][KEY][field])
    with pytest.raises(ValueError):
        view.files(media, data, EDITION, TARGET)


@pytest.fixture
def example(tmp_path):
    root = tmp_path.resolve()
    delivery = root / "order"
    for folder, names in {
        "portal": [SERVER, order.intake.ARCHIVE, *order.intake.shared.HEADER],
        "offline": [KIT, GUIDE, order.offline.SIGNATURE],
    }.items():
        path = delivery / folder
        path.mkdir(parents=True, mode=0o700)
        for name in names:
            order.io._write(path / name, name.encode())
    return dict(delivery=delivery, output=root / "components.html", expect=EDITION,
                target=TARGET, fingerprint="test-only")


@pytest.mark.parametrize("field", ["signature_verified", "offline_signature_verified"])
def test_signed_status_required_before_disclosure(example, field, monkeypatch):
    fake = dict(signature_verified=True, offline_signature_verified=True)
    fake[field] = False
    monkeypatch.setattr(view._engine, "_signed", lambda *_: fake)
    monkeypatch.setattr(view._engine, "inputs", lambda *_: pytest.fail("read source before signature check"))
    with pytest.raises(ValueError, match=view.ERROR):
        view.publish(example["delivery"].parent / "media", **example)
    assert not example["output"].exists()


def test_unauthenticated_order_produces_no_report(inputs, example, monkeypatch):
    media, _ = inputs
    monkeypatch.setattr(view._engine, "inputs", lambda *_: pytest.fail("accepted unsigned files"))
    with pytest.raises(ValueError) as failure:
        view.publish(media, **example)
    assert str(failure.value) == order.offline.ADVICE["publisher"]
    assert not example["output"].exists()
