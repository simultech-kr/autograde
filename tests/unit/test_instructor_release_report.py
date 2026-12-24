"""Small in-memory inputs for the Mac review, without a Mac, classes or distribution media."""
from base64 import b64encode
from copy import deepcopy
from hashlib import sha256
import io
import json
import os
from pathlib import Path
import re
from zipfile import ZipFile

import pytest


@pytest.fixture
def tools(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2] / "scripts"))
    import build_instructor_release_review as writer
    import instructor_release_report as report
    return report, writer


def checked(blob):
    return sha256(blob).hexdigest()


def component(ref, name, digest):
    return {"name": name, "version": "1.0.0", "type": "library", "bom-ref": ref,
            "hashes": [{"alg": "SHA-256", "content": digest}]}


@pytest.fixture
def inputs(tools):
    report, _ = tools
    mac = report.mac
    payload = dict(release="R10.16", approved_for_production=False, version="10.16.0",
                   sha256=mac.SHA256, ide_version="0.5.36", members={
                       mac.RESOURCES + "Teacher.zip": {"sha256": mac.TEACHER},
                       mac.RESOURCES + "IDE.zip": {"sha256": mac.IDE},
                       mac.RESOURCES + "Lab.html": {"sha256": mac.LAB}})
    teacher = {"$schema": "http://cyclonedx.org/schema/bom-1.6.schema.json", "specVersion": "1.6",
               "metadata": {"component": component("teacher", "Teacher.zip", mac.TEACHER)},
               "components": [component("library:foo", "foo", "a" * 64)]}
    prior = {"rows": [dict(group="교수자", name="foo", status="원문 확인", label="MIT", version="1.0.0",
                           links=[["원문", "notices/foo.txt"]])]}
    # Packages installed in two places can share a name, version and manifest hash.
    packages = [component("package:" + path, "tool", "b" * 64) for path in ("first", "second")]
    packages[0]["properties"] = [{"name": "autograde:manifest", "value": "first/package.json"}]
    packages.append(component("runtime:python", "Python", "c" * 64))
    ide = dict(specVersion="1.6", metadata={"component": {"version": "1.143.0"}}, components=packages)
    catalog = {"rows": [dict(ref=p["bom-ref"], name=p["name"], version=p["version"], declared=["MIT"],
                             attention=["검토"] if n == 0 else [], kind="included", note="",
                             docs=[["원문", "notices/ide.txt"]]) for n, p in enumerate(packages)]}
    summary = dict(extension="0.5.36", license_review_complete=False, deployment_ready=False,
                   platforms={"macos-native": dict(archive_sha256=mac.IDE, sbom_path="verification/ide.json")},
                   catalog_path="verification/catalog.json", priority_path="verification/priority.txt",
                   orphans=[["추가 자료", "notices/extra.txt"]])
    evidence = {"verification/ide.json": report.encode(ide), "verification/catalog.json": report.encode(catalog),
                "verification/priority.txt": b"review", "notices/extra.txt": b"additional",
                "notices/foo.txt": b"teacher terms", "notices/ide.txt": b"IDE terms"}
    return payload, (prior, teacher), summary, evidence, []


