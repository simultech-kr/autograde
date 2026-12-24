"""Keep supplemental evidence bound to both classroom clients without shipping their code."""
from hashlib import sha256
import json
from pathlib import Path
import zipfile

import pytest


@pytest.fixture
def source(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2] / "scripts"))
    import delivery_ide_sources
    return delivery_ide_sources


def _zip(path, contents, prefix=""):
    sums = "".join(f"{sha256(data).hexdigest()}  {k}\n" for k, data in sorted(contents.items()))
    with zipfile.ZipFile(path, "x") as archive:
        for k, data in contents.items():
            archive.writestr(prefix + k, data)
        archive.writestr(prefix + "SHA256SUMS", sums)
    return sha256(path.read_bytes()).hexdigest()


@pytest.mark.parametrize("wrong", ["none", "zip", "archive", "version", "claim", "contents"])
def test_ubuntu_student_distribution_has_exact_reviewed_tar_and_vsix(source, tmp_path, monkeypatch, wrong):
    tar = "Autograde-IDE-0.5.34-linux-x64.tar.gz"
    body = b"archive fixture"
    digest = sha256(body).hexdigest()
    vsix = "1" * 64
    trial = dict(archiveSha256=digest, vsixSha256=vsix, status="unsigned-trial",
                 licenseReviewComplete=wrong == "claim")
    contents = {k: b"fixture" for k in [tar + ".sha256", "START-HERE.md", "install-python-demo.sh",
                                       "check-linux-workbench.mjs", "check-ubuntu-classroom.mjs"]}
    contents[tar] = b"replaced" if wrong == "archive" else body
    contents["trial.json"] = json.dumps(trial).encode()
    if wrong == "contents":
        contents["unrelated.txt"] = b"other"
    path = tmp_path / source.UBUNTU
    pin = _zip(path, contents, path.stem + "/")
    pins = {"linux-0.5.34/" + tar: digest, "autograde-vscode-0.5.34.vsix": "0"*64 if wrong == "version" else vsix}
    if wrong != "zip":
        monkeypatch.setattr(source, "UBUNTU_SHA", pin)
    if wrong == "none":
        source._verify_ubuntu(path, pins)
    else:
        with pytest.raises(ValueError):
            source._verify_ubuntu(path, pins)


@pytest.mark.parametrize("wrong", ["none", "zip", "ide", "notice", "unused", "version", "approved", "substitute"])
def test_catalog_is_data_only_and_must_correspond_to_each_install(source, tmp_path, monkeypatch, wrong):
    files = {n: b"EXCLUDED" for n in ("index.html", "origins.html", "builtin.html")}
    text = b"Sample license"
    uri = "notices/" + sha256(text).hexdigest() + ".txt"
    files[uri] = text if wrong != "notice" else b"unrelated"
    if wrong == "unused":
        files["notices/" + sha256(b"other").hexdigest() + ".txt"] = b"other"
    entry = dict(ref="pkg", name="example", version="1.0", declarations=["MIT"], notice_paths=[])
    platform = dict(components=[entry], archive_sha256="4"*64)
    base = "notices/ides/ide-notice-review.json"
    files[base] = json.dumps(dict(platforms={"macos-native": platform})).encode()
    digest = sha256(files[base]).hexdigest()
    ide = dict(review_path=base, extension="0.5.34", unique_notices=0,
               artifacts=[dict(path="ide-notice-review.json", sha256=digest)])
    row = dict(ref=entry["ref"], kind="supplemental", declared=entry["declarations"],
               name="example", version="2.0" if wrong == "version" else "1.0",
               docs=[["LICENSE", "notices/unknown.txt" if wrong == "substitute" else uri]])
    index = dict(components=1, rows=[row], archive_sha256=platform["archive_sha256"])
    meta = dict(license_review_complete=False, deployment_ready=wrong == "approved",
                review_sha256="a"*64 if wrong == "ide" else digest)
    files["catalog.json"] = json.dumps(dict(schema="autograde.ide-notice-catalog.v1", text_files=1,
                                            artifacts=ide["artifacts"], extension=ide["extension"],
                                            platforms={"macos-native": index}, **meta)).encode()
    files["report.json"] = json.dumps(dict(schema="autograde.ide-supplemental-origin.v1", **meta)).encode()
    files["builtin.json"] = json.dumps(dict(schema="autograde.builtin-origin.v1", **meta)).encode()
    path = tmp_path / source.CATALOG
    pin = _zip(path, files)
    if wrong != "zip":
        monkeypatch.setattr(source, "CATALOG_SHA", pin)
    monkeypatch.setattr(source, "_verify_ubuntu", lambda *_: None)
    if wrong == "none":
        summary, extras = source.inspect_sources(path, tmp_path, ide, {base: files[base]})
        assert summary["counts"]["macos-native"]["supplemental"] == 1
        assert summary["text_files"] == 1 and extras[uri] == text
        assert set(extras) == {uri, summary["catalog"], summary["report"], summary["builtin"]}
    else:
        with pytest.raises(ValueError):
            source.inspect_sources(path, tmp_path, ide, {base: files[base]})


