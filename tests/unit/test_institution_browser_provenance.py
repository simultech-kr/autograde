"""Only current embedded runtime bytes can use the archived upstream comparison."""
from io import BytesIO
import json
from pathlib import Path
import sys
from zipfile import ZipFile

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import institution_browser_provenance as review
    from scripts import readiness_browser_evidence as current
finally:
    sys.path.pop(0)


def test_unexpected_reference_is_rejected_before_parsing_or_opening_any_lab(tmp_path):
    (tmp_path / "source-review.json").write_bytes(b"not valid")
    with pytest.raises(ValueError, match="SHA-256"):
        review.collect(tmp_path / "missing", tmp_path)


@pytest.fixture
def sample(tmp_path, monkeypatch):
    reader = review.upstream
    page = b"synthetic page"
    buf = BytesIO()
    with ZipFile(buf, "w") as z:
        z.writestr(review.browser.review.PAGE, page)
    student = tmp_path / review.browser.STUDENT
    student.parent.mkdir(parents=True)
    student.write_bytes(buf.getvalue())
    texts = {"notices/" + k: k.encode() for k in review.NOTICES}
    pins = {k: review.digest(k.encode()) for k in review.NOTICES}
    for k, pin in pins.items():
        monkeypatch.setitem(reader.lab.REFS, k, (reader.lab.REFS[k][0], pin))
    prior = dict(release="R10.49.7", files=reader.lab.FILES, source_trees_sha256=reader.PINS,
                 source_files_sha256={k: v[1] for k, v in reader.PUBLIC.items()},
                 notices_sha256=pins, pyodide={"version": "0.27.7"}, sdk={}, source_urls={},
                 musl={"base": {"matching": 1, "sdk_files": 1}, "fork": {"matching": 1}},
                 compiler_rt={"base": {"matching": 1, "sdk_files": 1}, "fork": {"matching": 1},
                              "matching_wasm_paths": ["a"]})
    reference = json.dumps(prior).encode()
    (tmp_path / reader.REPORT).write_bytes(reference)
    (tmp_path / reader.INVENTORY).write_bytes(b"{}")
    monkeypatch.setattr(review, "REFERENCE", review.digest(reference))
    monkeypatch.setattr(review, "TREES", review.digest(b"{}"))
    monkeypatch.setattr(review, "STUDENT", review.digest(buf.getvalue()))
    monkeypatch.setattr(reader, "validate", lambda t: None)
    monkeypatch.setattr(review.browser.review, "_page", lambda data, marker: ([], [], "tree"))
    monkeypatch.setattr(review.browser.portal, "notice_files", lambda items: ([], texts))
    monkeypatch.setattr(reader.sdk, "_markers", lambda raw: ["a"])
    monkeypatch.setattr(reader, "compare", lambda trees, paths: {
        "musl": prior["musl"], "compiler_rt": dict(prior["compiler_rt"], matching_wasm_paths=paths)})
    return student, texts


@pytest.mark.parametrize("release", ["R10.49.15", "R10.49.16", "R10.49.17"])
def test_prior_and_current_reports_and_scope_are_distinct(tmp_path, sample, release):
    summary, files = review.collect(tmp_path, tmp_path, release=release)
    assert set(files) == {"browser/" + name for name in (
        "source-review.json", "source-trees.json", "reference-r10.49.7.json", "README.md")}
    record = json.loads(files["browser/source-review.json"])
    assert record["release"] == summary["release"] == release
    assert record["reference_release"] == "R10.49.7"
    assert files["browser/reference-r10.49.7.json"] == (tmp_path / "source-review.json").read_bytes()
    assert record["student_sha256"] == review.digest(sample[0].read_bytes())
    assert record["page_sha256"] == review.digest(b"synthetic page")
    assert not record["independent_binary_versions_confirmed"] and not summary["license_review_complete"]
    assert not summary["production_approved"] and not record["publisher_verified"]
    assert summary["review_sha256"] == review.digest(files["browser/source-review.json"])
    assert summary["notices"] == 3
    for pin in record["notices_sha256"].values():
        assert f"../notices/{pin}.txt" in files["browser/README.md"].decode()


@pytest.mark.parametrize("which", ["trees", "student", "notice", "markers"])
def test_valid_archived_receipt_cannot_cover_a_different_input(tmp_path, sample, monkeypatch, which):
    student, texts = sample
    if which == "trees":
        (tmp_path / review.upstream.INVENTORY).write_bytes(b"changed")
    elif which == "student":
        student.write_bytes(b"other class")
    elif which == "notice":
        texts["notices/stackframe.txt"] = b"changed"
    else:
        monkeypatch.setattr(review.upstream.sdk, "_markers", lambda raw: ["b"])
    with pytest.raises(ValueError):
        review.collect(tmp_path, tmp_path)