def test_partial_assembly_keeps_both_manifests_and_namespace(tools, inputs):
    report, _ = tools
    original = deepcopy(inputs)
    summary, bom = report.combine(*inputs)
    assert inputs == original
    assert summary["groups"] == {"교수자": 1, "Mac 학생 IDE": 3}
    assert summary["notice_count"] == 3 and summary["priority_count"] == 2
    assert all(summary[field] is False for field in (
        "production_approved", "license_review_complete", "publisher_signed", "notarized"))
    root = bom["metadata"]["component"]
    assert root["bom-ref"] == "mac:class" and root["hashes"][0]["content"] == report.mac.SHA256
    props = {p["name"]: p["value"] for p in bom["metadata"]["properties"]}
    assert props["autograde:production-approved"] == props["autograde:license-review-complete"] == "false"
    assert bom["compositions"] == [{"aggregate": "incomplete"}]
    rows = {row["bom-ref"]: row for row in bom["components"]}
    assert len(rows) == len(bom["components"]) == summary["component_count"]
    assert rows["teacher"]["hashes"][0]["content"] == report.mac.TEACHER
    assert rows["mac:ide"]["hashes"][0]["content"] == report.mac.IDE
    assert rows["mac:file:" + report.mac.RESOURCES + "Lab.html"]["type"] == "file"
    assert not any("mac:file:" + report.mac.RESOURCES + name in rows for name in ("Teacher.zip", "IDE.zip"))
    assert rows["mac:ide:package:first"]["name"] == rows["mac:ide:package:second"]["name"] == "tool"
    assert rows["mac:ide:package:first"]["properties"] == [
        {"name": "autograde:manifest", "value": "first/package.json"},
        {"name": "autograde:hash-target", "value": "installed package manifest"}]
    assert rows["mac:ide:runtime:python"]["properties"][-1]["value"] == "python.wasm"


@pytest.mark.parametrize("fault", ["outer", "teacher", "app-teacher", "nested", "catalog", "platform", "duplicate",
                                   "ref", "version", "notice", "empty", "unlisted", "traversal", "authorized"])
def test_mixed_or_incomplete_release_cannot_be_combined(tools, inputs, fault):
    report, _ = tools
    payload, (_, teacher), summary, files, _ = inputs
    catalog = json.loads(files[summary["catalog_path"]])
    if fault == "outer":
        payload["sha256"] = "0" * 64
    elif fault == "teacher":
        teacher["metadata"]["component"]["hashes"][0]["content"] = "0" * 64
    elif fault == "app-teacher":
        payload["members"][report.mac.RESOURCES + "Teacher.zip"]["sha256"] = "0" * 64
    elif fault == "nested":
        payload["members"][report.mac.RESOURCES + "IDE.zip"]["sha256"] = "0" * 64
    elif fault == "catalog":
        catalog["rows"].pop()
    elif fault == "platform":
        summary["platforms"]["macos-native"]["archive_sha256"] = "0" * 64
    elif fault == "duplicate":
        teacher["components"][0]["bom-ref"] = "mac:ide:package:first"
    elif fault == "ref":
        catalog["rows"][1]["ref"] = catalog["rows"][0]["ref"]
    elif fault == "version":
        catalog["rows"][0]["version"] = "99"
    elif fault == "notice":
        del files["notices/extra.txt"]
    elif fault == "empty":
        files["notices/ide.txt"] = b" \n"
    elif fault == "unlisted":
        files["notices/other.txt"] = b"other"
    elif fault == "traversal":
        name = "notices/../extra.txt"
        summary["orphans"][0][1] = name
        files[name] = files.pop("notices/extra.txt")
    elif fault == "authorized":
        summary["deployment_ready"] = True
    files[summary["catalog_path"]] = report.encode(catalog)
    with pytest.raises(ValueError):
        report.combine(*inputs)


def test_csp_matches_inline_blocks_and_untrusted_text_remains_data(tools, inputs):
    report, writer = tools
    summary, _ = report.combine(*inputs)
    attack = "</script><script>bad()</script>&<img src=x>"
    summary["rows"][0]["name"] = attack
    summary["not_for_display"] = "sensitive fixture"
    page = writer.render(summary).decode()
    assert attack not in page and "bad()</script>" not in page and "sensitive fixture" not in page
    raw, = re.findall(r'<script type="application/json" id="data">(.*?)</script>', page, re.S)
    assert json.loads(raw)["rows"][0]["name"] == attack
    assert not set(raw) & set("<>&")
    policy, = re.findall(r'http-equiv="Content-Security-Policy" content="([^"]+)"', page)
    for name in ("default-src", "base-uri", "form-action"):
        assert f"{name} 'none'" in policy
    assert "unsafe-inline" not in policy and "unsafe-eval" not in policy
    for tag in ("style", "script"):
        block, = re.findall(rf"<{tag}>(.*?)</{tag}>", page, re.S)
        digest = b64encode(sha256(block.encode()).digest()).decode()
        assert f"{tag}-src 'sha256-{digest}'" in policy


