"""Exercise the offline Ubuntu trial packer without a native IDE, Node or network."""
from hashlib import sha256
from io import BytesIO
import json
import os
import subprocess
import tarfile
from zipfile import ZipFile

import pytest

from scripts.ide import package_linux_seat as kit


pytestmark = pytest.mark.skipif(os.name != "posix", reason="Linux trial packer")
recipe = kit.recipe
PRACTICE = ("out/localPractice.js", "out/practiceExamples.js", "resources/local-practice-worker.mjs",
            "resources/local-python/runtime.json")
LAUNCH = {"autograde/linux-launcher.mjs": b"new launcher", kit.ENDPOINTS: b"new endpoints",
          "bin/autograde-ide": b"new entry"}


def _manifest():
    upstream = json.loads((kit.CODE / "upstream.json").read_bytes())
    return dict(platform="linux", arch="x64", lifecycle="shared", extensionVersion="0.5.34",
                upstreamCommit=upstream["commit"], nodeVersion=upstream["node"], version=upstream["tag"])


def _vsix(version):
    result = BytesIO()
    with ZipFile(result, "w") as archive:
        for name in sorted((kit.CHANGED | kit.ADDED | set(PRACTICE)) - {"package.json", "README.md"}):
            archive.writestr("extension/" + name, name.encode())
        archive.writestr("extension/package.json", json.dumps(dict(version=version, scripts={}, devDependencies={})))
        archive.writestr("extension/readme.md", b"student instructions")
        archive.writestr("extension/changelog.md", b"omitted")
        for name in sorted(recipe["PYTHON_NOTICES"]):
            archive.writestr("extension/" + name, (kit.ROOT / "extensions/vscode" / name).read_bytes())
    return result.getvalue()


@pytest.mark.parametrize("version", ["0.5.34", "0.5.40", "0.5.41"])
def test_legacy_default_and_explicit_versions_match_the_checker(monkeypatch, version):
    opts = {} if version == "0.5.34" else {"version": version}
    raw = _vsix(version)
    files = recipe["portable_extension"](BytesIO(raw), **opts)
    assert json.loads(files["package.json"]) == {"version": version}
    assert files["README.md"] == b"student instructions" and "changelog.md" not in files
    with pytest.raises(ValueError, match="Expected extension version"):
        recipe["portable_extension"](BytesIO(raw), version="0.5.26")

    def probe(args, **kwargs):
        assert args[-1] == version and args[-2].endswith("/check-ubuntu-classroom.mjs")
        return subprocess.CompletedProcess(args, 0, json.dumps({k: sha256(k.encode()).hexdigest() for k in PRACTICE}))

    monkeypatch.setattr(subprocess, "run", probe)
    recipe["verify_practice_files"](files, **opts)
    files[PRACTICE[0]] = b"wrong module"
    with pytest.raises(ValueError, match="practice files"):
        recipe["verify_practice_files"](files, **opts)


@pytest.fixture
def inputs():
    files = recipe["portable_extension"](BytesIO(_vsix("0.5.41")), version="0.5.41")
    notices = {name: files[name[len(kit.PREFIX):]] if name.startswith(kit.PREFIX) else name.encode()
               for name in recipe["required_notices"](False)}
    sbom = {
        "bomFormat": "CycloneDX",
        "metadata": {"timestamp": "previous build", "properties": [{"name": recipe["REVIEW"], "value": "false"}]},
        "properties": [{"name": recipe["NOTICE_REF"] + name, "value": sha256(data).hexdigest()}
                       for name, data in notices.items()],
        "components": [{"bom-ref": ref, "version": "0.5.34"}
                       for ref in ("autograde-extension", "package:" + kit.PREFIX + "package.json")],
    }
    base = {kit.SBOM: json.dumps(sbom).encode(), "linux-package.json": json.dumps(_manifest()).encode(),
            "editor/electron/autograde-ide": b"unchanged native code", **notices,
            **{k: b"old launcher" for k in LAUNCH if k != kit.ENDPOINTS},
            **{kit.PREFIX + k: b"old" if k in kit.CHANGED else data
               for k, data in files.items() if k not in kit.ADDED}}
    return base, files


def _archive(base):
    buffer = BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz") as dest:
        for key, data in base.items():
            entry = tarfile.TarInfo(kit.BASE + "/" + key)
            entry.size = len(data)
            dest.addfile(entry, BytesIO(data))
    return buffer.getvalue()


