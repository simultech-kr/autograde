"""Exercise release receipts, optional upstream comparison and isolated output."""
from io import BytesIO
import json
from pathlib import Path
import sys
import tarfile
import zipfile

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import institution_web_supplement as web
finally:
    sys.path.pop(0)


def package(members):
    stream = BytesIO()
    with tarfile.open(fileobj=stream, mode="w:gz") as tar:
        for name, data in members:
            entry = tarfile.TarInfo("package/" + web.FETCH_PATH + name)
            entry.size = len(data)
            tar.addfile(entry, BytesIO(data))
    return stream.getvalue()


def encoded(data):
    return json.dumps(data, sort_keys=True).encode()


@pytest.fixture
def material(tmp_path, monkeypatch):
    review, bundles, source = [tmp_path.resolve() / name for name in ("review", "offline", "source")]
    source.mkdir()
    files = {"LICENSE": b"embedded notice", "index.js": b"never execute"}
    pkg = package(files.items())
    monkeypatch.setattr(web, "PARENT_SHA", web.digest(pkg))
    monkeypatch.setattr(web, "FETCH", {k: web.digest(v) for k, v in files.items()})
    monkeypatch.setattr(web, "FONT_SHA", web.digest(b"later notice"))
    names = {}
    for edition in ("standard", "google"):
        (bundles / edition).mkdir(parents=True)
        for target in ("macos-arm64", "ubuntu-amd64"):
            name = f"{edition}/{target}.zip"
            with zipfile.ZipFile(bundles / name, mode="w") as archive:
                archive.writestr(web.TARBALL, pkg)
                archive.writestr("flavor.txt", name)
            names[name] = web.digest((bundles / name).read_bytes())
    report = {"release": "R10.49.17", "dependency_archives": names}
    fonts = {"fontkit@2.0.2": {"archive": "a" * 64, "repository": {
        "base": f"{web.RAW}/foliojs/fontkit/{web.FONT_HEAD}/", "registry": "https://example.invalid/registry"}}}
    node = [{"name": "undici/lib/web/fetch", "parent": web.PARENT_SHA,
             "fetch_sha256": web.FETCH["index.js"], "evidence": web.FETCH["LICENSE"],
             "notices": [{"file": "notice.txt"}]}]
    for name, data in (("report.json", report), ("evidence/next/input-origins.json", fonts),
                       ("evidence/node/http-comparisons.json", node)):
        (review / name).parent.mkdir(parents=True, exist_ok=True)
        (review / name).write_bytes(encoded(data))
        monkeypatch.setitem(web.REVIEW_FILES, name, web.digest(encoded(data)))
    (review / "notice.txt").write_bytes(files["LICENSE"])
    _, evidence = web.inspect_local(review, bundles)
    expected = web.render(evidence, b"later notice")
    monkeypatch.setattr(web, "SUMS_SHA", web.digest(expected["SHA256SUMS"]))
    for name, data in expected.items():
        (source / name).write_bytes(data)
    monkeypatch.setattr(web, "download", lambda *_: pytest.fail("unexpected network call"))
    return review, bundles, source


def test_offline_artifact_has_only_notice_and_evidence(material, monkeypatch):
    review, bundles, source = material
    output = source.parent / "rebuilt"
    cli = ["script", "--review", str(review), "--offline", str(bundles)]
    monkeypatch.setattr(sys, "argv", cli + ["--sources", str(source), "--output", str(output)])
    web.main()
    with pytest.raises(web.Stop):
        web.main()
    monkeypatch.setattr(sys, "argv", cli + ["--check", str(output)])
    web.main()
    result = web.build(review, bundles, sources=source)
    assert set(result) == {"README.md", "evidence.json", "SHA256SUMS", web.FONT_FILE}
    assert all((output / name).read_bytes() == data for name, data in result.items())
    assert all(b"never execute" not in data for data in result.values())
    info = json.loads(result["evidence.json"])
    assert not any(info[k] for k in ("production_approved", "publisher_verified", "license_review_complete"))
    assert info["fetch"]["git_commit"] == web.HEAD and info["fetch"]["independent_version"] is None
    assert info["fontkit"]["scope"] == "later-reference-only"
    assert info["fontkit"]["input_git_commit"] != info["fontkit"]["notice_git_commit"]