MAC_SUFFIX = {"0.5.36": "", "0.5.37": "_037", "0.5.38": "_038"}
MAC_RELEASES = {"0.5.36": "R10.18", "0.5.37": "R10.19", "0.5.38": "R10.20"}


def _mac_fixture(folder, source, ide, monkeypatch, issue, new="0.5.36"):
    """Tiny independent Mac app + 0.5.34 source review. No executable or external inputs."""
    import runpy

    prefix = ide.CLASS_PREFIX
    manifest_root = prefix + "editor/app/"
    ext = prefix + ide.recipe.PREFIX
    py = ext + ide.recipe.LOCAL_PYTHON
    old = "0.5.34"
    platform = source.MAC_PLATFORM
    upstream = "2" * 40
    digest = lambda data: sha256(data).hexdigest()
    encode = lambda value: json.dumps(value, sort_keys=True).encode()
    files = {prefix + p: b"shared text" for p in ide.recipe.required_notices(True)}
    components = []

    def add(ref, name, version, declared=None, **more):
        component = {"bom-ref": ref, "name": name, "version": version, **more}
        if declared:
            component["licenses"] = [{"license": {"name": declared}}]
        components.append(component)

    def package(folder, name, version, license="NOASSERTION"):
        path = folder + "package.json"
        pkg = dict(name=name, version=version, license=license, publisher="autograde")
        props = [dict(name="autograde:manifest", value=path)]
        if new == "0.5.38":
            props.append(dict(name="autograde:license-reviewed", value="false"))
            if name == "lib1":
                pkg["licenses"] = [{"type": "MIT"}, {"type": "BSD-2-Clause"}]
                props.extend(dict(name="autograde:legacy-license", value=entry["type"])
                             for entry in pkg["licenses"])
        files[path] = encode(pkg)
        add("package:" + path, name, version, license,
            properties=props,
            hashes=[dict(alg="SHA-256", content=digest(files[path]))])

    add("code-oss", "Code-OSS", "1", properties=[dict(name="autograde:upstream-commit", value=upstream)])
    add("node-runtime", "Node", "26")
    add("electron-runtime", "Electron", "43")
    add("autograde-ide", "Autograde", "1")
    add("autograde-extension", "Autograde extension", new, "UNLICENSED")
    package(ext, "autograde-vscode", new, "UNLICENSED")
    package(manifest_root + "extensions/autograde-ide-profile/", "autograde-ide-profile", "1", "UNLICENSED")
    supplemental = manifest_root + "node_modules/lib0/"
    for i in range(8):
        directory = manifest_root + f"node_modules/lib{i}/"
        package(directory, f"lib{i}", "1")
        if i:
            files[directory + "LICENSE"] = b"shared text"
    builtin = "extensions/bat/package.json"
    package(manifest_root + "extensions/bat/", "bat", "1", "MIT")
    files[supplemental + "entry.js"] = b"not a notice"
    sub = supplemental + "esm/package.json"
    files[sub] = encode({"type": "module"})
    wasm = b"binary sentinel"
    wasm_pin = digest(wasm)
    add("runtime:" + py + "runtime.json", "CPython", "3.12.12", "PSF-2.0",
        hashes=[dict(alg="SHA-256", content=wasm_pin)])
    files[py + "python.wasm"] = wasm
    files[py + "runtime.json"] = encode(dict(version="3.12.12", wasi="preview1", files={"python.wasm": wasm_pin}))
    files[prefix + "autograde/bundle.json"] = encode(dict(extensionVersion=new, arch="arm64", version="1",
                                                         nodeVersion="26", upstreamCommit=upstream))
    props = [dict(name=ide.recipe.NOTICE_REF + p, value=digest(raw))
             for p, raw in files.items() if ide.recipe.is_notice(p)]
    metadata = [dict(name=ide.recipe.REVIEW, value="false")]
    if new == "0.5.38":
        metadata.append(dict(name="autograde:legacy-license-format", value="npm-types-v1"))
    sbom = encode(dict(bomFormat="CycloneDX", components=components, properties=props,
                       metadata={"properties": metadata}))
    files[prefix + ide.recipe.SBOM] = sbom
    archive = folder / "embedded.zip"
    if issue == "wasm":
        files[py + "python.wasm"] = b"other"
    if issue == "direct":
        files[manifest_root + "LICENSE.txt"] = b"other"
    with zipfile.ZipFile(archive, "x") as data:
        for key, raw in files.items():
            data.writestr("Autograde IDE.app/" + key, raw)
    pin = digest(archive.read_bytes())
    suffix = MAC_SUFFIX[new]
    monkeypatch.setattr(ide, "CLASS_MAC_PIN" + suffix, "0"*64 if issue == "unsigned" else pin)
    monkeypatch.setattr(ide, "CLASS_SBOM_PIN" + suffix, "0"*64 if issue == "sbom" else digest(sbom))
    script = runpy.run_path(str(Path(ide.__file__).parent / "ide/python-license-review.py"))
    current = script["worksheet"](archive, pin, dict(sbom_sha256=digest(sbom),
        declarations_needing_review={"NOASSERTION": 8, "UNLICENSED": 3}), mac=True)
    current["archive_sha256"] = "a"*64
    plain = b"shared text"
    notice = f"notices/ides/text/{digest(plain)}.txt"
    other = f"notices/{digest(plain)}.txt"
    rows, additional = [], []
    for item in current["components"]:
        ref = item["ref"]
        docs = [[p, notice] for p in item["notice_paths"]]
        if ref in ("autograde-extension", source.MAC_EXTENSION):
            item["version"] = old
        if ref == source.MAC_EXTENSION:
            item["manifest_sha256"] = "1" * 64
        if docs:
            kind = "included"
        elif ref == "package:" + supplemental + "package.json":
            kind, docs = "supplemental", [["upstream", other]]
            entry_hash = digest(files[supplemental + "entry.js"])
            if issue == "declaration":
                item["declarations"] = ["MIT"]
            if issue == "manifest":
                item["manifest_sha256"] = "0" * 64
            additional.append(dict(ref=ref, installed=1, manifest_sha256=item["manifest_sha256"],
                                   files={"entry.js": {"sha256": "0"*64 if issue == "source" else entry_hash}},
                                   notices=[dict(path="upstream", file=other, sha256=digest(plain))]))
        elif ref == "package:" + manifest_root + builtin:
            kind, docs = "builtin", [[manifest_root + "LICENSE.txt", notice]]
        else:
            kind = "own"
        rows.append(dict(kind=kind, ref=ref, docs=docs, attention=[], note=""))
    rows.append(dict(kind="sub", ref=sub, sha256="0"*64 if issue == "sub" else digest(files[sub])))
    review = encode(dict(platforms={platform: current}))
    common = dict(license_review_complete=False, deployment_ready=issue == "approval",
                  review_sha256=digest(review), upstream_commit=upstream, ide_version=old)
    def record(schema, **part):
        return dict(schema=schema, platforms={platform: dict(archive_sha256=current["archive_sha256"], **part)},
                    **common)
    local = record("autograde.builtin-origin.v1")
    local["manifests"] = [dict(path=builtin, sha256=digest(files[manifest_root + builtin]))]
    source_file = folder / source.CATALOG
    checksum = _zip(source_file, {"catalog.json": encode(dict(extension=old, **record(
        "autograde.ide-notice-catalog.v1", rows=rows))),
        "report.json": encode(record("autograde.ide-supplemental-origin.v1", manifest_prefix=manifest_root,
                                     additional=additional)),
        "builtin.json": encode(local), "notices/ides/ide-notice-review.json": review,
        notice: plain, other: b"replaced" if issue == "extra" else plain})
    monkeypatch.setattr(source, "CATALOG_SHA", checksum)
    return archive, source_file


