"""Classroom evidence must describe the same releases, platforms and actual files."""
from io import BytesIO
import json
import os
from zipfile import ZipFile

import pytest

from scripts import build_distribution_review as review
from scripts.institution_inventory import checksums, encode
from scripts.institution_packages import digest


def packed(files):
    data = BytesIO()
    with ZipFile(data, "w") as z:
        for name, value in files.items():
            z.writestr(name, value)
    return data.getvalue()


def test_review_rejects_forged_checksums_and_duplicate_members():
    files = {"item": b"original"}
    files["SHA256SUMS"] = checksums(files)
    assert review._original(packed(files)) == files
    with pytest.raises(ValueError, match="지문"):
        review._original(packed(dict(files, item=b"changed")))
    duplicate = BytesIO(packed(files))
    with ZipFile(duplicate, "a") as z, pytest.warns(UserWarning, match="Duplicate name"):
        z.writestr("item", b"original")
    with pytest.raises(ValueError, match="중복"):
        review._original(duplicate.getvalue())


@pytest.mark.parametrize("change", ["valid", "edition", "chip", "reference", "hidden-duplicate", "extra"])
def test_selection_keeps_edition_and_architecture_bound(change):
    platforms = {"ubuntu-amd64": "amd64", "macos-arm64": "arm64"}
    env = {f"{edition}/{platform}": dict(kit_sha256=pin, reference_count=1, reference_components=["one"])
           for edition, pin in review.server.SERVERS.items() for platform in platforms}
    graders = {arch: dict(name=review.grader_name(arch)) for arch in platforms.values()}
    row = env["standard/ubuntu-amd64"]
    if change == "edition":
        row["kit_sha256"] = review.server.SERVERS["google"]
    elif change == "chip":
        graders["amd64"] = graders["arm64"]
    elif change == "reference":
        row.update(reference_count=2, reference_components=["one", "one"])
    elif change == "hidden-duplicate":
        row["reference_components"].append("one")
    elif change == "extra":
        env["standard/windows"] = row
    else:
        result = review.selected(env, graders)
        assert len(result) == 4
        for key, details in result.items():
            edition, platform = key.split("/")
            assert details["arch"] == platforms[platform] and details["server"] == edition + ".tar.gz"
            assert "reference_components" not in details and "reference_components" in env[key]
        return
    with pytest.raises(ValueError):
        review.selected(env, graders)


@pytest.mark.parametrize("cpu", ["x64", "arm", "../amd64"])
def test_no_unrecognised_grader(cpu):
    with pytest.raises(ValueError, match="CPU"):
        review.grader_name(cpu)
    with pytest.raises(ValueError, match="두 채점기"):
        review.grade_inventory({"amd64": None, cpu: None}, None)


