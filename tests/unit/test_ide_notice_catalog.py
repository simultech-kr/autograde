"""The review can combine pinned artifacts, never infer approval or execute a notice."""
from base64 import b64encode
import hashlib
import json
from pathlib import Path
import re
import runpy

import pytest

proof = runpy.run_path(str(Path(__file__).resolve().parents[2] / "scripts/ide/verify_npm_origins.py"))
catalog = proof["ide_notice_catalog"]
digest = proof["digest"]


def inputs():
    raw = b"<script>never execute a notice</script>"
    sha = digest(raw)
    doc = "notices/ides/text/" + sha + ".txt"
    candidate = "notices/" + sha + ".txt"
    review, detail, summary, stats, index = {}, {}, {}, {}, {}
    for platform in catalog.PLATFORMS:
        own = dict(name="Autograde IDE", version="1", declarations=[], ref="product", notice_paths=[])
        extra = dict(name="component", version="1", declarations=["MIT"], ref="example",
                     notice_paths=[], manifest_sha256=sha)
        prefix = platform + "/"
        builtin = dict(name="code", version="1", declarations=["MIT"], ref="package:" + prefix + "demo",
                       notice_paths=[], manifest_sha256=sha)
        direct = dict(name="node", version="1", declarations=["MIT"], ref="node", notice_paths=[prefix+"license"])
        review[platform] = dict(archive_sha256=sha, components=[direct, extra, builtin, own],
                                notice_sha256={prefix+"license": sha, "unknown": sha}, supplemental_notice_sha256={},
                                unmatched_notice_paths=["unknown"], manifest_files_without_name_or_version=["foo"])
        index[platform] = {prefix+"license": doc, "unknown": doc}
        check = dict(path="foo", owner_ref="node", sha256=sha, category="ESM", requires_review=False, missing_targets=[])
        record = dict(kind="repository", path="example", file=candidate, sha256=sha)
        detail[platform] = dict(
            manifest_prefix=prefix, components=4, archive_sha256=sha, directly_linked=1, upstream_candidates=1,
            root_notices={"license": {}}, submanifests=dict(rows=[check], targets_checked=True, counts={"ESM": 1}),
            additional=[dict(own, kind="application", installed=0, notices=[]),
                        dict(extra, kind="npm", owner="test", notices=[record], missing=0, changed=0, not_checked=0)])
        stats[platform] = {"components": 4}
        summary[platform] = {"archive_sha256": sha}
    files = {doc: raw, candidate: raw, "review.json": json.dumps({"platforms": review}).encode(),
             "index.json": json.dumps(index).encode()}
    common = dict(license_review_complete=False, deployment_ready=False, ide_version="0.5.34",
                  review_sha256=digest(files["review.json"]))
    return (dict(common, platforms=detail),
            dict(common, platforms=summary, manifests=[dict(path="demo", sha256=sha)]),
            dict(common, platforms=stats, artifacts=[], review_path="review.json", index_path="index.json",
                 extension="0.5.34"), files)


def test_catalog_distinguishes_own_aliases_supplemental_and_separate_paths():
    args = inputs()
    result = catalog.collect(*args)
    assert result["deployment_ready"] is result["license_review_complete"] is False
    for p in result["platforms"].values():
        assert p["components"] == 4 and len(p["rows"]) == 6
        assert p["counts"] == {name: 1 for name in catalog.KINDS}
    assert result["text_files"] == 2
    result["platforms"]["macos-native"]["rows"][0]["name"] = "</script><script>test</script>"
    page = catalog.render(result).decode()
    assert "</script><script>test" not in page and "never execute" not in page
    assert "innerHTML" not in page and "http://" not in page and "https://" not in page
    payload, = re.findall(r'id="catalog">(.*?)</script>', page, re.S)
    assert json.loads(payload) == result
    for tag in ("script", "style"):
        body, = re.findall(rf"<{tag}>(.*?)</{tag}>", page, re.S)
        pin = b64encode(hashlib.sha256(body.encode()).digest()).decode()
        assert f"{tag}-src 'sha256-{pin}'" in page


@pytest.mark.parametrize("case", ["changed", "outside", "missing", "duplicate", "wrong_version", "alias",
                                  "approval", "unverified_paths", "unlinked", "different_archive", "builtin"])
def test_inconsistent_component_or_artifact_refused(case):
    report, builtin, delivery, files = inputs()
    item = report["platforms"]["linux-native"]
    if case == "changed":
        files[next(iter(files))] = b"changed"
    elif case == "outside":
        item["additional"][1]["notices"][0]["file"] = "../untested"
    elif case == "missing":
        item["additional"].pop()
    elif case == "duplicate":
        item["additional"].append(item["additional"][1])
    elif case == "wrong_version":
        item["additional"][0]["version"] = "2"
    elif case == "alias":
        item["submanifests"]["rows"][0]["owner_ref"] = "not-in-sbom"
    elif case == "approval":
        delivery["deployment_ready"] = True
    elif case == "unverified_paths":
        item["submanifests"]["targets_checked"] = False
    elif case == "unlinked":
        review = json.loads(files["review.json"])
        review["platforms"]["linux-native"]["unmatched_notice_paths"] = []
        files["review.json"] = json.dumps(review).encode()
        builtin["review_sha256"] = report["review_sha256"] = digest(files["review.json"])
    elif case == "different_archive":
        item["archive_sha256"] = "x"
    else:
        builtin["manifests"][0]["sha256"] = "x"
    with pytest.raises(ValueError):
        catalog.collect(report, builtin, delivery, files)


def test_review_pin_rejects_an_alternate_host_or_metadata_path_even_with_same_bytes(tmp_path):
    owner = "format@0.2.2"
    pin = proof["UPSTREAM_NOTICES"][owner]
    altered = dict(pin, url=pin["url"].replace("samsonjs", "attacker"))
    with pytest.raises(ValueError):
        proof["repository_evidence"](owner, altered, tmp_path, False, {})
    raw = b"document"
    sha = digest(raw)
    (tmp_path / (sha + ".txt")).write_bytes(raw)
    base = pin["url"].rsplit("/", 1)[0]
    for suffix in ("/LICENSE", "/../format.js", "/evil.js", "/index.js#part"):
        with pytest.raises(ValueError):
            proof["npm"].cached(tmp_path, sha, base + suffix, False, source_check=True)
    assert proof["npm"].cached(tmp_path, sha, base + "/format.js", False, source_check=True) == raw
    with pytest.raises(ValueError):
        proof["npm"].cached(tmp_path, sha, base + "/format.js", False)


def test_no_unsafe_bundle_output(tmp_path):
    with pytest.raises(ValueError):
        proof["write_bundle"](tmp_path / "out", {"../test": b"bad"})
    assert not (tmp_path / "test").exists()
