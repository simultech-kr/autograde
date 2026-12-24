"""No runtime data, handover files or alternate release assets in the operator package."""
from hashlib import sha256
import json
import os
from pathlib import Path
import runpy
import shutil
from zipfile import ZipFile

import pytest


@pytest.fixture
def delivery(tmp_path, monkeypatch):
    parts = tmp_path.resolve() / "inputs"
    parts.mkdir()
    data = runpy.run_path(str(Path(__file__).resolve().parents[2] / "scripts/build_recovery_release.py"))
    for name in data["PINS"]:
        payload = ("fixture " + name).encode()
        (parts / name).write_bytes(payload)
        monkeypatch.setitem(data["PINS"], name, sha256(payload).hexdigest())
    evidence = tmp_path.resolve() / "reports"
    shutil.copytree(data["EVIDENCE"], evidence)
    for mode in ("latest", "ledger"):
        path = evidence / f"recovery-{mode}.json"
        item = json.loads(path.read_bytes())
        item["kit_sha256"] = data["PINS"]["Autograde-Institution-Python.tar.gz"]
        path.write_text(json.dumps(item))
        monkeypatch.setitem(data["REVIEWED"], path.name, sha256(path.read_bytes()).hexdigest())
    monkeypatch.setitem(data["build"].__globals__, "EVIDENCE", evidence)
    return parts, evidence, data["build"], tmp_path.resolve() / "classroom.zip"


def test_release_uses_current_real_launcher_and_redacted_reports_only(delivery):
    parts, evidence, build, output = delivery
    private = b"private class database, session, or MFA fixture"
    for name in ("classroom-private.tar.gz", "unreviewed.pyz", "state.sqlite3", "lesson.json"):
        (parts / name).write_bytes(private)
        (evidence / name).write_bytes(private)
    first = build(parts, output)
    assert first == sha256(output.read_bytes()).hexdigest()
    assert first == build(parts, output.with_name("other.zip"))
    assert private not in output.read_bytes()
    with ZipFile(output) as z:
        assert z.testzip() is None and all("/" not in name for name in z.namelist())
        assert set(z.namelist()) == set(build.__globals__["PINS"]) | {
            "Autograde-Recovery.pyz", "START.html", "SHA256SUMS", "recovery-latest.html", "recovery-ledger.html",
            "recovery-latest.json", "recovery-ledger.json"}
        assert z.read("SHA256SUMS").decode().splitlines() == [
            sha256(z.read(name)).hexdigest() + "  " + name for name in sorted(z.namelist()) if name != "SHA256SUMS"]
        for mode in ("latest", "ledger"):
            assert f'href="recovery-{mode}.html"'.encode() in z.read("START.html")
            assert json.loads(z.read(f"recovery-{mode}.json"))["mode"] == mode
    with pytest.raises(ValueError):
        build(parts, output)
    assert first == sha256(output.read_bytes()).hexdigest()


@pytest.mark.parametrize("change", ("wrong-server", "other-result", "alias", "html", "modified-time"))
def test_refuses_to_mix_results_kits_or_links(delivery, change):
    parts, evidence, build, output = delivery
    report = evidence / "recovery-latest.json"
    if change == "wrong-server":
        (parts / "Autograde-Institution-Python.tar.gz").write_bytes(b"other kit")
    elif change == "other-result":
        shutil.copyfile(evidence / "recovery-ledger.json", report)
    elif change == "alias":
        os.link(report, parts / "copy")
    elif change == "html":
        (evidence / "START.html").write_bytes(b"changed")
    else:
        report.write_text(json.dumps(dict(json.loads(report.read_bytes()), recovery_seconds=1)))
    with pytest.raises(ValueError):
        build(parts, output)
    assert not output.exists()
