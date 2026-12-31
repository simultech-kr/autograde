"""The cohort appendix must have its own targets and installation fingerprints."""
from io import BytesIO
import json
from pathlib import Path
import subprocess
import sys
from zipfile import ZipFile

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import build_cohort_comparison as build, school_comparison
finally:
    sys.path.pop(0)


@pytest.fixture
def inputs(tmp_path, monkeypatch):
    folder = tmp_path.resolve()
    for edition in ("standard", "google"):
        data = edition.encode()
        (folder / (edition + ".tar.gz")).write_bytes(data)
        monkeypatch.setitem(build.COHORT, edition, build.digest(data))
    return folder


def test_wrong_kit_does_not_emit_a_comparator(inputs):
    (inputs / "standard.tar.gz").write_bytes(b"google")
    target = inputs / "tool.pyz"
    with pytest.raises(ValueError, match="standard"):
        build.build(inputs, inputs, inputs, target)
    assert not target.exists()


def wheel(items):
    archive = BytesIO()
    with ZipFile(archive, "w") as z:
        for key, value in items.items():
            z.writestr(key, value)
    return archive.getvalue()


@pytest.mark.parametrize("change", ["locks", "lab", "vendor", "unexpected", "new_file", "unmatched", None])
def test_reuse_requires_identical_supplier_inputs_and_reviewed_internal_delta(change, monkeypatch):
    code = {k: b"new" for k in build.CHANGED}
    original = {k: b"old" for k in build.CHANGED}
    code["unchanged"] = original["unchanged"] = b"constant"
    if change == "new_file":
        code["unreviewed"] = b"new"
    if change == "unexpected":
        code["unchanged"] = b"modified"
    table = {"src/" + k: ["source", len(v), build.digest(v)] for k, v in code.items()}
    table[build.LAB] = "other" if change == "lab" else "lab"
    if change == "unmatched":
        table["src/" + sorted(build.CHANGED)[0]][2] = "wrong"
    current = {build.LAB: "lab"}, wheel(original), "vendor"
    candidate = table, wheel(code), "different" if change == "vendor" else "vendor"
    monkeypatch.setattr(build.core.opening, "_locks", lambda raw, _: raw if change == "locks" else "same")
    monkeypatch.setattr(build.core, "source_files", lambda raw: current if raw == "prior" else candidate)
    if change:
        with pytest.raises(ValueError):
            build.changed_modules("standard", "prior", "candidate")
    else:
        digest, modules = build.changed_modules("standard", "prior", "candidate")
        assert digest == build.digest(candidate[1])
        assert len(modules) == 11 and set(modules) == build.CHANGED