@pytest.mark.parametrize("new,release", MAC_RELEASES.items())
@pytest.mark.parametrize("issue", ["none", "unsigned", "sbom", "wasm", "direct", "source", "sub",
                                    "declaration", "manifest", "approval", "extra"])
def test_mac_instructor_reuses_unchanged_sources_and_notice_text(tmp_path, source, monkeypatch, issue, new, release):
    import delivery_ides as ide
    files = _mac_fixture(tmp_path.resolve(), source, ide, monkeypatch, issue, new)
    if issue != "none":
        with pytest.raises(ide.InvalidDelivery):
            ide.inspect_instructor_mac(*files, release=release)
        return
    result, data = ide.inspect_instructor_mac(*files, release=release)
    assert result["extension"] == new and result["python"] == "3.12.12"
    assert not result["approved_for_production"] and not result["license_review_complete"]
    assert result["unique_notices"] == 1
    assert not any(b"binary sentinel" in raw or b"not a notice" in raw for raw in data.values())
    if release == "R10.20":
        report = json.loads(data[result["review_path"]])["platforms"][source.MAC_PLATFORM]
        row, = [r for r in report["components"] if r["name"] == "lib1"]
        assert row["legacy_license_types"] == ["MIT", "BSD-2-Clause"]
        assert row["declarations"] == ["NOASSERTION"] and row["ref"] in report["priority"]["NOASSERTION"]
    for row in json.loads(data[result["catalog_path"]])["rows"]:
        assert all(data[ref] == b"shared text" for _, ref in row["docs"])
        assert bool(row["docs"]) == (row["kind"] != "own")
        if row["ref"] in ("autograde-extension", source.MAC_EXTENSION):
            assert row["version"] == new
    origins = json.loads(data[result["origins_path"]])
    supplemental, = origins["supplemental"].values()
    assert data[supplemental["notices"][0]["file"]] == b"shared text"


