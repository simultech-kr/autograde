"""Later upstream notices must never turn into embedded release notices or approvals."""
from io import BytesIO
import json
import os
from pathlib import Path
import sys
import tarfile

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import institution_web_provenance as web
finally:
    sys.path.pop(0)


pytestmark = pytest.mark.skipif(os.name != "posix", reason="Offline evidence intake runs on macOS and Ubuntu")


def archive(items):
    out = BytesIO()
    with tarfile.open(fileobj=out, mode="w:gz") as data:
        for path, raw in items:
            member = tarfile.TarInfo("package/" + path)
            member.size = len(raw)
            data.addfile(member, BytesIO(raw))
    return out.getvalue()


def sample_files():
    return {
        "package.json": web.encode(dict(name="fontkit", version="2.0.2", license="MIT")),
        "dist/module.mjs": b"function $ab$export$c9() {}",
        "src/utils.js": b"// Based on project",
        "dist/module.mjs.map": web.encode(dict(version=3, sources=["src/utils.js"],
                                              sourcesContent=["// Based on project"], mappings="AAAA")),
    }


def test_decode_source_index_persists_cross_line_and_handles_negative_deltas():
    sources = [str(i) for i in range(17)]
    # "gB" is a multi-digit +16. "hB" reverses it. One-field segments have no source.
    mapping = dict(sources=sources, mappings="AAAC,A,AgBAA;;AhBAA")
    assert dict(web._source_lines(mapping)) == {1: {"0", "16"}, 3: {"0"}}
    with pytest.raises(ValueError):
        list(web._source_lines(dict(sources=sources, mappings="ADAA")))


@pytest.fixture
def one_source(monkeypatch):
    monkeypatch.setattr(web, "REFERENCES", (("src/utils.js", "project", 1, 1),))
    return sample_files()


@pytest.mark.parametrize("mode", ["duplicate", "notice", "missing", "different"])
def test_mismatched_archive_is_not_evidence(one_source, monkeypatch, mode):
    items = list(one_source.items())
    if mode == "duplicate":
        items.append(items[-1])
    elif mode == "notice":
        items.append(("LICENSE.txt", b"actual notice"))
    elif mode == "missing":
        items.pop()
    tar = archive(items)
    monkeypatch.setattr(web, "ARCHIVE", web.digest(tar))
    with pytest.raises(ValueError):
        web._source_files(tar + (b"x" if mode == "different" else b""))


@pytest.mark.parametrize("mode", ["wrong_code", "missing_declaration", "ambiguous", "wrong_project"])
def test_bundle_and_exact_original_must_match(one_source, monkeypatch, mode):
    bundle = one_source["dist/module.mjs"]
    if mode == "wrong_code":
        one_source["src/utils.js"] += b"\n// different"
    elif mode == "missing_declaration":
        bundle = b""
    elif mode == "ambiguous":
        bundle *= 2
    else:
        monkeypatch.setattr(web, "REFERENCES", (("src/utils.js", "incorrect", 1, 1),))
    with pytest.raises(ValueError):
        web._references(one_source, bundle)


