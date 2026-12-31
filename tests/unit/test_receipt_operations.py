"""Receipt recovery and the professor hotfix are scoped to distinct releases."""
from __future__ import annotations

from base64 import b64encode
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import re
import shutil
import sys
from zipfile import ZipFile

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import build_classroom_update as build
    from scripts import check_receipt_runtime_sources as sources
    from scripts import classroom_operations as desk
finally:
    sys.path.pop(0)


def test_original_and_expanded_docs_are_separate():
    for version in (27, 28):
        plain = build.manual(version, inspected=False)
        original = build.ROOT / f"docs/operations/python-classroom-update-1049-{version}.md"
        assert plain == original.read_bytes()
        inspected = build.manual(version, inspected=True)
        assert (inspected == plain) == (version == 27)
        if version == 28:
            assert "R10.49.28.1" in inspected.decode() and b"CHECK.html" in inspected
            assert "교수자 ZIP을 그대로 사용합니다" not in inspected.decode()


@pytest.mark.skipif(not shutil.which("pandoc"), reason="release-desk pandoc is optional on application hosts")
@pytest.mark.parametrize("version,sections,commands", [(27, 4, 9), (28, 7, 10)])
def test_all_operator_navigation_and_command_blocks(version, sections, commands):
    data = build.manual(version, inspected=True)
    page = desk.guide(data, target=version).decode()
    anchors = re.findall(r'<a href="#([^"]+)">', page)
    assert len(anchors) == sections + 1 and all(page.count('id="' + key + '"') == 1 for key in anchors)
    assert page.count('<pre class="bash">') == commands
    assert ("일반형 신규 설치 안내 열기" in page) == (version == 28)
    for tag in ("style", "script"):
        code, = re.findall(f"<{tag}>(.*?)</{tag}>", page, re.S)
        assert "sha256-" + b64encode(sha256(code.encode()).digest()).decode() in page
    with pytest.raises(ValueError):
        desk.guide(data, target=55-version)


def test_unreviewed_teacher_archive_is_refused_before_opening(tmp_path, monkeypatch):
    fake = tmp_path.resolve() / "demo.zip"
    fake.write_bytes(b"not an approved archive")
    monkeypatch.setattr(sources, "ZipFile", lambda *a: pytest.fail("opened unknown ZIP"))
    for guided in (True, False):
        with pytest.raises(ValueError, match="SHA-256"):
            sources.demo_inventory(fake, guided=guided)


@pytest.mark.parametrize("change", ["components", "notices", "notices_sha256", "upstream"])
def test_notice_or_runtime_drift_rejected(change):
    reference = dict(components=list(range(5)), notices=list(range(14)), notices_sha256="old", upstream="v1")
    sources.compare_runtime(reference, reference)
    with pytest.raises(ValueError):
        sources.compare_runtime({**reference, change: "other"}, reference)


@pytest.fixture()
def kit(tmp_path, monkeypatch):
    home = tmp_path.resolve()
    index = dict(schema="autograde.review-targets.v1", release=desk.receipt.RELEASE, kits=desk.receipt.SERVERS,
                 target_list_source=dict(release=desk.receipt.PREVIOUS_RELEASE, sha256=desk.receipt.PREVIOUS_INDEX),
                 changed_server_modules={}, changed_source_files=sorted(desk.receipt.CHANGED),
                 signed=False, production_approved=False, license_review_complete=False)
    proof = dict(release=desk.receipt.RELEASE, server_sha256=desk.receipt.SERVERS, source_review_sha256=desk.SOURCES,
                 production_approved=False, license_review_complete=False)

    def make(index_patch=None, source_patch=None):
        packed = BytesIO()
        raw = json.dumps(index | (index_patch or {})).encode()
        with ZipFile(packed, "w") as z:
            z.writestr(desk.prior.INDEX, raw)
        record = json.dumps(proof | (source_patch or {})).encode()
        for name, pin, value in ((desk.prior.INDEX, "RECEIPT_INDEX", raw),
                                 (desk.desk.TOOL, "RECEIPT_TOOL", packed.getvalue()),
                                 ("browser-sources.json", "RECEIPT_SOURCES", record)):
            (home / name).write_bytes(value)
            monkeypatch.setattr(desk, pin, desk.digest(value))
        return home, home / "browser-sources.json", build.manual(28, inspected=True)

    return make


@pytest.mark.parametrize("index,proof", [
    ({"signed": True}, {}), ({"production_approved": True}, {}), ({"license_review_complete": True}, {}),
    ({"changed_source_files": []}, {}), ({"changed_server_modules": {"unexpected": "x"}}, {}),
    ({"target_list_source": {}}, {}), ({}, {"release": "R10.49.27"}), ({}, {"server_sha256": {}}),
    ({}, {"production_approved": True}), ({}, {"source_review_sha256": ""}),
])
def test_reject_cross_release_or_inconsistent_evidence(kit, index, proof, monkeypatch):
    monkeypatch.setattr(desk.desk, "stage_reports", lambda *a, **k: pytest.fail("used unverified sources"))
    with pytest.raises(ValueError):
        desk.collect(*kit(index, proof), target=28)


@pytest.mark.parametrize("name", [desk.desk.TOOL, desk.prior.INDEX, "browser-sources.json"])
def test_reject_altered_inputs(kit, name):
    home, proof, md = kit()
    (home / name).write_bytes(b"modified")
    with pytest.raises(ValueError):
        desk.collect(home, proof, md, target=28)


def test_missing_machine_receipt_stops_packaging(kit, monkeypatch):
    def absent(*a, **k):
        raise FileNotFoundError("private path")
    monkeypatch.setattr(desk.desk, "stage_reports", absent)
    with pytest.raises(ValueError, match="시험 기록") as exc:
        desk.collect(*kit(), target=28)
    assert "private path" not in str(exc.value)


@pytest.mark.parametrize("name", ["sources", "inspection"])
def test_partial_evidence_does_not_silently_publish_a_base_kit(tmp_path, name):
    target = tmp_path.resolve() / "new.zip"
    with pytest.raises(ValueError, match="함께"):
        build.build(tmp_path, target, target=28, **{name: tmp_path})
    assert not target.exists()
