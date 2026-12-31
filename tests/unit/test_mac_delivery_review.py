"""Exercise the receiving archive with tiny, inert substitutes for the pinned Mac builds."""
from base64 import b64encode
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import sys
from types import SimpleNamespace
from zipfile import ZipFile, ZipInfo

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import build_mac_delivery_review as review
finally:
    sys.path.pop(0)


runtime, demo, lab = review.classroom, review.demo, review.lab
notices = runtime.notices
encode = runtime.encoded


def pin(data):
    return sha256(data).hexdigest()


def packed(files):
    stream = BytesIO()
    with ZipFile(stream, "w") as archive:
        for name, body in files.items():
            archive.writestr(ZipInfo(name), body)
    return stream.getvalue()


def index(files):
    return {name: [pin(data), False] for name, data in files.items()}


def component(i, source, **evidence):
    return dict(catalog_row=i, source=source, name=f"module{i}", version=None, action="check",
                reasons=["pending"], evidence=dict(summary="review </script> here", **evidence))


@pytest.fixture
def sample(tmp_path, monkeypatch):
    root = tmp_path.resolve() / "inputs"
    root.mkdir()
    text = [dict(title=f"notice-{i}", text=f"Copyright {i}") for i in range(9)]
    rows = [dict(group="lab", name=n["title"], notices=[f"lab/{i}.txt"]) for i, n in enumerate(text)]
    payload = dict(worker="worker", bridge="bridge", version="3", pyodide="0.27.7", assets={}, notices=text)
    lesson = b'<script id="lab-data">' + encode(payload) + b"</script>"
    inner = packed({lab.HTML: lesson.replace(b'lab-data', b'data')})
    monkeypatch.setattr(lab, "LAB_PIN", pin(inner))
    # The byte slicing of the production-sized worker is tested in test_mac_trial_lab_evidence.
    monkeypatch.setattr(lab, "_embedded", lambda data: pin(encode(data)))
    scope = {"runtime": "small"}
    compact = {lab.LAB: inner, notices.PAGE: b"notices", notices.CATALOG: encode({"components": rows}),
               notices.SBOM: b'{"serialNumber":"example"}', runtime.SCOPE: encode(scope)}
    compact.update({f"notices/lab/{i}.txt": n["text"].encode() for i, n in enumerate(text)})
    records = [component(i, lab.LAB + "!/" + lab.HTML, lab_sha256=pin(inner)) for i in range(3)]
    for i in range(3, 9):
        source = runtime.MODULES + f"part-{i}/entry.js"
        data = f"part {i}".encode()
        records.append(component(i, source, assembly={"files": {"entry.js": pin(data)}}))
        if i == 3:
            compact[source] = data
        elif i == 4:
            compact[runtime.WEB + "renamed.js"] = data
        else:
            compact[f"notices/copy-{i}"] = data  # Outside the shipped web tree.
    compact_data = packed(compact)
    monkeypatch.setattr(runtime, "CLASSROOM", pin(compact_data))
    original = root / "original.pyz"
    original.write_bytes(packed({"old.js": b"old"}))
    monkeypatch.setattr(runtime, "ORIGINAL", pin(original.read_bytes()))
    selected = index(compact)

    def plan(path):
        assert path == original
        return path.read_bytes(), selected, scope, b"template"

    # The runtime verifier and byte overlap scan have their own fixture suites.
    monkeypatch.setattr(runtime, "parent_plan", plan)
    monkeypatch.setattr(runtime, "_verified", lambda z: index({k: z.read(k) for k in z.namelist()}))
    monkeypatch.setattr(review.mac_delivery_overlap, "inspect", lambda old, new: {"runtime_observed": False})
    setup = {review.RESOURCES + "Trial.pyz": compact_data,
             review.RESOURCES + "Trial.sha256": pin(compact_data).encode()}
    pages = {k: k.encode() for k in demo.PAGES}
    pages["lesson.html"] = lesson
    parts = {demo.SETUP: packed(setup), demo.WORKSHOP: packed(pages),
             "START.html": b"guide", "evidence/results.png": b"screenshot"}
    assert parts.keys() == demo.PINS.keys()
    monkeypatch.setattr(demo, "PINS", {k: pin(v) for k, v in parts.items()})
    delivery = {**parts, **{"workshop/" + k: v for k, v in pages.items()}}
    professor = root / review.PROFESSOR
    professor.write_bytes(packed(delivery))
    monkeypatch.setattr(review, "PROFESSOR_PIN", pin(professor.read_bytes()))
    evidence = root / "evidence"
    files = {name: b"verified-" + name.encode() for name in review.PINS}
    files[review.VERIFY] = encode(dict(release=review.VERSION, pyz_sha256=runtime.ORIGINAL, review_verified=True,
        production_approved=False, license_review_complete=False, original=dict(review_items=11),
        supplement=dict(additional_versions=2)))
    files[review.LINEAGE + "/evidence.json"] = encode(dict(release=review.VERSION, items=records,
        original_catalog_sha256=pin(compact[notices.CATALOG]), original_sbom_sha256=pin(compact[notices.SBOM])))
    for name, data in files.items():
        path = evidence / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    monkeypatch.setattr(review, "PINS", {k: pin(v) for k, v in files.items()})
    return SimpleNamespace(root=root, args=(professor, original, evidence), files=files, compact=compact,
                           selected=selected, records=records, delivery=delivery, setup=setup, pages=pages)


