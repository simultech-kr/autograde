"""Build the update ZIP by allowlist only, keeping synthetic receipts and private data apart."""
import hashlib
import json
from pathlib import Path
import runpy
import sys
from zipfile import ZipFile

import pytest


ROOT = Path(__file__).resolve().parents[2]
pytest.importorskip("tomllib")
sys.path.insert(0, str(ROOT))
try:
    from scripts import build_python_update as pack
finally:
    sys.path.pop(0)


@pytest.fixture
def setup(tmp_path, monkeypatch):
    previous, current = (tmp_path.resolve() / x for x in ("old", "new"))
    web = pack.web
    runner = runpy.run_path(str(ROOT / "scripts/check_python_institution.py"))
    runner["CASE_UPDATES"] = {}
    editions, reports = {}, []
    for edition, label in (("standard", "표준판"), ("google", "Google 선택판")):
        pair = []
        for version in (previous, current):
            here = version / edition
            here.mkdir(parents=True)
            (here / "credentials.local").write_bytes(b"private test value")
            value = (edition + version.name).encode()
            pair.append(hashlib.sha256(value).hexdigest())
            (here / web.host.KIT).write_bytes(value)
        old, new = pair
        runner["CASE_UPDATES"][old] = new
        editions[new] = "R10.49.3-u1 · " + label
        base = set(runner["COMMON"]) | web.SHARED_CHECKS
        fresh = base | web.report.REQUIRED | runner["PREVIEW"].keys()
        upgrade = base | web.SWITCH_CHECKS | runner["SWITCH"].keys() | runner["CASE_REVIEW"].keys()
        runs = [dict(scenario=name, seconds=100, passed=True, checks=dict.fromkeys(checks, True))
                for name, checks in (("fresh", fresh), ("upgrade", upgrade))]
        report = dict(schema="autograde.institution-rehearsal.v1", passed=True, synthetic=True,
                      production_approved=False, started_utc="2026-12-24T18:00:00+00:00",
                      os="Darwin", arch="arm64", python="3.12.7", image_platform="linux/arm64",
                      kit_sha256=new, previous_sha256=old, runner_sha256=web.CHECKER,
                      image_sha256=web.host.IMAGES["arm64"], runs=runs)
        path = tmp_path / (edition + ".json")
        path.write_text(json.dumps(report))
        reports.append(path)
    monkeypatch.setattr(web, "EDITIONS", editions)
    monkeypatch.setattr(pack.runpy, "run_path", lambda name: runner)
    return previous, current, *reports, tmp_path.resolve() / "test.zip"


def test_exact_pair_reproducible_zip_contains_only_operator_material(setup):
    *inputs, output = setup
    first = pack.build(*setup)
    assert first == pack.build(*inputs, output.with_name("second.zip"))
    with pytest.raises(ValueError):
        pack.build(*setup)
    assert hashlib.sha256(output.read_bytes()).hexdigest() == first
    with ZipFile(output) as z:
        expected = {"START.html", "SHA256SUMS"}
        for edition in ("standard", "google"):
            expected.update(edition + "/" + member for member in
                            (pack.web.host.KIT, "previous/" + pack.web.host.KIT, "Web-Class.pyz", "report.html"))
            page = z.read(edition + "/report.html").decode()
            assert "갱신·복귀 시험 통과" in page
            assert page.count('href="../START.html"') == 1
            assert f'href="{edition}/report.html"' in z.read("START.html").decode()
        assert len(z.namelist()) == len(expected) and set(z.namelist()) == expected
        lines = z.read("SHA256SUMS").decode().splitlines()
        assert len(lines) == len(expected) - 1
        for line in lines:
            digest, name = line.split("  ", 1)
            assert hashlib.sha256(z.read(name)).hexdigest() == digest
            assert b"private test value" not in z.read(name)


@pytest.mark.parametrize("problem", ["wrong-prior", "cross-edition", "mixed-results", "private-fields", "failed"])
def test_wrong_inputs_never_leave_partial_zip(setup, problem):
    old, new, standard, google, output = setup
    if problem in ("wrong-prior", "cross-edition"):
        folder = old if problem == "wrong-prior" else new
        (folder / "google" / pack.web.host.KIT).write_bytes((folder / "standard" / pack.web.host.KIT).read_bytes())
    elif problem == "mixed-results":
        google.write_bytes(standard.read_bytes())
    else:
        info = json.loads(google.read_bytes())
        if problem == "failed":
            info["runs"][1]["checks"]["case_review_rollback"] = False
        else:
            info["logs"] = "private test value"
        google.write_text(json.dumps(info))
    with pytest.raises((ValueError, pack.web.host.Stop)):
        pack.build(*setup)
    assert not output.exists()