@pytest.mark.parametrize("new,other", [(a, b) for a in MAC_RELEASES for b in MAC_RELEASES if a != b])
def test_mac_pins_and_extension_identity_cannot_cross_releases(tmp_path, source, monkeypatch, new, other):
    import delivery_ides as ide
    files = _mac_fixture(tmp_path.resolve(), source, ide, monkeypatch, "none", new)
    wrong = MAC_RELEASES[other]
    if new == "0.5.36":
        assert ide.inspect_instructor_mac(*files) == ide.inspect_instructor_mac(*files, release="R10.18")
    with pytest.raises(ide.InvalidDelivery, match="SHA-256 mismatch"):
        ide.inspect_instructor_mac(*files, release=wrong)
    # Neither substituting both pins nor selecting another valid release can change the expected version.
    src, dst = MAC_SUFFIX[new], MAC_SUFFIX[other]
    for key in ("CLASS_MAC_PIN", "CLASS_SBOM_PIN"):
        monkeypatch.setattr(ide, key + dst, getattr(ide, key + src))
    with pytest.raises(ide.InvalidDelivery, match="identity mismatch"):
        ide.inspect_instructor_mac(*files, release=wrong)


@pytest.mark.parametrize("change", ["downgrade", "wrong-format", "repeat-format", "omit", "reorder",
                                     "nonpackage", "upstream", "review"])
def test_mac_038_requires_manifest_backed_evidence_even_when_repinned(tmp_path, source, monkeypatch, change):
    import delivery_ides as ide

    original, catalog = _mac_fixture(tmp_path.resolve(), source, ide, monkeypatch, "none", "0.5.38")
    with zipfile.ZipFile(original) as archive:
        files = {p: archive.read(p) for p in archive.namelist()}
    name = "Autograde IDE.app/" + ide.CLASS_PREFIX + ide.recipe.SBOM
    sbom = json.loads(files[name])
    metadata = sbom["metadata"]["properties"]
    props = next(c["properties"] for c in sbom["components"] if c["name"] == "lib1")
    upstream = next(c["properties"] for c in sbom["components"] if c["bom-ref"] == "code-oss")
    if change == "downgrade":
        # Simulate the old schema: both marker and values disappear. A compatible
        # worksheet can still read the manifests, but this build must reject it.
        metadata.pop()
        del props[-2:]
    elif change == "wrong-format":
        metadata[-1]["value"] = "npm-types-v2"
    elif change == "repeat-format":
        metadata.append(metadata[-1])
    elif change == "omit":
        props.pop()
    elif change == "reorder":
        props[-1], props[-2] = props[-2], props[-1]
    elif change == "nonpackage":
        upstream.append(props[-1])
    elif change == "upstream":
        upstream[0]["value"] = "0" * 40
    else:
        props[1]["value"] = "true"
    files[name] = json.dumps(sbom, sort_keys=True).encode()
    modified = original.with_name("other.zip")
    with zipfile.ZipFile(modified, "x") as archive:
        for path, raw in files.items():
            archive.writestr(path, raw)
    monkeypatch.setattr(ide, "CLASS_MAC_PIN_038", sha256(modified.read_bytes()).hexdigest())
    monkeypatch.setattr(ide, "CLASS_SBOM_PIN_038", sha256(files[name]).hexdigest())
    with pytest.raises(ide.InvalidDelivery):
        ide.inspect_instructor_mac(modified, catalog, release="R10.20")