@pytest.mark.parametrize("path", [
    "review/report.json", "review/evidence/next/input-origins.json", "review/notice.txt",
    "offline/google/macos-arm64.zip", "offline/standard/ubuntu-amd64.zip",
    "source/evidence.json", "source/README.md", "source/SHA256SUMS", "source/extra.js",
    "source/" + web.FONT_FILE,
])
def test_offline_inputs_fail_closed(material, path):
    review, bundles, source = material
    with (source.parent / path).open("ab") as stream:
        stream.write(b" ")
    with pytest.raises(web.Stop):
        web.build(review, bundles, sources=source)


def test_no_writes_under_original_or_linked_sources(material, monkeypatch):
    review, bundles, source = material
    for parent in material:
        monkeypatch.setattr(sys, "argv", ["script", "--review", str(review), "--offline", str(bundles),
                                          "--sources", str(source), "--output", str(parent / "new")])
        with pytest.raises(web.Stop):
            web.main()
        assert not (parent / "new").exists()
    path = source / web.FONT_FILE
    path.rename(source.parent / "notice")
    path.symlink_to(source.parent / "notice")
    with pytest.raises(web.Stop):
        web.build(review, bundles, sources=source)


@pytest.mark.parametrize("change", ["extra", "missing", "different", "duplicate"])
def test_outer_pin_does_not_replace_file_checks(material, monkeypatch, change):
    members = [("LICENSE", b"embedded notice"), ("index.js", b"never execute")]
    if change == "different":
        members[1] = ("index.js", b"modified")
    elif change == "missing":
        members.pop()
    else:
        members.append(members[1] if change == "duplicate" else ("extra.js", b"x"))
    mutated = package(members)
    monkeypatch.setattr(web, "PARENT_SHA", web.digest(mutated))
    with pytest.raises(web.Stop):
        web.fetch_files(mutated)


def test_public_recheck_rejects_changed_code_or_later_notice(material, monkeypatch):
    review, bundles, source = material
    files, evidence = web.inspect_local(review, bundles)
    fetch, font = evidence["fetch"], evidence["fontkit"]
    public = {
        web.UNDICI_REGISTRY: encoded({"gitHead": web.HEAD}),
        web.FETCH_DIR: encoded([{"type": "file", "name": f} for f in files]),
        **{web.FETCH_BASE + key: value for key, value in files.items()},
        fetch["notice_added"]: files["LICENSE"], fetch["notice_moved"]: files["LICENSE"],
        font["registry"]: encoded({"gitHead": web.FONT_HEAD}),
        web.FONT_COMPARE: encoded({"status": "ahead", "ahead_by": 70, "behind_by": 0,
                                   "merge_base_commit": {"sha": web.FONT_HEAD}}),
        web.COMMENT_API: encoded({"html_url": web.COMMENT, "body": "example",
                                  "user": {"login": "blikblum"}, "author_association": "MEMBER"}),
        web.FONT_URL: b"later notice",
    }
    for repo, commit, path, status in (
        ("nodejs/undici", web.ADDED, "lib/fetch/LICENSE", "added"),
        ("nodejs/undici", web.MOVED, "lib/web/fetch/LICENSE", "renamed"),
        ("foliojs/fontkit", web.FONT_LATER, "LICENSE", "added"),
    ):
        item = {"filename": path, "status": status, "changes": 0, "previous_filename": "lib/fetch/LICENSE"}
        public[f"{web.API}/{repo}/commits/{commit}"] = encoded({"sha": commit, "files": [item]})
    monkeypatch.setattr(web, "COMMENT_SHA", web.digest(b"example"))
    evidence["fontkit"]["comment_body_sha256"] = web.COMMENT_SHA
    reference = web.render(evidence, b"later notice")
    monkeypatch.setattr(web, "SUMS_SHA", web.digest(reference["SHA256SUMS"]))
    monkeypatch.setattr(web, "download", public.__getitem__)
    assert web.build(review, bundles, online=True) == reference
    for url in (web.FETCH_BASE + "index.js", fetch["notice_added"], web.FONT_URL):
        public[url] += b" "
        with pytest.raises(web.Stop):
            web.build(review, bundles, online=True)
        public[url] = public[url][:-1]
    public[web.FONT_COMPARE] = encoded({"status": "diverged"})
    with pytest.raises(web.Stop):
        web.build(review, bundles, online=True)