@pytest.fixture
def run(one_source, tmp_path, monkeypatch):
    intake = tmp_path.resolve()
    inputs = intake / "private"
    compiled = intake / "index.js"
    compiled.write_bytes(one_source["dist/module.mjs"])
    sha = web.digest(compiled.read_bytes())
    metadata = web.digest(one_source["package.json"])
    tar = archive(one_source.items())
    notice, comment = b"later license", "member reply"
    trace = web.encode(dict(parent_sha256="parent",
                            origins={"fontkit@2.0.2": dict(archive=web.digest(tar), metadata_sha256=metadata,
                                                          repository=dict(base=web.RAW + web.RELEASE + "/"))},
                            fontkit=dict(sha256=sha, packages={"fontkit@2.0.2": {
                                "chunk_inputs": {"dist/module.mjs": sha}}}),
                            compiled_files={"package.json": "manifest", "dist/fontkit/index.js": sha}))
    report = web.encode(dict(release="R10.49.23", components=[
        dict(name="@next/font", group="npm-nested", targets=["google/macos-arm64"], version="16.4.6",
             parent_sha256="parent", notices=[], evidence="manifest")]))
    for pin, data in (("TRACE", trace), ("ARCHIVE", tar), ("NOTICE", notice), ("COMMENT", comment.encode()),
                      ("DELIVERY_REPORT_SHA256", report)):
        monkeypatch.setattr(web, pin, web.digest(data))
    for path, data in ((intake / "검토/report.json", report), (intake / "근거검토/web/font-build.json", trace)):
        path.parent.mkdir(parents=True)
        path.write_bytes(data)
    source = {
        web.NPM: tar, "https://registry.npmjs.org/fontkit/2.0.2": web.encode(
            dict(gitHead=web.RELEASE, dist=dict(tarball=web.NPM))),
        web.RAW + web.RELEASE + "/src/utils.js": one_source["src/utils.js"],
        web.RAW + web.RELEASE + "/package.json": one_source["package.json"],
        web.RAW + web.LATER + "/LICENSE": notice,
        web.API + "commits/" + web.LATER: web.encode(dict(sha=web.LATER, files=[
            dict(filename="LICENSE", status="added")])),
        web.COMPARE: web.encode(dict(status="ahead", ahead_by=70, behind_by=0, base_commit=dict(sha=web.RELEASE),
                                     merge_base_commit=dict(sha=web.RELEASE),
                                     html_url=f"https://github.com/foliojs/fontkit/compare/{web.RELEASE}...{web.LATER}")),
        web.API + "issues/comments/7012715374": web.encode(
            dict(html_url=web.REPLY, author_association="MEMBER", body=comment)),
    }
    monkeypatch.setattr(web, "_fetch", source.__getitem__)
    return intake, inputs, compiled, source


def test_collect_keeps_the_issue_open_and_publishes_no_source(run):
    intake, inputs, bundle, source = run
    web.fetch_inputs(inputs)
    source.clear()  # Revalidation must remain entirely offline.
    record, files = web.collect(intake, inputs, bundle)
    assert record["review_required"] and not record["release_notice_confirmed"]
    assert not record["original_notice_in_package"]
    assert record["comparison"]["added"] != record["comparison"]["source"]
    assert record["references"][0]["upstream_version"] is None
    assert set(files) == {"fontkit/LICENSE-later.txt", "fontkit/provenance.json"}
    assert files["fontkit/LICENSE-later.txt"] == b"later license"
    assert json.loads(files["fontkit/provenance.json"]) == record


@pytest.mark.parametrize("mode", ["changed_source", "older_commit", "third_party", "wrong_url", "unverified_notice"])
def test_collection_rejects_unmatched_upstream_data(run, mode):
    _, inputs, _, source = run
    if mode == "changed_source":
        source[web.RAW + web.RELEASE + "/src/utils.js"] += b"extra"
    elif mode == "older_commit":
        source[web.COMPARE] = source[web.COMPARE].replace(b'"ahead"', b'"behind"')
    elif mode == "unverified_notice":
        source[web.RAW + web.LATER + "/LICENSE"] += b"extra"
    else:
        url = web.API + "issues/comments/7012715374"
        obj = json.loads(source[url])
        obj["author_association" if mode == "third_party" else "html_url"] = "other"
        source[url] = web.encode(obj)
    with pytest.raises(ValueError):
        web.fetch_inputs(inputs)
    assert not inputs.exists()


@pytest.mark.parametrize("path", ["index.js", "검토/report.json", "근거검토/web/font-build.json",
                                  "private/LICENSE-later.txt", "private/fontkit-2.0.2.tgz",
                                  "private/source-check.json"])
def test_verify_rejects_changed_installation_or_inputs(run, path):
    intake, inputs, bundle, _ = run
    web.fetch_inputs(inputs)
    (intake / path).write_bytes(b"unverified")
    with pytest.raises(ValueError):
        web.collect(intake, inputs, bundle)
