"""Release integrity, offline export boundaries, and actual signed receipt compatibility."""
from base64 import b64decode
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from zipfile import ZipFile

import pytest

if sys.platform == "win32":
    pytest.skip("POSIX distribution builds", allow_module_level=True)
from scripts import build_portal_provenance as app
from scripts.portal_followup import responses

MEDIA = Path(os.environ.get("AUTOGRADE_SOURCE_TEST_KITS", app.ROOT.parent / "output")).resolve()
SRC = MEDIA / ("Autograde-Sources-" + app.RELEASE)


@pytest.fixture(scope="module")
def actual():
    if not (SRC / "index.json").is_file():
        pytest.skip("Requires the original R10.49.56 review ZIP")
    return json.loads((SRC / "index.json").read_bytes()), {
        key: (app.HERE / key / "report.json").read_bytes() for key in app.REPORTS}


@pytest.mark.parametrize("area", app.REPORTS)
def test_input_pins_and_refusal_of_altered_evidence(area):
    count, pin = app.REPORTS[area]
    data = (app.HERE / area / "report.json").read_bytes()
    assert sha256(data).hexdigest() == pin
    app.check_scope(json.loads(data), count)
    with pytest.raises(ValueError, match="Unexpected technical evidence"):
        app.supplement({"cases": [{"id": i} for i in range(43)]},
                       {k: (b"{}" if k == area else (app.HERE / k / "report.json").read_bytes())
                        for k in app.REPORTS})


@pytest.mark.parametrize("key", ["signed", "production_approved", "license_review_complete",
                                  "redistribution_approved", "index_sha256", "release"])
def test_report_cannot_approve_or_change_binding(key):
    data = json.loads((app.HERE / "web/report.json").read_bytes())
    data[key] = True
    with pytest.raises(ValueError):
        app.check_scope(data, 26)


@pytest.mark.parametrize("number", [55, 56.0, 57.0, 58.0, 61, 60.0, "60", 59.0, "59", "58", "57", True, None])
def test_no_unreviewed_provenance_edition(number):
    with pytest.raises(ValueError):
        app.inputs(number)


@pytest.mark.parametrize("domain", ["image", "web", "browser", "python"])
def test_reports_are_bound_to_the_actual_release(domain):
    for number in app.scope.SUPPORTED:
        release, pin, folder, _, reports = app.inputs(number)
        count, expected = reports[domain]
        raw = (folder / domain / "report.json").read_bytes()
        assert sha256(raw).hexdigest() == expected
        doc = json.loads(raw)
        assert doc["release"] == release and doc["index_sha256"] == pin
        app.check_scope(doc, count, number=number)
        with pytest.raises(ValueError):
            app.check_scope(doc, count, number=57 if number == 56 else 56)


def test_teacher_logout_change_and_report_isolation(tmp_path):
    release, pin, folder, _, reports = app.inputs(57)
    source = MEDIA / ("Autograde-Sources-" + release)
    if not source.exists() and "AUTOGRADE_SOURCE_TEST_KITS" not in os.environ:
        pytest.skip("Requires the .57 source kit")
    index = json.loads((source / "index.json").read_bytes())
    cases = {row["id"]: row for row in index["cases"]}
    own = cases["component-0261"]["first_party"]
    assert len(own["changed"]) == 11 and own["added"] == ["autograde/instructor_seat.js"]
    assert {p.split("/")[-1] for p in own["metadata"]} == {"RECORD", "METADATA"}
    docs = {area: (folder / area / "report.json").read_bytes() for area in reports}
    view, data = app.supplement(index, docs, number=57)
    assert len(view) == len(cases) == 43
    for key, item in view.items():
        text = data[item["memo"]].decode()
        assert release in text and pin in text and cases[key]["sha256"] in text
        assert app.INDEX not in text and "R10.49.56-" not in text
    docs["web"] = (app.HERE / "web/report.json").read_bytes()
    with pytest.raises(ValueError, match="Unexpected technical evidence"):
        app.supplement(index, docs, number=57)
    result = app.build(MEDIA, tmp_path.resolve() / "evidence", number=57)
    assert result["pending"] == 43 and result["production_approved"] is False


