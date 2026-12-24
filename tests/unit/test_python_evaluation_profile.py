"""Small synthetic candidates exercise the actual archive readers without real lab data."""
from __future__ import annotations

import hashlib
import importlib.util
import io
import json
from pathlib import Path
import tarfile
import zipfile

import pytest

from autograde.institution_product import validate_profile

SCRIPT = Path(__file__).resolve().parents[2] / "scripts/ide/build-python-profile.py"
spec = importlib.util.spec_from_file_location("python_trial", SCRIPT)
trial = importlib.util.module_from_spec(spec)
spec.loader.exec_module(trial)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def encode(data):
    return json.dumps(data).encode()


def test_python_template_pins_unbuilt_targets_to_the_trial_version():
    clients = json.loads(trial.TEMPLATE.read_text(encoding="utf-8"))["clients"]
    assert {row["target"] for row in clients} == {"linux-native", "macos-native", "windows-native", "windows-wsl2"}
    assert all(row["compatibility"]["extension_version"] == "0.5.34" and row["support_status"] == "planned"
               and row["artifact"]["build_status"] == "not-built" for row in clients)


def seal(root, receipt):
    def checksums(name, names):
        checks = {n: sha((root / name).parent.joinpath(n).read_bytes()) for n in sorted(names)}
        (root / name).write_text("".join(f"{h}  {n}\n" for n, h in checks.items()))
        return checks

    checksums(f"{trial.VERSION}/SHA256SUMS", {Path(trial.MAC_ZIP).name, Path(trial.VSIX).name})
    checksums(trial.TAR + ".sha256", {Path(trial.TAR).name})
    checksums(f"{trial.LINUX}/SHA256SUMS",
              trial.COMPANIONS | {Path(trial.TAR).name, Path(trial.TAR).name + ".sha256"})
    receipt["packages"] = checksums("Python-Class-SHA256SUMS", trial.PACKAGES)
    (root / trial.RECEIPT).write_bytes(encode(receipt))


def licensed_files(contents, *, mac):
    recipe = trial.RECIPE
    resources = "Contents/Resources/" if mac else ""
    prefix = recipe["PREFIX"]
    result = {**{name: name.encode() for name in recipe["required_notices"](mac)}, **contents}
    properties = [{"name": recipe["NOTICE_REF"] + resources + key, "value": sha(data)}
                  for key, data in result.items() if recipe["is_notice"](key)]
    components = [
        {"bom-ref": "autograde-extension", "version": trial.VERSION,
         "licenses": [{"license": {"name": "UNLICENSED"}}]},
        {"bom-ref": "package:" + resources + prefix + "package.json", "version": trial.VERSION,
         "hashes": [{"alg": "SHA-256", "content": sha(contents[prefix + "package.json"])}]},
        {"bom-ref": "runtime:" + resources + prefix + "resources/local-python/runtime.json",
         "version": "3.12.12", "hashes": [{"alg": "SHA-256", "content": sha(b"wasm")}]},
    ]
    result[recipe["SBOM"]] = encode({
        "bomFormat": "CycloneDX", "properties": properties, "components": components,
        "metadata": {"properties": [{"name": recipe["REVIEW"], "value": "false"}]},
    })
    return result


