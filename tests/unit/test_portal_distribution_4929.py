"""A school must be able to trace its files without mixing releases or claiming approval."""
from base64 import b64encode
from copy import deepcopy
from hashlib import sha256
import json
import re

import pytest

from scripts import build_portal_distribution as dist


def _sample():
    report = dict(release=dist.RELEASE, kits={}, components=[], transfers={})
    evidence = dict(release=dist.RELEASE, binary_version_confirmed=False, production_approved=False,
                    license_review_complete=False, targets={})
    for machine in ("macos-arm64", "ubuntu-amd64"):
        name = "@img/sharp-libvips-" + machine
        row = dict(group="npm", name=name, version="1", integrity="pin-" + machine, evidence=machine, targets=[])
        report["components"].append(row)
        for edition in ("standard", "google"):
            report["kits"][edition] = dict(archive_sha256=edition)
            env = f"{edition}/{machine}"
            row["targets"].append(env)
            report["transfers"][env] = dict(sha256=env)
            evidence["targets"][env] = dict(package=name, version="1", integrity=row["integrity"],
                                            sha256=machine, server_sha256=edition, dependency_sha256=env)
    return report, evidence


@pytest.mark.parametrize("field", ["package", "version", "integrity", "sha256", "server_sha256", "dependency_sha256"])
def test_native_evidence_must_identify_the_installed_package(field):
    report, evidence = _sample()
    dist.check_native_evidence(report, evidence)
    evidence["targets"]["google/ubuntu-amd64"][field] = "wrong"
    with pytest.raises(ValueError, match="서버와 패키지"):
        dist.check_native_evidence(report, evidence)


@pytest.mark.parametrize("problem", ["omitted", "duplicate", "uncovered", "old", "license_review_complete",
                                     "binary_version_confirmed", "production_approved"])
def test_every_machine_has_one_record_and_no_inherited_clearance(problem):
    report, evidence = _sample()
    if problem == "omitted":
        evidence["targets"].pop("standard/macos-arm64")
    elif problem == "duplicate":
        report["components"].append(report["components"][1])
    elif problem == "uncovered":
        report["components"][0]["targets"].pop()
    elif problem == "old":
        evidence["release"] = dist.catalog.RELEASE
    else:
        evidence[problem] = True
    with pytest.raises(ValueError):
        dist.check_native_evidence(report, evidence)


@pytest.mark.parametrize("change", ["server", "npm", "transfer", "clearance", "original"])
def test_notices_only_follow_identical_external_inputs(monkeypatch, tmp_path, change):
    baseline = dict(release=dist.catalog.RELEASE, production_approved=False, license_review_complete=False,
                    components=[dict(group="server", version="old"), dict(group="npm", version="old")],
                    transfers={"a": dict(sha256="same")})
    current = deepcopy(baseline)
    current["release"] = dist.RELEASE
    current["components"][0]["version"] = "new"
    failure = "고지 부록과 지문"
    if change == "npm":
        current["components"][1]["version"] = "other"
        failure = "외부 구성"
    if change == "transfer":
        current["transfers"]["a"]["sha256"] = "other"
        failure = "의존성"
    if change == "clearance":
        baseline["production_approved"] = True
        failure = "이전 보충"
    monkeypatch.setattr(dist.desk.web, "OPERATIONS_REPORT_SHA256", dist.digest(dist.encode(baseline)))
    if change == "original":
        baseline["transfers"]["a"]["sha256"] = "tampered"
        failure = "이전 보충"
    prior = {"server/report.json": dist.encode(baseline), "server/supplements/python-notices.zip": b"unverified"}
    with pytest.raises(ValueError, match=failure):
        dist.material_reuse(prior, current, tmp_path)


def test_receipt_verifier_pin_checked_before_reading_or_running(tmp_path):
    (tmp_path / dist.intake.TOOL).write_bytes(b"unreviewed tool")
    with pytest.raises(ValueError, match="다른 파일"):
        dist.references(tmp_path, {})


def test_standalone_pages_bind_current_edition_and_escape_labels():
    data = {"release": dist.RELEASE, "label": "</script><img src=x>"}
    start, check = dist.render(data, []).decode(), dist.render_check(data).decode()
    assert "server/CHECK.html#' + environment" in start and 'href="web/libnsgif.json"' in start
    assert "Object.prototype.hasOwnProperty.call(data.cases,fromDesk)" in check
    assert 'href="../START.html"' in check and "이 보고서는" in check
    for page in (start, check):
        assert dist.RELEASE in page and dist.catalog.RELEASE not in page
        assert "표준판" in page and "Google 선택판" in page
        assert data["label"] not in page and r"\u003c/script\u003e" in page
        for tag in ("script", "style"):
            source, = re.findall(f"<{tag}>(.*?)</{tag}>", page, re.S)
            assert "sha256-" + b64encode(sha256(source.encode()).digest()).decode() in page


def test_release_is_unsigned_even_when_every_selected_input_is_present(tmp_path, monkeypatch):
    monkeypatch.setattr(dist, "server_files", lambda *a: ({}, {}, {}, {"server/SHA256SUMS": b"checked"}))
    monkeypatch.setattr(dist.distribution, "grade_inventory", lambda *a, **kw: ({}, [], {}))
    monkeypatch.setattr(dist.distribution, "selected", lambda *a, **kw: {})
    monkeypatch.setattr(dist.distribution, "exercise_record", lambda images: b"{}")
    files = dist.collect(*([tmp_path] * 7))
    report = json.loads(files["distribution.json"])
    assert report["release"] == report["server"] == dist.RELEASE
    assert all(report[key] is False for key in ("production_approved", "license_review_complete",
                                               "signed", "live_host_inspected"))
    assert report["comparison_tool_sha256"] == dist.pins.TOOL
    assert report["index_sha256"] == dist.pins.INDEX and report["browser_proof_sha256"] == dist.pins.BROWSER
    assert files.pop("SHA256SUMS") == dist.checksums(files)
