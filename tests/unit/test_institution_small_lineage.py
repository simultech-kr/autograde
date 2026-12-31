"""The ordinary check is offline and cannot mistake historical evidence for a release notice."""
from base64 import b64encode
from hashlib import sha512
from io import BytesIO
import json
from pathlib import Path
import sys
import tarfile
from zipfile import ZipFile

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import institution_small_lineage as lineage
finally:
    sys.path.pop(0)


def encoded(obj):
    return json.dumps(obj).encode()


def archive(members):
    result = BytesIO()
    with ZipFile(result, "w") as bundle:
        for name, data in members.items():
            bundle.writestr(name, data)
    return result.getvalue()


@pytest.fixture
def sample(tmp_path, monkeypatch):
    """A tiny reviewed snapshot, two manifests and four tarball carriers."""
    root = tmp_path.resolve()
    monkeypatch.setattr(lineage, "_fetch", lambda *_: pytest.fail("network during offline check"))
    source = root / "source"
    source.mkdir()
    (source / "history.json").write_bytes(lineage._history_bytes())
    for key in lineage.PINS:
        data = key.encode()
        (source / key).write_bytes(data)
        monkeypatch.setitem(lineage.PINS, key, lineage.digest(data))
    origins = {"hashes": {}, "records": {}}
    tree, rows = {}, []
    tar = b"exact next source"
    parent = lineage.digest(tar)
    monkeypatch.setattr(lineage, "NEXT_SHA", parent)
    for name, (version, declared) in lineage.VERSIONS.items():
        member = lineage._source_name(name)
        data = f"{name}@{version}".encode()
        origins["hashes"][member] = lineage.digest(data)
        origins["records"][name] = {"sources": [{"url": "https://example.invalid", "sha256": parent}]}
        (source / member).write_bytes(data)
        tree[name + "/package.json"] = lineage.digest(name.encode())
        tree[name + "/index.js"] = lineage.digest((name + "js").encode())
        rows.append(dict(group="npm-nested", name=name, parent_sha256=parent, declared=declared,
                         evidence=tree[name + "/package.json"], version=version))
    monkeypatch.setattr(lineage.compiled, "_compiled", lambda data: tree.copy())
    proof = archive({"origins.json": encoded(origins), "tree.json": encoded(tree)})
    monkeypatch.setattr(lineage.compiled, "PIN", lineage.digest(proof))
    (root / "sources").mkdir()
    (root / "sources" / lineage.compiled.NAME).write_bytes(proof)
    deps = {}
    for i in range(4):
        path = f"target-{i}.zip"
        bundle = archive({lineage.compiled.TARBALL: tar, "platform": str(i).encode()})
        (root / path).write_bytes(bundle)
        deps[path] = lineage.digest(bundle)
    report = encoded(dict(release="R10.49.16", dependency_archives=deps, components=rows))
    (root / "report.json").write_bytes(report)
    monkeypatch.setitem(lineage.pins.REPORTS, lineage.pins.DEFAULT, lineage.digest(report))
    return root, root, source


def test_both_versions_bound_and_historical_text_separate(sample):
    rows, evidence = lineage.collect(*sample)
    assert len(evidence) == 5
    assert set(evidence) == {f.name for f in sample[2].iterdir()}
    assert rows[0]["role"] == "linked-reference"
    assert evidence[rows[0]["declaration"]] == b"string-hash@1.1.3"
    assert rows[0]["reference_url"].startswith("https://creativecommons.org/")
    assert rows[1]["role"] == "historical-only"
    assert "historical" in rows[1]["reference"]
    assert evidence[rows[1]["declaration"]] == b"unistore@3.4.1"
    assert json.loads(evidence[rows[1]["history"]])["release_license_text_verified"] is False
    for row in rows:
        assert row["evidence"] in row["compiled_files"].values()


@pytest.mark.parametrize("file", [
    "report.json", "sources/" + lineage.compiled.NAME, "target-3.zip", "source/history.json",
    "source/cc0-1.0.txt", "source/unistore-historical-license.txt",
    "source/unistore-3.4.1.txt", "source/string-hash-1.1.3.txt",
])
def test_rejects_altered_snapshot_or_any_input(sample, file):
    (sample[0] / file).write_bytes(b"same path, other revision")
    with pytest.raises(ValueError):
        lineage.collect(*sample)


def test_refuses_historical_text_alias_even_if_bytes_match(sample):
    src = sample[2] / "unistore-historical-license.txt"
    dst = sample[0] / "different"
    src.rename(dst)
    src.symlink_to(dst)
    with pytest.raises(ValueError):
        lineage.collect(*sample)


def test_compiled_files_must_match_reference_tree(sample, monkeypatch):
    monkeypatch.setattr(lineage.compiled, "_compiled", lambda _: {})
    with pytest.raises(ValueError):
        lineage.collect(*sample)


@pytest.mark.parametrize("failure", ["", "tag", "parent", "diff", "ahead_by", "tar", "readme"])
def test_history_checks_release_and_deletion_independently(monkeypatch, failure):
    old = BytesIO()
    text = b"prior notice\n"
    with tarfile.open(fileobj=old, mode="w:gz") as bundle:
        entry = tarfile.TarInfo("package/LICENSE")
        data = b"other" if failure == "tar" else text
        entry.size = len(data)
        bundle.addfile(entry, BytesIO(data))
    previous_tar = old.getvalue()
    monkeypatch.setattr(lineage, "OLD_PIN", lineage.digest(previous_tar))
    snapshot = lineage.HISTORY
    monkeypatch.setitem(snapshot, "readme_sha256", lineage.digest(b"current readme"))
    current = b"current archive"
    upstream = {
        snapshot["registry"]: encoded(dict(gitHead="bad" if failure == "tag" else lineage.RELEASE, dist=dict(
            integrity="sha512-" + b64encode(sha512(current).digest()).decode()))),
        snapshot["readme"]: b"current readme",
        snapshot["removal"]: encoded(dict(
            sha=lineage.REMOVAL, parents=[dict(sha="wrong" if failure == "parent" else lineage.PARENT)],
            files=[dict(filename="LICENSE", status="removed", patch="@@\n-other" if failure == "diff"
                        else "@@\n-prior notice")])),
        snapshot["comparison"]: encoded(dict(
            base_commit=dict(sha=lineage.REMOVAL), merge_base_commit=dict(sha=lineage.REMOVAL),
            status="ahead", ahead_by=89 if failure == "ahead_by" else 88, behind_by=0)),
        lineage.OLD_NPM: previous_tar,
    }
    monkeypatch.setattr(lineage, "_fetch", upstream.__getitem__)
    if not failure:
        lineage._verify_history(text, current, b"current readme")
    else:
        with pytest.raises(ValueError):
            lineage._verify_history(text, current, b"wrong" if failure == "readme" else b"current readme")