@pytest.fixture
def source(tmp_path, monkeypatch):
    root = tmp_path / "candidates"
    for name in trial.PACKAGES | {f"{trial.LINUX}/{n}" for n in trial.COMPANIONS}:
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_bytes(b"sample")
    with zipfile.ZipFile(root / trial.KIT, "w") as z:
        z.writestr("server/KIT-SHA256.json", encode({name: sha(b"server") for name in trial.KIT_FILES}))
        for name in trial.KIT_FILES:
            z.writestr("server/" + name, b"server")
        for name in ("student/starter.zip", "instructor/grading-private.zip", "class-preview.html"):
            z.writestr(name, b"sample")
    runtime = encode({"version": "3.12.12", "wasi": "preview1",
                      "files": {"python.wasm": sha(b"wasm"), "python312.zip": sha(b"stdlib")}})
    lock = tmp_path / "runtime.json"
    lock.write_bytes(runtime)
    monkeypatch.setattr(trial, "RUNTIME", lock)
    with zipfile.ZipFile(root / trial.VSIX, "w") as z:
        z.writestr("extension/readme.md", b"instructions")
        z.writestr("extension/package.json", encode({"publisher": "autograde", "name": "autograde-vscode",
                                                      "main": "./out/extension.js", "version": trial.VERSION}))
        z.writestr("extension/out/extension.js", b"module")
        for name, data in (("runtime.json", runtime), ("python.wasm", b"wasm"), ("python312.zip", b"stdlib")):
            z.writestr("extension/resources/local-python/" + name, data)
        for key in trial.RECIPE["PYTHON_NOTICES"]:
            z.writestr("extension/" + key, (trial.ROOT / "extensions/vscode" / key).read_bytes())
    contents = {trial.RECIPE["PREFIX"] + n: data for n, data in
                trial.RECIPE["portable_extension"](root / trial.VSIX).items()}
    with zipfile.ZipFile(root / trial.MAC_ZIP, "w") as z:
        manifest = {"extensionVersion": trial.VERSION, "distribution": "macos-shared-lab-pilot", "arch": "arm64"}
        for name, data in {trial.MAC_META: encode(manifest), **licensed_files(contents, mac=True)}.items():
            z.writestr(trial.MAC_ROOT + name, data)
    with tarfile.open(root / trial.TAR, "w:gz") as tar:
        manifest = {"extensionVersion": trial.VERSION, "platform": "linux", "arch": "x64", "lifecycle": "shared"}
        for name, data in {trial.LINUX_META: encode(manifest), **licensed_files(contents, mac=False)}.items():
            item = tarfile.TarInfo(trial.RECIPE["NAME"] + "/" + name)
            item.size = len(data)
            tar.addfile(item, io.BytesIO(data))
    pair = {"status": "unsigned-trial", "archiveSha256": sha((root / trial.TAR).read_bytes()),
            "vsixSha256": sha((root / trial.VSIX).read_bytes())}
    (root / trial.LINUX / "trial.json").write_bytes(encode(dict(
        pair, platform="linux-x64", extensionVersion=trial.VERSION, baseArchiveSha256=trial.RECIPE["BASE_SHA"],
        portableDelta=sorted(trial.RECIPE["DELTA"]), licenseReviewComplete=False)))
    ubuntu = dict(pair, client="Ubuntu 24.04.5 Docker amd64", result={
        "version": trial.VERSION, "scores": [60, 100], "previousBest": 60, "localRequests": 0,
        "material": {"downloaded": 1, "reused": 1}, "syntheticSemesterExport": True})
    (root / f"{trial.LINUX}-acceptance.json").write_bytes(encode(ubuntu))
    seat = {"platform": "macOS", "synthetic": True, "graphical": False, "extension": trial.VERSION,
            "client": "bundled-node", "clean_exits": 2, "students": 2, "restored_latest_each": True,
            "same_session_account_switch_blocked": True, "killed_client_cleaned": True,
            "interrupted_launcher_recovered": True}
    (root / trial.VERSION / "seat-rotation.json").write_bytes(encode(seat))
    (root / trial.ARCHIVE_LOG).write_text("Extracted Mac ZIP codesign and manifest match\n")
    (root / trial.SEAT_LOG).write_text(
        f"sensitive input omitted\n{trial.VERSION} app opened on fresh temporary classroom; matching local origins, "
        "concurrent launch and early finish blocked.\nLauncher exit status cleaned 0\n"
        "Temporary workspace and classroom removed\n")
    seal(root, {"scope": "Local synthetic classes only, uncommitted rehearsal builds. No institutional approval.",
                "tested_on": "2026-12-15", "base_commit": "a" * 40,
                "kit_members_verified": 10,
                "kit": {"fresh_install": True, "empty_authoring_login": True, "guided_browser_grading": [60, 100],
                        "previous_best": 60, "instructor_semester_export": True, "backup_and_restore": True,
                        "archive_revival_denied": True},
                "mac_graphical": {"version": trial.VERSION, "arch": "arm64", "signature": "ad-hoc",
                                  "loopback_launch": True, "workspace_trust_control": True, "normal_exit_cleanup": True,
                                  "concurrent_launch_blocked": True, "early_finish_blocked": True,
                                  "gui_submission_version": "0.5.28"},
                "mac_seat_rotation": seat, "ubuntu_container": ubuntu,
                "previous_https_exercise": {"note": "sensitive input omitted"}})
    return root


