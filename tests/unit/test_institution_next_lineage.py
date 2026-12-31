"""Never use declarations or a parent project license as a package-specific notice."""
from io import BytesIO
import json
from pathlib import Path
import sys
import tarfile
from zipfile import ZipFile

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import institution_next_lineage as proof
finally:
    sys.path.pop(0)


def _tar(entries):
    stream = BytesIO()
    with tarfile.open(fileobj=stream, mode="w:gz") as tar:
        for name, value in entries:
            item = tarfile.TarInfo(name)
            if value is None:
                item.type = tarfile.SYMTYPE
                item.linkname = "outside"
            else:
                item.size = len(value)
            tar.addfile(item, BytesIO(value) if value else None)
    return stream.getvalue()


def _write(path, data):
    if isinstance(data, dict):
        data = json.dumps(data).encode()
    path.write_bytes(data)
    return proof.digest(data)


@pytest.mark.parametrize("contents", [
    [("package/index.js", b"nonempty")], [], [("package/index.js", None)],
    [("package/index.js", b"")] * 2,
    [("package/index.js", b""), ("package/other", b"")],
])
def test_empty_marker_still_requires_a_unique_regular_file(contents):
    with pytest.raises(ValueError):
        proof._match(_tar(contents), "package/", {"index.js": proof.digest(b"")})


@pytest.fixture
def archive(tmp_path, monkeypatch):
    source = tmp_path / "inputs"
    source.mkdir()
    review = tmp_path / "review"
    (review / "sources").mkdir(parents=True)
    hashes = {}
    for key in ("client-only", "server-only"):
        hashes[key] = {"index.js": b"", "error.js": key.encode(), "package.json": (key + "-spec").encode()}
    client = _tar([("package/" + name, data) for name, data in hashes["client-only"].items()])
    markers = []
    for name, files in hashes.items():
        markers.append(dict(name=name, version="0.0.1", license_declaration="MIT", embedded_notice_present=False,
                            rfc_exports_match=True, npm_sha256=proof.digest(client)))
        markers[-1]["original_and_16.4.6_files"] = [
            dict(url=f"https://example.com/{rev}/{file}", file=file, sha256=proof.digest(blob))
            for rev in ("old", "new") for file, blob in files.items()]
    origin = {"rows": markers, "commit": "old", "next_16.4.6": "new"}
    monkeypatch.setattr(proof, "MARKERS", _write(source / "marker-origin.json", origin))
    font = {f"{n}.js": b"not executed" for n in range(55)}
    font.update({"package.json": b"font", "dist/fontkit/index.js": b"fontkit"})
    hashes[proof.FONT] = font
    nxt = _tar([(proof.PREFIX + name + "/" + file, blob)
                for name, files in hashes.items() for file, blob in files.items()])
    monkeypatch.setattr(proof, "NEXT_SHA256", proof.digest(nxt))
    dependencies = {}
    for n in range(4):
        target = tmp_path / f"target{n}.zip"
        with ZipFile(target, "w") as z:
            z.writestr(proof.TARBALL, nxt)
            z.writestr(proof.CLIENT, client)
        dependencies[target.name] = proof.digest(target.read_bytes())
    monkeypatch.setattr(proof, "ARCHIVES", dependencies)
    packages = {f"p{n}": dict(chunk_inputs={str(i): "abc" for i in range(3)}, files={"LICENSE": f"{n}.txt"})
                for n in range(9)}
    empty = dict(chunk_inputs={}, files={})
    packages.update({"@swc/helpers@0.4.14": empty, "fontkit": empty,
                     "brotli@1.3.3": dict(chunk_inputs={str(i): "abc" for i in range(13)}, files={})})
    refs = {}
    for name, package in packages.items():
        package.update(integrity=name, declaration="MIT")
        refs[name] = dict(metadata_sha256=name, repository=dict(package_sha256=name, declared="MIT"))
    refs["@swc/helpers@0.4.14"]["repository"]["root_reference_sha256"] = _write(
        source / "swc-root-reference.txt", b"reference")
    monkeypatch.setattr(proof, "ORIGINS", _write(source / "input-origins.json", refs))
    manifest = {file: proof.digest(data) for file, data in font.items()}
    compiled = json.dumps(dict(modules={proof.FONT: dict(files=manifest)}, packages=packages)).encode()
    supplement = review / "sources" / "Autograde-Next-Origins.zip"
    with ZipFile(supplement, "w") as z:
        z.writestr("next-16.4.6.fontbuild.json", compiled)
    files = {f"{i}.txt" for i in range(9)} | {"Apache-2.0.txt", "brotli-1.3.3-header-excerpt.txt"}
    trace = dict(fontkit=dict(packages=packages, sha256=proof.digest(b"fontkit"),
                              receipt_sha256=proof.digest(compiled), brotli_apache_headers=[str(i) for i in range(7)]),
                 file_sha256={file: _write(source / file, file.encode()) for file in files})
    monkeypatch.setattr(proof, "TRACE", _write(source / "evidence.json", trace))
    components = [dict(name=name, group="npm-nested", parent_sha256=proof.NEXT_SHA256, notices=[],
                       evidence=proof.digest(files["package.json"])) for name, files in hashes.items()]
    components.append(dict(name="client-only", group="npm", evidence=proof.digest(client), notices=[]))
    report = dict(release="R10.49.16", components=components, dependency_archives=dependencies,
                  supplements={supplement.name: proof.digest(supplement.read_bytes())})
    monkeypatch.setitem(proof.pins.REPORTS, proof.pins.DEFAULT, _write(review / "report.json", report))
    return review, tmp_path, source


def test_evidence_remains_pending_and_does_not_distribute_programs(archive):
    rows, docs = proof.collect(*archive)
    assert len(rows) == len({row["evidence"] for row in rows}) == 4
    assert all(row["review_required"] and row["remaining"] for row in rows)
    assert len(docs) == 15 and all(name.endswith((".txt", ".json")) for name in docs)
    assert sorted(docs) == sorted(file.name for file in archive[2].iterdir())


@pytest.mark.parametrize("target", [
    "review/report.json", "target3.zip", "review/sources/Autograde-Next-Origins.zip",
    "inputs/evidence.json", "inputs/marker-origin.json", "inputs/input-origins.json",
    "inputs/Apache-2.0.txt", "inputs/unknown.txt", "inputs/8.txt", "inputs/swc-root-reference.txt",
])
def test_corrupt_or_untrusted_evidence_fails_closed(archive, target):
    (archive[1] / target).write_bytes(b"other")
    with pytest.raises(ValueError):
        proof.collect(*archive)


def test_last_variant_cannot_substitute_a_different_marker_tarball(archive, monkeypatch):
    file = archive[1] / "target3.zip"
    with ZipFile(file, "r") as original:
        data = original.read(proof.TARBALL)
    with ZipFile(file, "w") as changed:
        changed.writestr(proof.TARBALL, data)
        changed.writestr(proof.CLIENT, b"invalid")
    proof.ARCHIVES[file.name] = proof.digest(file.read_bytes())
    manifest = archive[0] / "report.json"
    record = json.loads(manifest.read_bytes())
    record["dependency_archives"] = proof.ARCHIVES
    monkeypatch.setitem(proof.pins.REPORTS, proof.pins.DEFAULT, _write(manifest, record))
    with pytest.raises(ValueError, match="npm"):
        proof.collect(*archive)