@pytest.fixture
def cpython_report(monkeypatch):
    # Keep real notice comments, including the two with combined licenses.
    records = current.opening.browser.NOTICES["extra_notices"]()
    notices, items = {}, []
    for name, key in current.SELECTED.items():
        if key not in current.MARKERS:
            continue
        rec, = [row for row in records if row["title"].split(" · ")[0] == name.split(" · ")[0]]
        pin = review.digest(rec["text"].encode())
        notices[key] = dict(source=rec["url"], sha256=pin, supplemental=True)
        items.append(dict(group="browser", name=name, version="", evidence=pin, issues=["open"], origin=rec["url"]))
    wasm = b"\0".join(tag.encode() for tag in current.MARKERS.values())
    report = dict(release="R10.49.22", kits={"standard": {}, "google": {}}, components=items)
    monkeypatch.setattr(current, "REPORT_SHA256", review.digest(current.encode(report)))
    monkeypatch.setattr(current, "_current", lambda kits, report: ("target", wasm, notices))
    monkeypatch.setitem(review.upstream.lab.FILES, "pyodide.asm.wasm", review.digest(wasm))
    monkeypatch.setattr(review.upstream.lab, "_fetch", lambda _: pytest.fail("offline mode made a request"))
    return report, notices


def test_cpython_reference_record_keeps_version_blank_and_identifies_modified_files(cpython_report):
    report, _ = cpython_report
    record = review.python_source_evidence({}, report)
    assert not record["independent_binary_versions_confirmed"] and not record["production_approved"]
    assert not record["license_review_complete"] and record["report_sha256"] == current.REPORT_SHA256
    rows = record["rows"]
    assert len(rows) == 3 and all(r["copyright_match"] and r["review_required"] and not r["version"] for r in rows)
    assert {r["key"]: r["whole_file_match"] for r in rows} == {"blake2": False, "hacl": True, "karamel": False}
    assert record["hacl_reference_revision"] in record["sources"]["ref_karamel"]["url"]
    assert record["libb2_reference_revision"] in record["sources"]["ref_blake2"]["url"]


@pytest.mark.parametrize("field", ["report", "notice", "source", "wasm", "copyright"])
def test_cpython_source_evidence_rejects_changed_or_misassigned_inputs(cpython_report, monkeypatch, field):
    report, notices = cpython_report
    if field == "report":
        report["components"][0]["version"] = "3.12.7"
    elif field == "notice":
        notices["hacl"]["sha256"] = notices["karamel"]["sha256"]
    elif field == "source":
        notices["blake2"]["source"] = notices["hacl"]["source"]
    elif field == "wasm":
        monkeypatch.setitem(review.upstream.lab.FILES, "pyodide.asm.wasm", "0" * 64)
    else:
        monkeypatch.setitem(review._COPYRIGHT, "hacl", review._COPYRIGHT["blake2"])
    with pytest.raises(ValueError):
        review.python_source_evidence({}, report, refresh=True)


def test_fixed_source_refresh_requires_unchanged_content_and_pr_reference(monkeypatch):
    data = {"env": b"export PYVERSION ?= 3.12.7", "version": b'#define PY_VERSION              "3.12.7"',
            "refresh": f"expected_hacl_star_rev={review._HACL}\nHacl_Hash_SHA3.c\ninclude/krml/internal/target.h".encode()}
    for key in review._COPYRIGHT:
        comment = f"/* {key} */\n".encode()
        data[key] = data["ref_" + key] = comment
        monkeypatch.setitem(review._COPYRIGHT, key, review.digest(comment))
    for key, body in data.items():
        monkeypatch.setitem(review._SOURCES, key, (key, review.digest(body)))
    monkeypatch.setattr(review.upstream.lab, "_fetch", lambda url: data[url])
    pr = dict(merged=True, number=6286, merge_commit_sha=review._MERGE,
              body="https://github.com/BLAKE2/libb2/commit/" + review._LIBB2)
    data[review._PR] = json.dumps(pr).encode()
    review._refresh_sources()
    data[review._PR] = json.dumps(dict(pr, merged=False)).encode()
    with pytest.raises(ValueError, match="libb2"):
        review._refresh_sources()
    data["ref_hacl"] += b"drift"
    with pytest.raises(ValueError, match="ref_hacl"):
        review._refresh_sources()