@pytest.mark.parametrize("case", ["skip", "extra", "native", "missing", "old-only", "already-added",
                                  "unapproved-path", "no-manifest", "missing-launcher", "existing-endpoints"])
def test_rebuild_requires_the_exact_portable_delta(inputs, case):
    base, files = inputs
    if case == "skip":
        files["out/learningCheckpoint.js"] = base[kit.PREFIX + "out/learningCheckpoint.js"]
    elif case == "extra":
        files["out/extra.js"] = b"extra"
    elif case == "native":
        files["resources/local-python/runtime.json"] = b"replacement"
    elif case == "missing":
        del files["out/pythonImport.js"]
    elif case == "old-only":
        base[kit.PREFIX + "out/unlisted.js"] = b"not in VSIX"
    elif case == "already-added":
        base[kit.PREFIX + "out/pythonImport.js"] = b"old"
    elif case == "unapproved-path":
        base["../outside"] = b"outside"
    elif case == "no-manifest":
        del base["linux-package.json"]
    elif case == "missing-launcher":
        del base["autograde/linux-launcher.mjs"]
    elif case == "existing-endpoints":
        base[kit.ENDPOINTS] = b"old endpoints"
    with tarfile.open(fileobj=BytesIO(_archive(base))) as source, tarfile.open(fileobj=BytesIO(), mode="w") as dest:
        with pytest.raises(ValueError):
            kit.rebuild(source, dest, files, LAUNCH)


@pytest.mark.parametrize("key", ["extensionVersion", "arch", "lifecycle", "platform", "version", "upstreamCommit",
                                 "nodeVersion"])
def test_installation_rejects_mismatched_base_manifest(key):
    with pytest.raises(ValueError):
        kit.installation(json.dumps({**_manifest(), key: "different"}).encode())


@pytest.mark.parametrize("raw", [b"null", b"[]", b'"0.5.34"', b"{"])
def test_installation_rejects_malformed_manifest(raw):
    with pytest.raises(ValueError):
        kit.installation(raw)


@pytest.mark.parametrize("case", ["not-zip", "missing-readme", "missing-manifest", "manifest-type", "wrong-version"])
def test_unusable_vsix_with_correct_digest_is_rejected(tmp_path, case):
    vsix = tmp_path.resolve() / "invalid.vsix"
    if case == "not-zip":
        vsix.write_bytes(b"corrupt package")
    else:
        with ZipFile(vsix, "w") as content:
            if case != "missing-readme":
                content.writestr("extension/readme.md", b"guide")
            if case != "missing-manifest":
                version = "0.5.34" if case == "wrong-version" else "0.5.41"
                manifest = [] if case == "manifest-type" else {"version": version}
                content.writestr("extension/package.json", json.dumps(manifest))
    with pytest.raises(ValueError):
        kit.extension(vsix, sha256(vsix.read_bytes()).hexdigest())


@pytest.mark.parametrize("case", ["stale", "missing", "duplicate", "approved", "component", "old-version",
                                  "duplicate-ref", "duplicate-replaces-other"])
def test_inventory_preserves_unreviewed_notices_and_checks_both_references(inputs, case):
    base, files = inputs
    doc = json.loads(base[kit.SBOM])
    notices = recipe["notice_records"](doc)
    if case == "stale":
        notices["runtime/LICENSE"] = "0" * 64
    elif case == "missing":
        del notices["runtime/LICENSE"]
        doc["properties"] = [row for row in doc["properties"] if not row["name"].endswith("runtime/LICENSE")]
    elif case == "duplicate":
        doc["properties"].append(doc["properties"][0])
    elif case == "approved":
        doc["metadata"]["properties"][0]["value"] = "true"
    elif case == "component":
        doc["components"].pop()
    elif case == "old-version":
        doc["components"][0]["version"] = "0.5.26"
    elif case == "duplicate-ref":
        doc["components"].append(doc["components"][0])
    elif case == "duplicate-replaces-other":
        doc["components"][1] = doc["components"][0]
    with pytest.raises(ValueError):
        kit.inventory(json.dumps(doc).encode(), files, notices, LAUNCH)