def test_repeatable_local_inspection_without_promotion_or_copy(source):
    before = {p: p.read_bytes() for p in source.rglob("*") if p.is_file()}
    pin = sha(before[source / trial.RECEIPT])
    assert trial.evaluate(source, receipt_sha256=pin)["mode"] == "inspect"
    assert not (source / trial.PROFILE).exists() and not (source / trial.EVIDENCE).exists()
    result = trial.evaluate(source, write=True)
    assert result["checked_files"] == {"artifacts": 2, "evidence_references": 1}
    assert result["test_status"] == {"macos-native": "launch-tested", "linux-native": "not-tested",
                                     "windows-native": "not-tested", "windows-wsl2": "not-tested"}
    assert trial.evaluate(source, verify=True, receipt_sha256=pin) == dict(result, mode="verify")
    profile = source / trial.PROFILE
    report = validate_profile(profile, check_artifacts=True)
    assert report["valid"] and not report["deployment_ready"] and not report["evidence_verified"]
    assert not report["recorded_gates"] and len(report["blocking_gates"]) == 10
    for platform in ("linux-native", "macos-native"):
        inventory = result["distribution_inventory"][platform]
        assert inventory["notice_files_verified"] == len(trial.RECIPE["required_notices"](platform == "macos-native"))
        assert inventory["license_review_complete"] is False
        assert inventory["declarations_needing_review"] == {"NOASSERTION": 0, "UNLICENSED": 1}
    assert all(c["signature_status"] == "unsigned" for c in report["clients"])
    assert json.loads(profile.read_text())["release"]["status"] == "draft"
    data = (source / trial.EVIDENCE).read_text()
    assert "sensitive" not in data and "0.5.28" not in data and "ubuntu_24_04_container" in data
    assert all(path.read_bytes() == blob for path, blob in before.items())
    assert {p for p in source.rglob("*") if p.is_file()} - before.keys() == {profile, source / trial.EVIDENCE}


@pytest.mark.parametrize("missing", [False, True])
def test_notice_source_checked_independently_of_ide_agreement(source, missing):
    with zipfile.ZipFile(source / trial.VSIX) as z:
        members = {name: z.read(name) for name in z.namelist()}
    target = "extension/resources/local-python/notices/CPython-LICENSE.txt"
    if missing:
        del members[target]
    else:
        members[target] = b"other text"
    with zipfile.ZipFile(source / trial.VSIX, "w") as z:
        for name, data in members.items():
            z.writestr(name, data)
    with pytest.raises(ValueError, match="Python notice"):
        trial.extension(source / trial.VSIX)


@pytest.mark.parametrize("target_mac", [True, False], ids=["macos", "linux"])
def test_resealed_candidate_requires_code_oss_third_party_notices(request, monkeypatch, target_mac):
    # Remove both the actual file and its SBOM entry before generating the trial's
    # archive digests, acceptance records and receipt. All hashes still agree.
    original = licensed_files

    def omit_notice(contents, *, mac):
        files = original(contents, mac=mac)
        if mac == target_mac:
            name = "editor/app/ThirdPartyNotices.txt"
            files.pop(name, None)
            sbom = trial.RECIPE["SBOM"]
            doc = json.loads(files[sbom])
            ref = trial.RECIPE["NOTICE_REF"] + ("Contents/Resources/" if mac else "") + name
            doc["properties"] = [row for row in doc["properties"] if row["name"] != ref]
            files[sbom] = encode(doc)
        return files

    monkeypatch.setattr(request.module, "licensed_files", omit_notice)
    root = request.getfixturevalue("source")
    with pytest.raises(trial.InvalidTrial, match="missing vendor notices"):
        trial.evaluate(root, write=True)
    assert not (root / trial.PROFILE).exists() and not (root / trial.EVIDENCE).exists()


@pytest.mark.parametrize("change", ["missing", "omitted", "altered", "duplicate", "orphan", "claimed",
                                    "stale-runtime", "missing-sbom"])
def test_notice_check_rejects_inconsistent_resealed_candidate(source, change, capsys):
    archive = source / trial.MAC_ZIP
    with zipfile.ZipFile(archive) as z:
        members = {name: z.read(name) for name in z.namelist()}
    sbom = trial.MAC_ROOT + trial.RECIPE["SBOM"]
    document = json.loads(members[sbom])
    entries = document["properties"]
    name = trial.MAC_ROOT + "licenses/Electron-LICENSE"
    if change == "missing":
        del members[name]
        entries[:] = [record for record in entries if not record["name"].endswith("/Electron-LICENSE")]
    elif change == "omitted":
        entries[:] = [record for record in entries if not record["name"].endswith("/CPython-LICENSE.txt")]
    elif change == "altered":
        members[name] += b"altered"
    elif change == "duplicate":
        entries.append(entries[0])
    elif change == "orphan":
        entries.append({"name": trial.RECIPE["NOTICE_REF"] + "sensitive", "value": sha(b"orphan")})
    elif change == "claimed":
        document["metadata"]["properties"][0]["value"] = "true"
    elif change == "stale-runtime":
        document["components"][-1]["hashes"][0]["content"] = sha(b"another build")
    if change == "missing-sbom":
        del members[sbom]
    else:
        members[sbom] = encode(document)
    with zipfile.ZipFile(archive, "w") as z:
        for name, data in members.items():
            z.writestr(name, data)
    seal(source, json.loads((source / trial.RECEIPT).read_text()))
    assert trial.main(["--source", str(source), "--write"]) == 1
    out = capsys.readouterr().out
    assert "sensitive" not in out and not json.loads(out)["deployment_ready"]
    assert not (source / trial.PROFILE).exists() and not (source / trial.EVIDENCE).exists()