@pytest.mark.skipif(os.name != "posix", reason="The offline release desk uses POSIX file checks")
@pytest.mark.parametrize("change", [
    "valid", "tamper", "cpu", "os", "manifest_sha256", "archive_sha256", "production_approved",
    "license_review_complete", "missing_notices", "notice", "group",
])
def test_grader_inventory_checks_both_images_and_does_not_grant_approval(tmp_path, monkeypatch, change):
    root = tmp_path.resolve()
    pip = root / "pip.zip"
    pip.write_bytes(packed({"review.json": encode({"test": True})}))
    monkeypatch.setattr(review.images.pip, "PIN", digest(pip.read_bytes()))
    paths, pins = {}, {}
    for arch in review.ARCHES:
        manifest, tar = review.images.vendor.IMAGES[arch]
        facts = dict(arch=arch, os="linux", manifest_sha256=manifest, archive_sha256=tar,
                     python_version="3.12", pip_version="1", missing_notices=[], production_approved=False,
                     license_review_complete=False, debian_packages=list(range(105)), pip_vendored=list(range(18)))
        if arch == "arm64":
            if change == "cpu":
                facts["arch"] = "amd64"
            elif change in ("production_approved", "license_review_complete", "missing_notices"):
                facts[change] = True
            elif change in ("os", "manifest_sha256", "archive_sha256"):
                facts[change] = "other"
        path = paths[arch] = root / review.grader_name(arch)
        path.write_bytes(packed({"inventory.json": encode(facts)}))
        pins[path.name] = digest(path.read_bytes())
    monkeypatch.setattr(review.images.vendor, "GRADERS", pins)
    if change == "tamper":
        paths["arm64"].write_bytes(paths["amd64"].read_bytes())

    def collect(raw, arch, *, vendor_archive):
        assert vendor_archive == pip and digest(raw) == pins[paths[arch].name]
        groups = {"grader-os": 105, "grader-runtime": 1, "grader-python": 2, "grader-vendor": 18}
        rows = [dict(group=group, name=f"{group}-{i}", version="1", notices=["license"], evidence=digest(raw))
                for group, count in groups.items() for i in range(count)]
        if arch == "arm64" and change == "notice":
            rows[-1]["notices"] = []
        if arch == "arm64" and change == "group":
            rows.pop()
        return rows, {"license": b"fixture notice"}

    monkeypatch.setattr(review.images, "collect", collect)
    if change != "valid":
        with pytest.raises(ValueError):
            review.grade_inventory(paths, pip)
        return
    outputs, components, files = review.grade_inventory(paths, pip)
    assert len(components) == 252
    assert all(outputs[k]["components"] == 126 for k in paths)
    report = json.loads(files["grader/report.json"])
    for flag in ("production_approved", "license_review_complete", "full_sbom", "live_host_inspected"):
        assert report[flag] is False
    assert json.loads(files["grader/software.cdx.json"])["compositions"] == [{"aggregate": "incomplete"}]
    originals = {k.removeprefix("grader/"): v for k, v in files.items()}
    listing = originals.pop("SHA256SUMS")
    assert listing == checksums(originals)


@pytest.mark.skipif(os.name != "posix", reason="The offline release desk uses POSIX file checks")
@pytest.mark.parametrize("change", ["valid", "nested", "reference", "server", "approval", "editor", "page"])
def test_cross_check_handoffs_even_when_each_input_is_individually_pinned(tmp_path, monkeypatch, change):
    root = tmp_path.resolve()
    catalog = review.CATALOG
    student = packed({"lab.html": b"page"})
    teacher = packed({"lab/bicycle-120/student/" + review.intake.STUDENT:
                      student if change != "nested" else packed({"lab.html": b"stale"})})
    packages = {}
    for name, (role, subdir, *_) in catalog.packages.items():
        raw = {"instructor": teacher, "student": student, "institution": b"operations"}[role]
        (root / subdir).mkdir(exist_ok=True)
        (root / subdir / name).write_bytes(raw)
        packages[name] = role, subdir, len(raw), digest(raw)
    monkeypatch.setattr(review, "CATALOG", catalog._replace(packages=packages))
    kits = {"standard": b"standard", "google": b"google"}
    monkeypatch.setattr(review.server, "SERVERS", {k: digest(v) for k, v in kits.items()})
    meta = {k: dict(archive_sha256=digest(v)) for k, v in kits.items()}
    if change == "server":
        meta["google"] = meta["standard"]
    report = dict(release=review.server.RELEASE, production_approved=change == "approval",
                  license_review_complete=False, kits=meta)
    originals = {"report.json": encode(report), "scope.json": encode({"environments": {}}),
                 "browser-sources.json": encode({"professor": {}}), "ref": b"original"}
    originals["SHA256SUMS"] = checksums(originals)
    archive, proof = root / "archive.zip", root / "proof.json"
    archive.write_bytes(packed(originals))
    monkeypatch.setattr(review, "SERVER_REVIEW", digest(archive.read_bytes()))
    refs = {"ref": b"other" if change == "reference" else b"original"}
    monkeypatch.setattr(review.server, "read_kit", lambda path: (None, kits, refs, None))
    page = dict(location="student.zip!/lab.html", page_sha256=digest(b"other" if change == "page" else b"page"))
    demo = dict(sha256=digest(teacher), pages=[page])
    monkeypatch.setattr(review.browser, "demo_inventory", lambda *a, **k: (None, demo))
    proof.write_bytes(encode({"scope": "fixture", "professor": {review.RELEASE: {} if change == "editor" else demo}}))
    monkeypatch.setattr(review, "BROWSER_PROOF", digest(proof.read_bytes()))
    if change == "valid":
        result, _, evidence = review.handoffs(root, archive, proof)
        assert result["instructor"]["sha256"] == digest(teacher)
        assert result["institution"]["release"] == review.server.RELEASE
        assert evidence["browser-sources.json"] == proof.read_bytes()
        assert evidence["server/SHA256SUMS"] == originals["SHA256SUMS"]
        return
    with pytest.raises(ValueError):
        review.handoffs(root, archive, proof)