@pytest.fixture
def build_inputs(tmp_path, monkeypatch, inputs):
    folder = tmp_path.resolve()
    base, vsix = folder / "base.tar.gz", folder / "extension.vsix"
    base.write_bytes(_archive(inputs[0]))
    vsix.write_bytes(_vsix("0.5.41"))
    monkeypatch.setattr(kit, "BASE_PIN", sha256(base.read_bytes()).hexdigest())
    monkeypatch.setattr(kit, "PAYLOAD", kit.fingerprint(inputs[1]))
    monkeypatch.setattr(kit, "launcher", lambda: LAUNCH.copy())

    def verify(files, *, version):
        assert version == "0.5.41" and files == inputs[1]

    monkeypatch.setitem(recipe, "verify_practice_files", verify)
    return base, vsix, sha256(vsix.read_bytes()).hexdigest()


@pytest.mark.parametrize("case", ["base", "vsix", "payload", "parent"])
def test_bad_inputs_never_create_a_release(build_inputs, monkeypatch, case):
    base, vsix, pin = build_inputs
    output = base.parent / "release"
    if case == "base":
        base.write_bytes(b"unapproved base")
    elif case == "vsix":
        pin = "0" * 64
    elif case == "payload":
        monkeypatch.setattr(kit, "PAYLOAD", "0" * 64)
    elif case == "parent":
        alias = base.parent / "alias"
        alias.symlink_to(base.parent, target_is_directory=True)
        output = alias / "release"
    with pytest.raises(ValueError):
        kit.build(base, vsix, pin, output)
    assert not output.exists()


def test_repeatable_offline_installation_keeps_originals_and_pins_all_files(build_inputs, inputs):
    base, vsix, pin = build_inputs
    output = base.parent / "first"
    second = base.parent / "second"
    manifest = kit.build(base, vsix, pin, output)
    assert kit.build(base, vsix, pin, second) == manifest
    assert sha256((output / "SHA256SUMS").read_bytes()).hexdigest() == manifest
    for line in (output / "SHA256SUMS").read_text().splitlines():
        digest, name = line.split("  ")
        assert sha256((output / name).read_bytes()).hexdigest() == digest
        assert (output / name).read_bytes() == (second / name).read_bytes()
    trial = json.loads((output / "trial.json").read_bytes())
    assert trial["licenseReviewComplete"] is False and trial["status"] == "unsigned-trial"
    assert trial["launcher"] == kit.index(LAUNCH)
    archive = output / (kit.TOP + ".tar.gz")
    assert sha256(archive.read_bytes()).hexdigest() == trial["archiveSha256"]
    installer = (output / "install-python-demo.sh").read_text()
    assert "version=0.5.41\n" in installer and trial["archiveSha256"] in installer
    checker_pin = "18e59bbe458f42ed1432db794d43d75bb1e24e622c72c5abebe04518588d7846"
    assert sha256((output / "check-ubuntu-classroom.mjs").read_bytes()).hexdigest() == checker_pin
    assert "classroom_sha256=" + checker_pin in installer.splitlines()
    assert "--archive" in installer and archive.name in installer and "--practice python" in installer
    with tarfile.open(archive) as result:
        def read(name):
            return result.extractfile(kit.TOP + "/" + name).read()

        assert len(result.getnames()) == trial["archiveEntries"]
        assert result.getmember(kit.TOP + "/bin/autograde-ide").mode == 0o755
        assert read("editor/electron/autograde-ide") == b"unchanged native code"
        assert json.loads(read("linux-package.json")) == dict(_manifest(), extensionVersion="0.5.41")
        for name, data in LAUNCH.items():
            assert read(name) == data
        for name, data in inputs[1].items():
            assert read(kit.PREFIX + name) == data
        doc = json.loads(read(kit.SBOM))
        assert "timestamp" not in doc["metadata"] and doc["serialNumber"].startswith("urn:uuid:")
        assert recipe["notice_records"](doc) == {key: sha256(read(key)).hexdigest()
                                                 for key in recipe["required_notices"](False)}
        assert [row["version"] for row in doc["components"]] == ["0.5.41", "0.5.41"]
        assert doc["components"][1]["hashes"] == [
            {"alg": "SHA-256", "content": sha256(read(kit.PREFIX + "package.json")).hexdigest()}]
    with pytest.raises(FileExistsError):
        kit.build(base, vsix, pin, output)
    assert sha256(base.read_bytes()).hexdigest() == kit.BASE_PIN
    assert sha256(vsix.read_bytes()).hexdigest() == pin
    assert sha256((output / "SHA256SUMS").read_bytes()).hexdigest() == manifest