@pytest.mark.parametrize("bulk", (False, True))
def test_all_four_scopes_have_fresh_pending_rows_and_no_approval(inputs, monkeypatch, bulk):
    scopes = [edition + "/" + target for edition in build.COHORT for target in build.TARGETS]
    old = [dict(name="school-autograde" if i == 0 else f"item{i}", group="server" if i == 0 else "browser",
                evidence=build.digest(str(i).encode()), version="0.1.0", origin="fixture", issues=["review"],
                targets=[s for s in scopes if i < 28 or (i < 32) == s.endswith("arm64")],
                note="OLD-VERDICT", status="approved") for i in range(36)]
    old_index = dict(components=old, production_approved=True, license_review_complete=True)
    previous = {e: b"old" for e in build.COHORT}
    monkeypatch.setattr(build.core.evidence, "_read_pair", lambda *a, **kw: (old_index, previous, None))
    options = {}
    if bulk:
        old_index.update(release=build.VERSION, kits=build.COHORT)
        previous_list = inputs / build.INDEX
        previous_list.write_bytes(build.encode(old_index))
        monkeypatch.setattr(build, "COHORT_INDEX_PIN", build.digest(previous_list.read_bytes()))
        monkeypatch.setattr(build, "BULK", build.COHORT)
        options["bulk_index"] = previous_list
    names = build.BULK_ADDED | build.BULK_CHANGED if bulk else build.CHANGED
    modules = {k: build.digest(k.encode()) for k in sorted(names)}
    digest = build.digest(b"new")
    monkeypatch.setattr(build, "changed_modules", lambda *args, **kwargs: (digest, modules))

    def dependencies(raw, edition, target, folder):
        assert folder == inputs / edition / (target + ".zip")
        tables = {build.SOURCE: {build.LAB: ["browser", 1, build.digest(raw)]}, build.WEB: {},
                  build.PYTHON: {"school_autograde.dist-info/METADATA": ["school-autograde", 1, digest]}}
        return dict(roots=tables, bins={}, kit=build.digest(raw), transfer=build.digest(target.encode()))

    monkeypatch.setattr(build.core, "dependencies", dependencies)
    output = inputs / "tool.pyz"
    pin = build.build(inputs, inputs, inputs, output, **options)
    assert pin == build.build(inputs, inputs, inputs, output, check=True, **options)
    version = "R10.49.25" if bulk else "R10.49.24"
    with ZipFile(output) as z:
        data = z.read(build.INDEX)
        index = json.loads(data)
        assert b"OLD-VERDICT" not in data and old[0]["evidence"].encode() not in data
        assert index["release"] == version
        assert index["target_list_source"]["release"] == ("R10.49.24" if bulk else "R10.49.23")
        if bulk:
            assert index["target_list_source"]["sha256"] == build.COHORT_INDEX_PIN
        assert index["signed"] is index["production_approved"] is index["license_review_complete"] is False
        assert index["server_wheel_sha256"] == digest and index["changed_server_modules"] == modules
    assert old[0]["status"] == "approved"
    for scope in scopes:
        ref = school_comparison.reference(output, *scope.split("/"))
        assert ref["release"] == version and ref["report_sha256"] == build.digest(data)
        assert len(ref["review"]) == 32 and all(r["status"] == "pending" for r in ref["review"])
        server, = [r for r in ref["review"] if r["group"] == "server"]
        assert server["evidence"] == server["wheel_sha256"] == digest and server["changed_modules"] == modules
    # The zipapp loads its own engine, even in isolated mode from another directory.
    proc = subprocess.run([sys.executable, "-ISB", output, "--help"], cwd=inputs,
                          capture_output=True, timeout=15, check=True)
    assert b"--edition" in proc.stdout and b"--root" in proc.stdout


def test_edition_specific_internal_wheels_must_not_share_one_reference(inputs, monkeypatch):
    monkeypatch.setattr(build.core.evidence, "_read_pair",
                        lambda *a, **k: ({}, dict.fromkeys(build.COHORT, b"old"), None))
    monkeypatch.setattr(build, "changed_modules", lambda edition, *_, **kw: (edition, {}))
    with pytest.raises(ValueError, match="두 판"):
        build.contents(inputs, inputs, inputs)


def test_bulk_rejects_substituted_review_index_even_before_decoding(inputs, monkeypatch):
    path = inputs / build.INDEX
    path.write_bytes(b"unverified")
    monkeypatch.setattr(build, "BULK", build.COHORT)
    with pytest.raises(ValueError, match="R10.49.24"):
        build.contents(inputs, inputs, inputs, bulk_index=path)


@pytest.mark.parametrize("fault", ["extra", "missing", "unchanged", "replaced", "unlisted", "mismatch", None])
def test_bulk_requires_exactly_two_changed_modules_and_three_new_assets(monkeypatch, fault):
    current = {key: b"original" for key in build.BULK_CHANGED}
    updated = {key: b"updated" for key in build.BULK_CHANGED | build.BULK_ADDED}
    current["retained"] = updated["retained"] = b"same"
    asset = sorted(build.BULK_ADDED)[0]
    if fault == "extra":
        updated["unexpected"] = b"unapproved"
    if fault == "missing":
        del updated[asset]
    if fault == "unchanged":
        updated[sorted(build.BULK_CHANGED)[0]] = b"original"
    if fault == "replaced":
        current[asset] = b"prior"
    table = {"src/" + key: ["src", len(data), build.digest(data)] for key, data in updated.items()}
    if fault == "unlisted":
        del table["src/" + asset]
    if fault == "mismatch":
        table["src/" + asset][2] = "modified"
    original = {build.LAB: "lab"}, wheel(current), "vendor"
    new = {build.LAB: "lab", **table}, wheel(updated), "vendor"
    monkeypatch.setattr(build.core.opening, "_locks", lambda *_: "identical")
    monkeypatch.setattr(build.core, "source_files", lambda raw: original if raw == "previous" else new)
    if fault:
        with pytest.raises(ValueError):
            build.changed_modules("google", "previous", "new", bulk=True)
    else:
        digest, modules = build.changed_modules("google", "previous", "new", bulk=True)
        assert digest == build.digest(new[1])
        assert len(modules) == 5 and set(modules) == build.BULK_ADDED | build.BULK_CHANGED