@pytest.mark.parametrize("flag", ["production_approved", "license_review_complete", "publisher_signed", "notarized"])
def test_cannot_render_an_approved_or_signed_release(tools, inputs, flag):
    report, writer = tools
    summary, _ = report.combine(*inputs)
    with pytest.raises(ValueError):
        writer.render({**summary, flag: True})


def test_review_zip_is_reproducible_and_has_exact_sums(tools, inputs, tmp_path):
    report, writer = tools
    summary, bom = report.combine(*inputs)
    files = inputs[3]
    first, second = tmp_path / "checked.zip", tmp_path / "again.zip"
    digest = writer.write_review(first, summary, bom, files)
    assert digest == checked(first.read_bytes())
    assert writer.write_review(second, summary, bom, dict(reversed(files.items()))) == digest
    with ZipFile(first) as archive:
        for entry in archive.infolist():
            assert entry.external_attr >> 16 == 0o100600
            assert entry.filename.startswith(writer.ROOT + "/")
        contents = {name.removeprefix(writer.ROOT + "/"): archive.read(name) for name in archive.namelist()}
        assert len(contents) == len(archive.infolist())
    sums = contents.pop("SHA256SUMS")
    assert sums == "".join(f"{checked(data)}  {name}\n" for name, data in sorted(contents.items())).encode()
    assert contents == {**files, "report.json": report.encode(summary), "SBOM.cdx.json": report.encode(bom),
                        "REVIEW.html": writer.render(summary)}
    with pytest.raises(FileExistsError):
        writer.write_review(first, summary, bom, files)
    assert checked(first.read_bytes()) == digest


@pytest.mark.parametrize("files", [
    {"notices/../elsewhere.txt": b"x"}, {"notices/a/./b.txt": b"x"},
    {"verification//test.json": b"{}"}, {"notices/one.txt": b"a", "notices/ONE.txt": b"b"},
    {"verification/evil.js": b"x"}, {"notices/one.txt": b"x\0y"}, {"notices/x.txt": b""},
    {"../../escape.json": b"x"}, {f"notices/{i}.txt": b"x" for i in range(2001)},
], ids=["parent", "dot", "empty-segment", "case", "script", "nul", "empty", "root", "count"])
def test_bad_members_rejected_before_creating_zip(tools, inputs, files, tmp_path):
    report, writer = tools
    summary, bom = report.combine(*inputs)
    dest = tmp_path / "out.zip"
    with pytest.raises(ValueError):
        writer.write_review(dest, summary, bom, files)
    assert not dest.exists()


@pytest.mark.parametrize("contents", [b"too", b"tampered", b"original!"])
def test_copy_requires_exact_size_and_digest(tools, tmp_path, contents):
    _, writer = tools
    with pytest.raises(ValueError):
        writer._copy(io.BytesIO(contents), tmp_path / "staged", 8, checked(b"original"))


def test_copy_does_not_overwrite_and_read_is_bounded(tools, tmp_path, monkeypatch):
    report, writer = tools
    monkeypatch.setattr(writer, "MIB", 3)
    path = tmp_path.resolve() / "staged"
    data = b"many tiny chunks"
    writer._copy(io.BytesIO(data), path, len(data), checked(data))
    if os.name == "posix":
        assert path.stat().st_mode & 0o777 == 0o600
    with pytest.raises(FileExistsError):
        writer._copy(io.BytesIO(b"other"), path, 5, checked(b"other"))
    assert report.read_checked(path, checked(data), len(data)) == data
    with pytest.raises(ValueError):
        report.read_checked(path, checked(data), len(data) - 1)
    with pytest.raises(ValueError):
        report.read_checked(path, checked(b"different"), len(data))