def test_original_index_and_each_download(actual):
    index, docs = actual
    view, files = app.supplement(index, docs)
    assert len(view) == 43 and len(files) == 90
    for case in index["cases"]:
        cid = case["id"]
        item = view[cid]
        text = files[item["memo"]]
        assert text == b64decode(item["memoBytes"], validate=True)
        assert item["remaining"].encode() in text and case["sha256"].encode() in text
        expected = {p["file"] for p in index["profiles"] if cid in p["cases"]}
        proof = json.loads(files[item["detail"]])
        assert set(proof["files"]) == expected and all(f.encode() in text for f in expected)
        assert proof["case"]["id"] == cid
        assert not proof["production_approved"]
        assert files[item["report"]] == docs[item["area"]]
    index["profiles"][0]["cases"].pop()
    with pytest.raises(ValueError, match="delivery mismatch"):
        app.supplement(index, docs)


def test_packaged_files_are_checked_and_never_overwrite_sources(actual, tmp_path):
    target = tmp_path.resolve() / "evidence"
    with pytest.raises(ValueError):
        app.build(MEDIA, SRC)
    out = app.build(MEDIA, target)
    assert out["verified_batches"] == 0 and out["pending"] == out["technical_cases"] == 43
    with ZipFile(target / app.ZIP) as z:
        assert len(z.namelist()) == len(set(z.namelist()))
        assert sha256(z.read("index.json")).hexdigest() == app.INDEX
        assert "status.json" not in z.namelist()
        for line in z.read("SHA256SUMS").decode().splitlines():
            pin, name = line.split("  ")
            assert sha256(z.read(name)).hexdigest() == pin
        html = z.read("START.html").decode()
        for label in ("style", "script"):
            body, = re.findall(f"<{label}>(.*?)</{label}>", html, re.S)
            assert app.b64encode(sha256(body.encode()).digest()).decode() in html
    assert app.build(MEDIA, target, verify=True)["checked"]
    (target / "technical/component-0001.txt").write_bytes(b"changed")
    with pytest.raises(ValueError):
        app.build(MEDIA, target, verify=True)


@pytest.mark.skipif(not shutil.which("ssh-keygen"), reason="OpenSSH test key required")
@pytest.mark.parametrize("number", app.scope.SUPPORTED)
def test_signed_status_separate_from_evidence_and_private_files(actual, tmp_path, number):
    release, pin_index, *_ = app.inputs(number)
    source = MEDIA / ("Autograde-Sources-" + release)
    if not source.exists() and "AUTOGRADE_SOURCE_TEST_KITS" not in os.environ:
        pytest.skip("Requires the matching source kit")
    root = tmp_path.resolve()
    batch = root / "received"
    batch.mkdir()
    target = root / "report"
    private = b"fake-response-document-not-for-distribution"
    (batch / "document.txt").write_bytes(private)

    def keygen(*args):
        return subprocess.run(["ssh-keygen", *args], capture_output=True, cwd=root, check=True, timeout=10).stdout

    keygen("-q", "-t", "ed25519", "-N", "", "-f", "operator", "-C", "ephemeral-test")
    pin = keygen("-lf", "operator.pub").decode().split()[1]
    responses.prepare(source / "index.json", pin_index, batch, pin, [("component-0032", "reviewed", "document.txt")])
    keygen("-Y", "sign", "-f", "operator", "-n", responses.NAMESPACE, str(batch / responses.RECEIPT))
    args = [(batch, root / "operator.pub", pin)]
    with pytest.raises(ValueError):
        app.build(MEDIA, batch / "hidden", args, number=number)
    other = MEDIA / ("Autograde-Sources-" + app.inputs(57 if number == 56 else 56)[0])
    if other.exists():
        with pytest.raises(ValueError):
            app.build(MEDIA, root / "cross-version", args, number=57 if number == 56 else 56)
        assert not (root / "cross-version").exists()
    result = app.build(MEDIA, target, args, number=number)
    assert result["pending"] == 42 and result["verified_batches"] == 1
    assert not result["production_approved"] and result["archive_sha256"] is None
    assert not list(target.glob("*.zip")) and (target / "status.json").is_file()
    assert not any(private in file.read_bytes() for file in target.rglob("*") if file.is_file())
    (batch / "document.txt").write_bytes(b"changed")
    with pytest.raises(ValueError):
        app.build(MEDIA, root / "invalid", args, number=number)
    assert not (root / "invalid").exists()
