"""Never accept an incompatible field receipt or reuse browser data as executable content."""
from base64 import b64encode
from hashlib import sha256
import json
from pathlib import Path
import re
import sys
from zipfile import ZipFile

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import build_cohort_intake as cohort, build_school_intake as desk
    from scripts.prepare_offline_classroom import Stop
finally:
    sys.path.pop(0)


def test_page_has_one_pinned_script_and_style_and_nonexecutable_records():
    model = {"text": "<img src=x></script><script>bad()</script>"}
    page = desk.render(model).decode()
    assert "@@" not in page and "default-src 'none'" in page and model["text"] not in page
    assert json.loads(page.split('id="data">')[1].split("</script>")[0]) == model
    for tag in ("style", "script"):
        body, = re.findall(f"<{tag}>(.*?)</{tag}>", page, re.S)
        assert f"{tag}-src 'sha256-{b64encode(sha256(body.encode()).digest()).decode()}'" in page


def test_zip_reproducible_and_refuses_prior_release(tmp_path):
    target = tmp_path.resolve() / "test.zip"
    files = {"b": b"b", "a": b"a"}
    expected = desk.bundle(files, target)
    assert desk.bundle(dict(reversed(files.items())), target, check=True) == expected
    with ZipFile(target) as z:
        assert z.namelist() == ["a", "b"] and z.testzip() is None
    with pytest.raises(FileExistsError):
        desk.bundle(files, target)
    with pytest.raises(ValueError):
        desk.bundle({"b": b"bad"}, target, check=True)


@pytest.fixture
def results(tmp_path, monkeypatch):
    root = tmp_path.resolve()
    def reference(tool, edition, target):
        trees = {k: {"item": ["test", 1, "e"]} for k in desk.inspector.LABELS}
        trees[desk.inspector.WEB]["opt"] = ["@emnapi/runtime", 1, "x"]
        return dict(roots=trees, scope=edition + "/" + target, bins={}, kit=edition, transfer=target,
                    review=[dict(evidence=str(j)) for j in range(32)], release="R10.49.23", report_sha256="report")
    monkeypatch.setattr(desk.inspector, "reference", reference)
    for edition in ("standard", "google"):
        for host, target in desk.SYSTEMS.items():
            path = root / (host + "-" + edition)
            path.mkdir()
            raw = desk.sample(reference(None, edition, target))
            (path / "report.json").write_bytes(raw)
            if host == "ubuntu":
                receipt = dict(os="Ubuntu 24.04", architecture="x86_64", release="R10.49.23",
                               edition=edition, kit_sha256=edition, transfer={"sha256": target},
                               comparison_tool_sha256=desk.PIN, comparison_report_sha256=desk.digest(raw),
                               physical_host=False, external_network=False, docker_grading=False,
                               google_external_auth_tested=False, production_approved=False,
                               pages={"/app": 1, "/app/student": 1}, health=dict(ok=True), assets=16,
                               backend=dict(builtin_pilot=dict(teacher=True, student=True, separate_sessions=True)))
                (path / "portal.json").write_text(json.dumps(receipt))
    return root


@pytest.mark.parametrize("kind", ["cross", "extra", "missing", "unverified", "portal", "tool", "approved"])
def test_receipt_integrity(results, kind):
    assert len(desk.stage_reports(results, b"")) == 4
    path = results / "ubuntu-standard"
    file = path / "report.json"
    if kind == "cross":
        file.write_bytes((results / "mac-standard/report.json").read_bytes())
    elif kind == "extra":
        file.write_bytes(file.read_bytes() + b" ")
    elif kind == "missing":
        file.unlink()
    elif kind == "unverified":
        file.write_text(file.read_text().replace('"passed": true', '"passed": false'))
    else:
        path = path / "portal.json"
        record = json.loads(path.read_text())
        if kind == "portal":
            record["backend"]["builtin_pilot"]["separate_sessions"] = False
        elif kind == "tool":
            record["comparison_tool_sha256"] = "0" * 64
        else:
            record["production_approved"] = True
        path.write_text(json.dumps(record))
    with pytest.raises((OSError, ValueError, Stop)):
        desk.stage_reports(results, b"")


def test_cohort_never_reuses_a_previous_checker_or_review(results):
    (results / desk.TOOL).write_bytes(b"prior-checker")
    with pytest.raises(ValueError, match="검증기"):
        cohort.collect(results)
    with pytest.raises(ValueError, match="버전"):
        desk.stage_reports(results, b"", release=cohort.VERSION)
    with pytest.raises(ValueError, match="지문"):
        desk.stage_reports(results, b"", review_digest="new-review")