@pytest.fixture
def audited(sample, monkeypatch):
    report, docs = review.audit(*sample.args)
    monkeypatch.setattr(review, "REPORT_PIN", pin(encode(report)))
    return report, docs


def test_report_follows_compact_bytes_and_retains_only_reviewed_files(sample):
    professor, _, evidence = sample.args
    (evidence / ".private").write_bytes(b"student-record")
    (evidence / review.LINEAGE / "debug.json").write_bytes(b"secret")
    report, docs = review.audit(*sample.args)
    assert docs == {**sample.files, **{k: sample.compact[k] for k in (
        notices.PAGE, notices.CATALOG, notices.SBOM, runtime.SCOPE)}}
    assert [f["sha256"] for f in report["files"]] == [pin(x) for x in (
        professor.read_bytes(), sample.delivery[demo.SETUP], sample.delivery[demo.WORKSHOP])]
    assert report["evaluation_only"] and not report["publisher_verified"]
    assert not report["license_review_complete"] and not report["production_approved"]
    assert report["before"] - report["additional"] == 9
    assert report["installed_files"] == len(sample.selected) and len(report["lab"]["notices"]) == 9
    assert report["evidence"] == {k: pin(v) for k, v in docs.items()}
    assert [i["presence"] for i in report["items"]] == ["shared_lab"] * 3 + ["direct", "relocated"] + ["unmatched"] * 4
    assert report["items"][4]["files"]["entry.js"]["matches"] == ["renamed.js"]
    assert all(i["review_required"] for i in report["items"])


@pytest.mark.parametrize("case", ["professor", "evidence", "folder", "root", "parent", "empty", "oversize"])
def test_untrusted_inputs_do_not_participate(sample, case):
    professor, _, evidence = sample.args
    if case in {"empty", "oversize"}:
        data = b"" if case == "empty" else b"1234"
        professor.write_bytes(data)
        with pytest.raises(ValueError):
            review.read_verified(professor, pin(data), 3)
        return
    path = {"professor": professor, "evidence": evidence / review.VERIFY, "folder": evidence / review.LINEAGE,
            "root": evidence, "parent": sample.root}[case]
    moved = path.with_name(path.name + "-moved")
    path.rename(moved)
    path.symlink_to(moved, target_is_directory=moved.is_dir())
    with pytest.raises(ValueError):
        review.audit(*sample.args)


@pytest.mark.parametrize("case", ["pin", "part", "extra", "missing", "lesson", "inner", "checksum"])
def test_professor_archive_is_checked_at_each_layer(sample, case, monkeypatch):
    professor = sample.args[0]
    body = sample.delivery
    if case == "part":
        body["START.html"] += b"!"
    elif case == "extra":
        body[".private"] = b"secret"
    elif case == "missing":
        del body["workshop/lesson.html"]
    elif case == "lesson":
        body["workshop/lesson.html"] += b"!"
    elif case in {"inner", "checksum"}:
        key = demo.WORKSHOP if case == "inner" else demo.SETUP
        body[key] = packed({**sample.pages, ".private": b"secret"} if case == "inner" else {
            **sample.setup, review.RESOURCES + "Trial.sha256": b"0" * 64})
        monkeypatch.setitem(demo.PINS, key, pin(body[key]))
    professor.write_bytes(packed(body) + (b"!" if case == "pin" else b""))
    if case != "pin":
        monkeypatch.setattr(review, "PROFESSOR_PIN", pin(professor.read_bytes()))
    with pytest.raises(ValueError):
        review.delivery(professor)


@pytest.mark.parametrize("case", ["worker", "duplicate", "text", "missing", "lab"])
def test_both_labs_and_each_notice_must_agree(sample, case):
    files, lesson = sample.compact, sample.pages["lesson.html"]
    catalog = json.loads(files[notices.CATALOG])
    if case == "worker":
        lesson = lesson.replace(b'"worker":"worker"', b'"worker":"other"')
    elif case == "duplicate":
        lesson += lesson
    elif case == "text":
        files["notices/lab/8.txt"] += b"!"
    elif case == "missing":
        catalog["components"].pop()
    else:
        files[lab.LAB] += b"!"
    with ZipFile(BytesIO(packed(files))) as z, pytest.raises(ValueError):
        review.lab_review(z, lesson, catalog)


@pytest.mark.parametrize("case", ["altered", "selection", "sbom", "catalog", "approved", "release", "count"])
def test_audit_rejects_changed_or_inconsistent_evidence(sample, case, monkeypatch):
    evidence = sample.args[2]
    if case == "selection":
        sample.selected[".extra"] = [pin(b"private"), False]
    elif case == "altered":
        (evidence / review.VERIFY).write_bytes(b"newer")
    else:
        name = review.LINEAGE + "/evidence.json" if case in {"sbom", "catalog"} else review.VERIFY
        doc = json.loads(sample.files[name])
        if case in {"sbom", "catalog"}:
            doc[f"original_{case}_sha256"] = "0" * 64
        elif case == "count":
            doc["original"]["review_items"] += 1
        elif case == "approved":
            doc["production_approved"] = True
        else:
            doc["release"] = "10.49.0"
        (evidence / name).write_bytes(encode(doc))
        monkeypatch.setitem(review.PINS, name, pin(encode(doc)))
    with pytest.raises(ValueError):
        review.audit(*sample.args)