@pytest.mark.parametrize("name", [trial.PROFILE, trial.EVIDENCE])
def test_existing_files_never_overwritten_or_silently_trusted(source, name):
    trial.evaluate(source, write=True)
    (source / name).write_text("altered")
    with pytest.raises(trial.InvalidTrial):
        trial.evaluate(source, write=True)
    with pytest.raises(trial.InvalidTrial):
        trial.evaluate(source, verify=True)
    assert (source / name).read_text() == "altered"


@pytest.mark.parametrize("case", ["old-mac", "mac-failure", "old-linux", "ubuntu-rebound", "seat-mismatch",
                                  "missing-log", "bad-launch", "package", "tampered-helper", "links",
                                  "digest", "extra-path", "duplicate", "mac-manifest", "mac-code", "runtime",
                                  "kit-results", "kit-mismatch"])
def test_no_artifacts_emitted_for_missing_or_inconsistent_evidence(source, case, capsys):
    path = source / trial.RECEIPT
    receipt = json.loads(path.read_text())
    argv = ["--source", str(source), "--write"]
    if case == "old-mac":
        receipt["mac_graphical"]["version"] = "0.5.28"
    elif case == "mac-failure":
        receipt["mac_graphical"]["normal_exit_cleanup"] = 1
    elif case in {"old-linux", "ubuntu-rebound"}:
        ubuntu = receipt["ubuntu_container"]
        if case == "old-linux":
            ubuntu["result"]["version"] = "0.5.28"
        else:
            ubuntu["archiveSha256"] = "a" * 64
        (source / f"{trial.LINUX}-acceptance.json").write_bytes(encode(ubuntu))
    elif case == "seat-mismatch":
        receipt["mac_seat_rotation"]["students"] = 0
    elif case == "missing-log":
        (source / trial.ARCHIVE_LOG).unlink()
    elif case == "bad-launch":
        (source / trial.SEAT_LOG).write_text("sensitive input omitted")
    elif case == "package":
        (source / trial.MAC_ZIP).write_bytes(b"bad")
    elif case == "tampered-helper":
        (source / trial.LINUX / "install-python-demo.sh").write_bytes(b"bad")
    elif case == "links":
        original = source / trial.VERSION
        original.rename(source.parent / "outside")
        original.symlink_to(source.parent / "outside", target_is_directory=True)
    elif case == "digest":
        argv.extend(["--receipt-sha256", "b" * 64])
    elif case == "extra-path":
        with (source / "Python-Class-SHA256SUMS").open("a") as stream:
            stream.write("c" * 64 + "  ../sensitive\n")
    elif case == "duplicate":
        path.write_bytes(b'{"mac_graphical": null,' + encode(receipt)[1:])
    elif case in {"mac-manifest", "mac-code"}:
        archive = source / trial.MAC_ZIP
        with zipfile.ZipFile(archive) as z:
            parts = {n: z.read(n) for n in z.namelist()}
        if case == "mac-manifest":
            key = trial.MAC_ROOT + trial.MAC_META
            parts[key] = parts[key].replace(b"0.5.34", b"0.5.28")
        else:
            parts[trial.MAC_ROOT + trial.RECIPE["PREFIX"] + "out/extension.js"] = b"broken"
        with zipfile.ZipFile(archive, "w") as z:
            for name, data in parts.items():
                z.writestr(name, data)
        seal(source, receipt)
    elif case == "runtime":
        trial.RUNTIME.write_bytes(trial.RUNTIME.read_bytes().replace(b"3.12.", b"3.11."))
    elif case == "kit-results":
        receipt["kit"]["previous_best"] = 100
    elif case == "kit-mismatch":
        (source / "materials/starter.zip").write_bytes(b"another lesson")
        seal(source, receipt)
    if case != "duplicate":
        path.write_bytes(encode(receipt))
    assert trial.main(argv) == 1
    out = capsys.readouterr().out
    assert "sensitive" not in out and not json.loads(out)["deployment_ready"]
    assert not (source / trial.PROFILE).exists() and not (source / trial.EVIDENCE).exists()