@pytest.mark.parametrize("fault", ["ok", "old", "guide", "scores", "library", "identity", "privacy", "receipt"])
def test_only_accepted_cross_lesson_results_can_be_shown(tools, monkeypatch, tmp_path, fault):
    report, _ = tools
    generic = dict(synthetic=fault != "privacy", approved_for_production=False,
                   cdhash="wrong" if fault == "identity" else report.APP_CODE)
    live = dict(generic, supervised_seat=True, topics={})
    library = dict(generic, courses=3, draft_and_starter_restored=True, private_new_ids=True,
                   browser_finish=True, blocked_on_storage_failure=True, retry_persisted=fault != "library",
                   temporary_home_removed=True)
    offline = dict(guide=fault != "guide", offline=True, ok=True, lessons={})
    for slug, score in (("01-studio", 80), ("02-signal", 60), ("03-route", 60), ("04-votes", 40)):
        live["topics"][slug.split("-")[1]] = dict(
            started=True, closed=True, claim_hidden=True, reopened=True, partial=score, revised=100)
        offline["lessons"][slug] = dict(title=slug, student_public_with_demo="2/2", demo="2/3",
                                       starter_restored=True)
    if fault == "old":
        live["topics"]["signal"]["revised"] = 60
    if fault == "scores":
        live["topics"]["studio"]["partial"] = 40
    folder = tmp_path.resolve()
    files = {key + ".json": report.encode(item)
             for key, item in (("live", live), ("library", library), ("offline", offline))}
    for filename, content in files.items():
        (folder / filename).write_bytes(content)
    monkeypatch.setattr(report, "TESTS", {name: checked(raw) for name, raw in files.items()})
    if fault == "receipt":
        (folder / "offline.json").write_bytes(files["offline.json"] + b" ")
    if fault != "ok":
        with pytest.raises(ValueError):
            report.checked_tests(folder)
        return
    scores, evidence = report.checked_tests(folder)
    assert [(row["first"], row["revised"]) for row in scores] == [(80, 100), (60, 100), (60, 100), (40, 100)]
    assert evidence == {"verification/" + name: raw for name, raw in files.items()}


@pytest.mark.parametrize("fault", ["ok", "wrong-root", "hash", "lab", "teacher", "student", "cdx"])
def test_prior_handoff_is_bound_to_the_teacher_and_handouts(tools, monkeypatch, tmp_path, fault):
    report, _ = tools
    mac = report.mac
    sources = {"Autograde-Python-Class.zip": mac.TEACHER, "Autograde-Python-Lab.zip": "d" * 64}
    sources.update({f"Autograde-Python-{key}.zip": pin for key, pin in mac.STUDENT.items()})
    if fault == "student":
        sources["Autograde-Python-02-signal.zip"] = "0" * 64
    if fault == "teacher":
        sources["Autograde-Python-Class.zip"] = "0" * 64
    previous = dict(release="R10.12", browser=dict(page_sha256="0" * 64 if fault == "lab" else mac.LAB),
                    artifacts=[dict(name=k, sha256=v) for k, v in sources.items()])
    # The teacher projector has its own tests. Supply its synthetic output here.
    cdx = {"bomFormat": "CycloneDX", "specVersion": "1.6"}
    monkeypatch.setattr(report, "cyclonedx", lambda _prior, _files: cdx)
    files = {"notices/example.txt": b"sample", "REVIEW.html": b"<p>old manifest</p>",
             "report.json": report.encode(previous), "SBOM.cdx.json": report.encode({} if fault == "cdx" else cdx)}
    files["SHA256SUMS"] = "".join(f"{checked(raw)}  {name}\n" for name, raw in sorted(files.items())).encode()
    if fault == "hash":
        files["notices/example.txt"] = b"changed"
    path = tmp_path.resolve() / "archive.zip"
    with ZipFile(path, "w") as archive:
        for name, raw in files.items():
            archive.writestr("Autograde-Python-Class-Review-R10.12/" + name, raw)
        if fault == "wrong-root":
            archive.writestr("outside/file", b"other")
    monkeypatch.setattr(report, "CLASS_REVIEW", checked(path.read_bytes()))
    if fault != "ok":
        with pytest.raises(ValueError):
            report.classroom(path)
    else:
        assert report.classroom(path) == (previous, cdx, {"notices/example.txt": b"sample"})