@pytest.mark.parametrize("case", ["changed", "extra", "empty", "foreign", "wrong-lab"])
def test_no_unverified_component_is_classified(sample, case):
    entries = sample.records
    source = entries[3]["source"]
    if case == "changed":
        sample.selected[source][0] = pin(b"changed")
    elif case == "extra":
        sample.selected[source + ".map"] = [pin(b"unknown"), False]
    elif case == "empty":
        entries[3]["evidence"]["assembly"]["files"]["entry.js"] = pin(b"")
    elif case == "foreign":
        entries[3]["source"] = "other/entry.js"
    else:
        entries[0]["evidence"]["lab_sha256"] = pin(b"other lab")
    with pytest.raises(ValueError):
        review.actual_paths(entries, sample.selected)


def test_new_private_zip_reproduces_only_the_verified_documents_and_pins_inline_content(sample, audited):
    report, docs = audited
    out = sample.root / "review.zip"
    digest = review.bundle(out, report, docs)
    assert pin(out.read_bytes()) == digest == review.bundle(sample.root / "second.zip", report, docs)
    assert out.stat().st_mode & 0o777 == 0o600
    with ZipFile(out) as z:
        assert z.namelist() == sorted([*docs, "START.html", "delivery.json"])
        assert all(info.external_attr >> 16 == 0o100600 for info in z.infolist())
        assert all(z.read(name) == data for name, data in docs.items())
        assert json.loads(z.read("delivery.json")) == report
        page = z.read("START.html").decode()
    assert "review </script> here" not in page and r"review \u003c/script> here" in page
    for tag in ("script", "style"):
        raw = page.split(f"<{tag}>")[1].split(f"</{tag}>")[0]
        assert f"'sha256-{b64encode(sha256(raw.encode()).digest()).decode()}'" in page


@pytest.mark.parametrize("case", ["extra", "changed", "removed", "forged", "production_approved",
                                  "license_review_complete", "publisher_verified", "evaluation_only"])
def test_bundle_rechecks_integrity_and_approval_before_writing(sample, audited, case, monkeypatch):
    report, docs = audited
    if case == "extra":
        docs[".local-credentials"] = b"private"
    elif case == "changed":
        docs[notices.SBOM] += b"!"
    elif case == "removed":
        del docs[review.VERIFY]
    elif case == "forged":
        docs[review.VERIFY] = b"replaced"
        report["evidence"][review.VERIFY] = pin(docs[review.VERIFY])
    else:
        report[case] = not report[case]
        monkeypatch.setattr(review, "REPORT_PIN", pin(encode(report)))
    target = sample.root / "review.zip"
    with pytest.raises(ValueError):
        review.bundle(target, report, docs)
    assert not target.exists()


@pytest.mark.parametrize("case", ["existing", "suffix", "missing-parent", "symlink", "linked-parent"])
def test_only_a_fresh_zip_in_a_real_directory_can_be_created(sample, audited, case):
    target = sample.root / "new.zip"
    if case == "existing":
        target.write_bytes(b"old review")
    elif case == "suffix":
        target = target.with_suffix(".html")
    elif case == "missing-parent":
        target = sample.root / "missing" / target.name
    elif case == "symlink":
        target.symlink_to(sample.root / "missing")
    else:
        link = sample.root / "alias"
        link.symlink_to(sample.root, target_is_directory=True)
        target = link / "redirected.zip"
    with pytest.raises(ValueError):
        review.bundle(target, *audited)
    if case == "existing":
        assert target.read_bytes() == b"old review"
    else:
        assert not target.exists()


def test_corrupt_staging_zip_never_appears_under_requested_name(sample, audited, monkeypatch):
    before = set(sample.root.iterdir())
    write = ZipFile.writestr

    def faulty_write(z, member, data, **kwargs):
        if member.filename == "delivery.json":
            data += b"!"
        return write(z, member, data, **kwargs)

    monkeypatch.setattr(ZipFile, "writestr", faulty_write)
    with pytest.raises(ValueError):
        review.bundle(sample.root / "new.zip", *audited)
    assert set(sample.root.iterdir()) == before


def test_existing_export_created_during_write_is_preserved(sample, audited, monkeypatch):
    target = sample.root / "review.zip"
    before = set(sample.root.iterdir())
    publish = review.os.link

    def concurrent_save(source, destination):
        target.write_bytes(b"another export")
        publish(source, destination)

    monkeypatch.setattr(review.os, "link", concurrent_save)
    with pytest.raises(FileExistsError):
        review.bundle(target, *audited)
    assert target.read_bytes() == b"another export"
    assert set(sample.root.iterdir()) == before | {target}