def _images():
    return {arch: {"manifest_sha256": review.images.vendor.IMAGES[arch][0]} for arch in review.ARCHES}


def test_both_children_must_match_the_exercise_record():
    graders = _images()
    record = json.loads(review.exercise_record(graders))
    assert record["simulated_scores"] and not record["official_submissions"]
    assert record["results"]["amd64"]["native_cpu"] is False
    graders["arm64"] = graders["amd64"]
    with pytest.raises(ValueError, match="채점기 CPU"):
        review.exercise_record(graders)


@pytest.mark.parametrize("field", ["production_approved", "seat_handoff_tested", "official_submissions",
                                   "simulated_scores", "procedure", "score", "native", "run_count"])
def test_mistakenly_repinned_evidence_cannot_change_exercise_scope(tmp_path, monkeypatch, field):
    root = tmp_path.resolve()
    record = json.loads(review.exercise_record(_images()))
    emulated = record["results"]["amd64"]
    if field == "procedure":
        record["procedure_sha256"] = "0" * 64
    elif field == "score":
        emulated["scores"]["addition"][0] = 100
    elif field == "native":
        emulated["native_cpu"] = True
    elif field == "run_count":
        emulated["runs"] = 24
    else:
        record[field] = not record[field]
    raw = encode(record)
    (root / "dual-cpu.json").write_bytes(raw)
    monkeypatch.setattr(review, "WEB_INPUTS", root)
    monkeypatch.setattr(review, "EXERCISE_PROOF", digest(raw))
    with pytest.raises(ValueError):
        review.exercise_record(_images())


@pytest.mark.parametrize("change", ["none", "font", "unistore", "parent", "count", "approval"])
def test_web_sources_are_bound_to_the_embedded_bundles_and_transfers(monkeypatch, change):
    from scripts import receipt_registry_evidence as registry
    font = json.loads((review.WEB_INPUTS / "font.json").read_bytes())
    store = json.loads((review.WEB_INPUTS / "unistore.json").read_bytes())["binding"]
    bad = "0" * 64
    files = {
        "server/web/font-build.json": encode({"compiled_files": {
            "dist/fontkit/index.js": bad if change == "font" else font["compiled_sha256"]}}),
        "server/web/unistore.json": encode({
            "compiled_files": {"unistore.js": bad if change == "unistore" else store["bundle_sha256"]},
            "parent_sha256": bad if change == "parent" else store["next_tarball_sha256"]}),
    }
    monkeypatch.setattr(registry, "verify", lambda *_: dict(packages=71, production_approved=change == "approval",
                                                           license_review_complete=False))
    monkeypatch.setattr(registry, "verify_materials", lambda *_: 271 if change == "count" else 272)
    args = (files, None, review.WEB_INPUTS, None, None)
    if change == "none":
        assert review.web_sources(*args)["verified_tarball_copies"] == 272
        assert digest(files["web/registry.json"]) == registry.EVIDENCE
    else:
        with pytest.raises(ValueError):
            review.web_sources(*args)