@pytest.fixture(params=(False, True), ids=("cohort", "bulk"))
def cohort_results(results, monkeypatch, request):
    bulk = request.param
    release = cohort.BULK_VERSION if bulk else cohort.VERSION
    paths = {f"{edition}/{target}": results / f"{host}-{edition}"
             for host, target in desk.SYSTEMS.items() for edition in ("standard", "google")}
    rows = []
    for i in range(36):
        targets = [s for s in paths if i < 28 or s.endswith(tuple(desk.SYSTEMS.values())[(i-28)//4])]
        rows.append(dict(name=(list(cohort.NOTES) + ["other"] * 32)[i], evidence=str(i),
                         group="server" if i == 0 else "python", version="1.0", issues=["pending"],
                         status="pending", review_required=True, targets=targets))
    index = dict(schema="autograde.review-targets.v1", release=release, components=rows,
                 production_approved=False, signed=False, license_review_complete=False, server_wheel_sha256="0",
                 target_list_source={"release": "R10.49.23"}, changed_server_modules=["path"] * 11,
                 kits={"google": "google", "standard": "standard"})
    if bulk:
        index.update(target_list_source=dict(release=cohort.VERSION, sha256=cohort.COHORT_INDEX_PIN),
                     changed_server_modules={k: "digest" for k in cohort.BULK_ADDED | cohort.BULK_CHANGED})
    tool = results / desk.TOOL
    raw = desk.encode(index)
    with ZipFile(tool, "w") as z:
        z.writestr(cohort.INDEX, raw)
    pin = desk.digest(tool.read_bytes())
    monkeypatch.setattr(cohort, "BULK_PIN" if bulk else "PIN", pin)
    original = desk.inspector.reference

    def reference(tool, edition, target):
        ref = original(tool, edition, target)
        return dict(ref, review=[dict(evidence=r["evidence"]) for r in rows if ref["scope"] in r["targets"]],
                    release=release, report_sha256=desk.digest(raw))

    monkeypatch.setattr(desk.inspector, "reference", reference)
    for scope, path in paths.items():
        report = desk.sample(reference(None, *scope.split("/")))
        (path / "report.json").write_bytes(report)
        if (path / "portal.json").exists():
            receipt = json.loads((path / "portal.json").read_bytes())
            receipt["transfer"]["target"] = scope.split("/")[1]
            receipt["backend"]["isolated_authoring_without_grader"] = "rejected"
            receipt.update(release=release, comparison_tool_sha256=pin,
                           comparison=json.loads(report), comparison_report_sha256=desk.digest(report),
                           setup_zip_tested=False, notes="PRIVATE_LOCAL_LOG")
            (path / "result.json").write_bytes(desk.encode(receipt))
    return results, bulk


def test_cohort_keeps_reviews_open_and_does_not_export_local_receipts(cohort_results):
    path, bulk = cohort_results
    with pytest.raises(ValueError, match="검증기"):
        cohort.collect(path, bulk=not bulk)
    files = cohort.collect(path, bulk=bulk)
    assert set(files) == {desk.TOOL, cohort.INDEX, "SHA256SUMS", "START.html", "comparison.json"}
    assert all(b"PRIVATE_LOCAL_LOG" not in raw for raw in files.values())
    info = json.loads(files["comparison.json"])
    assert info["release"] == (cohort.BULK_VERSION if bulk else cohort.VERSION)
    assert info["report_sha256"] == desk.digest(files[cohort.INDEX])
    assert not any(info[k] for k in ("signed", "production_approved", "license_review_complete"))
    index = json.loads(files[cohort.INDEX])
    if bulk:
        assert "편집기" in info["rows"]["0"]["summary"]
        old = index["changed_server_modules"]
        for changed in (dict(old, foo="extra"), {}, ["old"] * 11):
            with pytest.raises(ValueError):
                cohort.review_rows(dict(index, changed_server_modules=changed), info["cases"], bulk=True)
        with pytest.raises(ValueError):
            cohort.review_rows(dict(index, target_list_source={}), info["cases"], bulk=True)
    for field in ("status", "review_required"):
        row = index["components"][0]
        previous = row[field]
        row[field] = "accepted" if field == "status" else False
        with pytest.raises(ValueError):
            cohort.review_rows(index, info["cases"], bulk=bulk)
        row[field] = previous
    index["production_approved"] = True
    with pytest.raises(ValueError):
        cohort.review_rows(index, info["cases"], bulk=bulk)


@pytest.mark.parametrize("field", ["comparison", "isolation", "transfer", "setup"])
def test_cohort_checks_the_ubuntu_test_against_the_original_report(cohort_results, field):
    folder, bulk = cohort_results
    path = folder / "ubuntu-google/result.json"
    receipt = json.loads(path.read_bytes())
    if field == "comparison":
        receipt["comparison"]["passed"] = False
    elif field == "isolation":
        receipt["backend"]["isolated_authoring_without_grader"] = "allowed"
    elif field == "transfer":
        receipt["transfer"]["target"] = "macos-arm64"
    else:
        receipt["setup_zip_tested"] = True
    path.write_bytes(desk.encode(receipt))
    with pytest.raises(ValueError):
        cohort.collect(folder, bulk=bulk)
