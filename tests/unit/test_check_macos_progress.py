"""The offline pair check must not install software or trust a supplied file list."""
import hashlib
from io import BytesIO
import json
from pathlib import Path
import shutil
from zipfile import ZipFile

import pytest

from scripts.ide import check_macos_progress as tool


@pytest.mark.parametrize("issue", [
    "valid", "closed", "omitted_previous", "wrong_best", "stale", "session", "uninstall", "draft",
    "repeated", "missing_https", "missing_service", "not_checked", "modified", "alias", "cleanup", "active",
])
def test_personal_vscode_trial_requires_complete_distinct_receipts(tmp_path, issue):
    source = Path(__file__).resolve().parents[2] / "docs/testing/assets/seat111"
    folder = tmp_path.resolve() / "evidence"
    folder.mkdir()
    report = folder / "summary.json"
    for name in ["summary.json", "score-1.png", "score-2.png", "score-3.png"]:
        shutil.copyfile(source / name, folder / name)
    record = json.loads(report.read_bytes())
    assert hashlib.sha256(report.read_bytes()).hexdigest() == tool.VSCODE_REPORT
    if issue == "closed":
        record.update(scratch_removed=True)
        del record["retained_empty_directories"]
    if issue == "omitted_previous":
        del record["scores"][0]["previous_best"]
    if issue == "wrong_best":
        record["scores"][2]["previous_best"] = 60
    if issue == "stale":
        record["scores"][2] = record["scores"][1]
    if issue == "session":
        record["fresh_claim_required"] = 1
    if issue == "uninstall":
        record["extension_removed"] = False
    if issue == "draft":
        record["saved_draft_preserved"] = False
    if issue == "repeated":
        record["unique_receipts"] = 2
    if issue == "missing_https":
        del record["routes"][0]["https"]
    if issue == "missing_service":
        record["routes"][0]["https"]["other"] = record["routes"][0]["https"].pop("next")
    if issue == "not_checked":
        record["routes"][0]["internal"]["student_portal"] = False
    if issue == "modified":
        (folder / "score-2.png").write_bytes((folder / "score-1.png").read_bytes())
    if issue == "alias":
        image = folder / "score-3.png"
        image.unlink()
        image.symlink_to(source / image.name)
    if issue == "cleanup":
        record["scratch_removed"] = True
    if issue == "active":
        record["retained_empty_directories"] = 1
    report.write_text(json.dumps(record))
    if issue in ("valid", "closed"):
        assert tool.vscode_record(folder) == record
    else:
        with pytest.raises(ValueError):
            tool.vscode_record(folder)


def _zip(manifest):
    out = BytesIO()
    with ZipFile(out, "w") as f:
        f.writestr("extension/package.json", json.dumps(manifest))
        f.writestr("extension/out/submissionResultMonitor.js", b"monitor")
        for i in range(79):
            f.writestr(f"extension/out/item{i}.js", b"item")
        for i in range(165):
            f.writestr(f"extension/resources/asset{i}", b"image")
        f.writestr("extension/README.md", b"help")
    return out.getvalue()


@pytest.mark.parametrize("case", ("valid", "scripts", "changed", "resource", "missing", "permissions", "old"))
def test_compares_the_whole_runtime(case):
    manifest = {"name": "synthetic", "version": "0.5.42", "main": "./out/item1.js"}
    preview = {**manifest, "scripts": {"build": "never run"}, "devDependencies": {}}
    built = tool._contents(BytesIO(_zip(manifest)), "extension/")
    if case == "old":
        with pytest.raises(ValueError):
            tool._contents(BytesIO(_zip({**manifest, "version": "0.5.41"})), "extension/")
        return
    other = tool._contents(BytesIO(_zip(preview)), "extension/")
    if case == "changed":
        other[1]["out/submissionResultMonitor.js"] = "different"
    if case == "resource":
        other[1]["resources/asset0"] = "different"
    if case == "missing":
        for item in (built, other):
            del item[1]["out/item7.js"]
    if case == "permissions":
        other[0]["capabilities"] = {"untrustedWorkspaces": {"supported": True}}
    if case == "scripts":
        built[0]["scripts"] = {}
    if case == "valid":
        assert tool._compare(built, other) == 80
    else:
        with pytest.raises(ValueError):
            tool._compare(built, other)


@pytest.mark.parametrize("case", ("valid", "link", "altered", "receipt", "foreign", "modified"))
def test_checks_fixed_names_before_replaying_the_pair(tmp_path, monkeypatch, case):
    p = tmp_path.resolve()
    content = _zip({"name": "example", "version": "0.5.42"})
    pin = hashlib.sha256(content).hexdigest()
    (p / "trial.zip").write_bytes(content)
    (p / "start").write_bytes(b"help")
    sums = f"{hashlib.sha256(b'help').hexdigest()}  start\n{pin}  trial.zip\n".encode()
    (p / "SHA256SUMS").write_bytes(sums)
    fingerprint = hashlib.sha256(sums).hexdigest()
    if case == "link":
        (p / "trial.zip").rename(p / "other")
        (p / "trial.zip").symlink_to(p / "other")
    if case == "altered":
        (p / "start").write_bytes(b"altered")
    if case == "receipt":
        fingerprint = "0" * 64
    if case == "foreign":
        (p / "SHA256SUMS").write_bytes(sums + b"0000  ../other\n")
    if case == "modified":
        (p / "trial.zip").write_bytes(content + b"more")
    monkeypatch.setattr(ZipFile, "extractall", lambda *a: pytest.fail("unexpected extraction"))
    args = (p, "trial.zip", pin, fingerprint, ["start"], "extension/")
    if case == "valid":
        assert len(tool._inspect(*args)[1]) == 245
    else:
        with pytest.raises(ValueError):
            tool._inspect(*args)
