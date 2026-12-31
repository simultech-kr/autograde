"""Pin both server variants, the .29–32 changes and all four environments."""
from base64 import urlsafe_b64encode
from io import BytesIO
import json
from pathlib import Path
import platform
import subprocess
import sys
from zipfile import ZipFile, ZipInfo

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import build_portal_comparison_4929 as build, school_comparison
finally:
    sys.path.pop(0)

base = build.base
INFO = build.receipt.INFO


def _entry(data, owner="source"):
    return [owner, len(data), build.digest(data)]


def _wheel(label, *, extra=None, corrupt=False, modules=build.MODULES):
    files = {key: label for key in modules}
    files.update({INFO + "METADATA": b"Name: school-autograde\n\nreadme", "autograde/other.py": b"other"})
    files.update(extra or {})
    rows = []
    for name, data in files.items():
        pin = urlsafe_b64encode(bytes.fromhex(build.digest(data))).decode().rstrip("=")
        rows.append(f"{name},sha256={pin},{len(data)}\n")
    record = INFO + "RECORD"
    files[record] = ("".join(rows[1:] if corrupt else rows) + record + ",,\n").encode()
    raw = BytesIO()
    with ZipFile(raw, "w") as z:
        for path, data in files.items():
            z.writestr(ZipInfo(path), data)
    return raw.getvalue()


@pytest.fixture
def materials(tmp_path, monkeypatch, request):
    target = getattr(request, "param", 29)
    spec = build._spec(target)
    old, current, deps, output = [tmp_path.resolve() / k for k in ("old", "current", "offline", "output")]
    for path in (old, current, deps, output):
        path.mkdir()
    kits = {}
    for folder, pins in ((old, spec.previous), (current, spec.servers)):
        for edition in pins:
            label = folder.name.encode()
            archive = label + edition.encode()
            (folder / (edition + ".tar.gz")).write_bytes(archive)
            monkeypatch.setitem(pins, edition, build.digest(archive))
            files = {name: _entry(label) for name in spec.changed}
            if folder == current:
                files.update({name: _entry(label) for name in spec.added})
            wheel = _wheel(label, modules=spec.modules)
            files.update({build.WHEEL: _entry(wheel), build.MANIFEST: _entry(label), "README.md": _entry(b"readme"),
                          "web/app.js": _entry(b"app"), base.LAB: _entry(b"lab", "browser")})
            kits[archive] = files, wheel, b"vendor"
    prior_wheel = build.digest(kits[b"oldstandard"][1])
    subjects = [dict(group="browser" if i else "server", name=f"demo{i}" if i else "school-autograde",
                     version="fixture", origin="fixture", evidence=build.digest(bytes([i])) if i else prior_wheel,
                     issues=["review"], targets=[scope for scope in build.TRANSFERS
                                                if i < 28 or (i < 32) == scope.endswith("arm64")],
                     status="approved", old_decision="private-decision") for i in range(36)]
    index = old / base.INDEX
    index.write_bytes(base.encode(dict(release=spec.previous_release, kits=spec.previous, components=subjects,
                                       production_approved=True, signed=True, license_review_complete=True,
                                       server_wheel_sha256=prior_wheel)))
    index_key = {29: "PREVIOUS_INDEX", 30: "FEEDBACK_INDEX", 31: "PRACTICE_INDEX", 32: "COACHING_INDEX"}[target]
    monkeypatch.setattr(build, index_key, build.digest(index.read_bytes()))
    monkeypatch.setattr(base.core.opening, "_locks", lambda *_: "same")
    monkeypatch.setattr(base.core, "source_files", kits.__getitem__)

    def dependencies(raw, edition, target, bundle):
        assert bundle == deps / edition / (target + ".zip")
        roots = {base.SOURCE: {base.LAB: _entry(b"lab", "browser"), "web/app.js": _entry(b"app")}, base.WEB: {},
                 base.PYTHON: {INFO + "METADATA": _entry(b"meta", "school-autograde"),
                               **{k: _entry(b"current", "school-autograde") for k in spec.modules}}}
        return dict(roots=roots, kit=build.digest(raw), bins={}, transfer=build.TRANSFERS[edition + "/" + target])

    monkeypatch.setattr(base.core, "dependencies", dependencies)
    return (old, index, current, deps, output), kits


@pytest.mark.parametrize("materials", [32], indirect=True)
def test_coaching_recomputes_runtime_and_carries_only_open_questions(materials):
    paths, kits = materials
    output = paths[-1]
    pin = build.build(*paths, target=32)
    assert build.build(*paths, target=32, check=True) == pin
    raw = (output / base.INDEX).read_bytes()
    report = json.loads(raw)
    assert b"private-decision" not in raw
    assert report["target_list_source"] == dict(release="R10.49.31", sha256=build.COACHING_INDEX)
    assert report["server_wheel_sha256"] == build.digest(kits[b"currentstandard"][1])
    assert len(report["changed_server_modules"]) == 8 and len(report["changed_source_files"]) == 20
    assert set(report["changed_server_modules"]) == build.COACHING_MODULES
    assert set(report["changed_source_files"]) == build.COACHING_CHANGED
    assert report["added_source_files"] == {}
    assert all(row["review_required"] and row["status"] == "pending" for row in report["components"])
    assert not any(report[k] for k in ("production_approved", "signed", "license_review_complete"))
    for scope, transfer in build.TRANSFERS.items():
        edition, target = scope.split("/")
        ref = school_comparison.reference(output / build.TOOL, edition, target)
        assert ref["kit"] == build.COACHING[edition] and ref["transfer"] == transfer
        assert ref["release"] == "R10.49.32" and ref["report_sha256"] == build.digest(raw)
        assert len(ref["review"]) == 32 and all(row["status"] == "pending" for row in ref["review"])


def test_web_update_matches_the_reviewed_source_delta():
    directory = Path(__file__).resolve().parents[2] / "docs/operations/evidence/python-portal-practice"
    delta = json.loads((directory / "source-delta.json").read_bytes())
    spec = build._spec(31)
    assert set(delta) == set(spec.servers) == {"standard", "google"}
    for edition, item in delta.items():
        assert item["archive_sha256"] == spec.servers[edition]
        assert spec.changed == {k for k, row in item["changed"].items() if row["before"]}
        assert spec.added == {k for k, row in item["changed"].items() if not row["before"]}
    assert len(spec.changed) == 6 and len(spec.added) == 2 and not spec.modules


@pytest.mark.parametrize("materials", [31], indirect=True)
def test_practice_rebuilds_references_even_when_the_server_is_byte_identical(materials):
    paths, kits = materials
    output = paths[-1]
    pin = build.build(*paths, target=31)
    assert build.build(*paths, target=31, check=True) == pin
    raw = (output / base.INDEX).read_bytes()
    report = json.loads(raw)
    assert b"private-decision" not in raw
    assert report["target_list_source"] == dict(release="R10.49.30", sha256=build.PRACTICE_INDEX)
    assert report["server_wheel_sha256"] == build.digest(kits[b"oldstandard"][1])
    assert not report["changed_server_modules"]
    assert set(report["changed_source_files"]) == build.PRACTICE_CHANGED
    assert set(report["added_source_files"]) == build.PRACTICE_ADDED
    assert len(report["components"]) == 36
    assert all(r["review_required"] and r["status"] == "pending" for r in report["components"])
    assert not any(report[k] for k in ("production_approved", "signed", "license_review_complete"))
    for scope, transfer in build.TRANSFERS.items():
        edition, target = scope.split("/")
        ref = school_comparison.reference(output / build.TOOL, edition, target)
        assert ref["kit"] == build.PRACTICE[edition] and ref["transfer"] == transfer
        assert ref["release"] == "R10.49.31" and ref["report_sha256"] == build.digest(raw)
        assert len(ref["review"]) == 32 and all(row["status"] == "pending" for row in ref["review"])
        server, = [row for row in ref["review"] if row["group"] == "server"]
        assert server["changed_modules"] == {}
        assert server["wheel_sha256"] == server["evidence"] == report["server_wheel_sha256"]


@pytest.mark.parametrize("materials", [31], indirect=True)
@pytest.mark.parametrize("error", ["wheel", "missing", "old", "extra", "editions", "prior", "review"])
def test_practice_rejects_non_web_changes_and_incomplete_evidence(materials, monkeypatch, error):
    paths, kits = materials
    _, index, _, _, output = paths
    files, wheel, vendor = kits[b"currentgoogle"]
    if error == "wheel":
        wheel = _wheel(b"other", extra={"autograde/other.py": b"changed"}, modules=())
        files[build.WHEEL] = _entry(wheel)
        kits[b"currentgoogle"] = files, wheel, vendor
    elif error == "missing":
        del files["web/src/features/student/publicOutput.ts"]
    elif error == "old":
        files["web/src/features/student/PracticeEditor.tsx"] = _entry(b"old")
    elif error == "extra":
        files["web/app.js"] = _entry(b"unapproved")
    elif error == "editions":
        files["web/tests/student-continuity.test.ts"] = _entry(b"google-only")
    elif error == "prior":
        index.write_bytes(b"wrong")
    else:
        data = json.loads(index.read_bytes())
        data["components"][1]["issues"] = []
        index.write_bytes(base.encode(data))
        monkeypatch.setattr(build, "PRACTICE_INDEX", build.digest(index.read_bytes()))
    with pytest.raises(ValueError):
        build.build(*paths, target=31)
    assert not any(output.iterdir())


@pytest.mark.parametrize("materials", [30], indirect=True)
def test_feedback_requires_previous_portal_and_rechecks_each_installed_grader(materials):
    paths, kits = materials
    with pytest.raises(ValueError, match="이전 검토 목록"):
        build.build(*paths, target=29)
    pin = build.build(*paths, target=30)
    assert build.build(*paths, target=30, check=True) == pin
    report = json.loads((paths[-1] / base.INDEX).read_bytes())
    assert report["target_list_source"] == dict(release="R10.49.29", sha256=build.FEEDBACK_INDEX)
    assert len(report["changed_server_modules"]) == 8 and len(report["changed_source_files"]) == 12
    assert not report["added_source_files"] and not report["production_approved"]
    for scope in build.TRANSFERS:
        edition, platform = scope.split("/")
        ref = school_comparison.reference(paths[-1] / build.TOOL, edition, platform)
        assert ref["kit"] == build.FEEDBACK[edition] and ref["release"] == "R10.49.30"
        assert len(ref["review"]) == 32 and all(row["status"] == "pending" for row in ref["review"])
    kits[b"currentgoogle"][0]["src/autograde/assignment_admin_grader.py"] = _entry(b"incorrect")
    with pytest.raises(ValueError):
        build.build(*paths, target=30, check=True)


def test_delta_is_explicit_and_no_old_decisions_carry_forward(materials):
    paths, kits = materials
    output = paths[-1]
    pin = build.build(*paths)
    assert build.build(*paths, check=True) == pin
    with pytest.raises(ValueError, match="새 경로"):
        build.build(*paths)
    raw = (output / base.INDEX).read_bytes()
    report = json.loads(raw)
    with ZipFile(output / build.TOOL) as z:
        assert z.read(base.INDEX) == raw and b"private-decision" not in raw
    assert report["target_list_source"] == dict(release="R10.49.28", sha256=build.PREVIOUS_INDEX)
    assert report["release"] == "R10.49.29" and report["kits"] == build.SERVERS
    assert not any(report[k] for k in ("production_approved", "signed", "license_review_complete"))
    for key, expected, count in (("changed_server_modules", build.MODULES, 2),
                                 ("changed_source_files", build.CHANGED, 8), ("added_source_files", build.ADDED, 7)):
        assert len(report[key]) == count
        assert report[key] == {path: build.digest(b"current") for path in expected}
    assert len(report["components"]) == 36
    assert report["server_wheel_sha256"] == build.digest(kits[b"currentstandard"][1])
    for scope, transfer in build.TRANSFERS.items():
        edition, target = scope.split("/")
        ref = school_comparison.reference(output / build.TOOL, edition, target)
        assert ref["kit"] == build.SERVERS[edition] and ref["transfer"] == transfer
        assert ref["release"] == build.RELEASE and ref["report_sha256"] == build.digest(raw)
        assert len(ref["review"]) == 32 and all(row["status"] == "pending" for row in ref["review"])
        server, = [row for row in ref["review"] if row["group"] == "server"]
        assert server["changed_modules"] == report["changed_server_modules"]
        assert server["wheel_sha256"] == server["evidence"] == report["server_wheel_sha256"]
    (output / base.INDEX).write_bytes(raw.replace(b"pending", b"approved"))
    with pytest.raises(ValueError, match="검토 대상 목록"):
        build.build(*paths, check=True)


@pytest.mark.parametrize("error", [
    "index", "old-kit", "new-kit", "locks", "transfer", "vendor", "lab", "added", "missing-add", "removed",
    "unknown", "absent-change", "edition", "new-source", "old-source", "record", "metadata", "description",
    "extra-module", "changed-other", "prior-evidence",
])
def test_rejects_unreviewed_changes_before_writing(materials, monkeypatch, error):
    paths, kits = materials
    old, index, current, _, output = paths
    files, wheel, vendor = kits[b"currentgoogle"]
    if error == "index":
        index.write_bytes(b"other")
    elif error == "prior-evidence":
        data = json.loads(index.read_bytes())
        data["components"][0]["evidence"] = "unrelated-server"
        index.write_bytes(base.encode(data))
        monkeypatch.setattr(build, "PREVIOUS_INDEX", build.digest(index.read_bytes()))
    elif error in ("old-kit", "new-kit"):
        ((old if error == "old-kit" else current) / "google.tar.gz").write_bytes(b"other")
    elif error == "locks":
        monkeypatch.setattr(base.core.opening, "_locks", lambda raw, edition: raw)
    elif error == "transfer":
        original = base.core.dependencies
        monkeypatch.setattr(base.core, "dependencies", lambda *args: dict(original(*args), transfer="unreviewed"))
    elif error == "vendor":
        vendor = b"replaced"
    elif error == "lab":
        files[base.LAB] = _entry(b"replaced", "browser")
    elif error == "added":
        files["unreviewed"] = _entry(b"extra")
    elif error == "missing-add":
        del files["web/tests/portal-recovery.test.ts"]
    elif error == "removed":
        del files["web/app.js"]
    elif error == "unknown":
        files["web/app.js"] = _entry(b"extra")
    elif error in ("absent-change", "edition"):
        files["scripts/deploy/deploy.py"] = _entry(b"old" if error == "absent-change" else b"other")
    elif error in ("old-source", "new-source"):
        table = files if error == "new-source" else kits[b"oldgoogle"][0]
        table["src/autograde/assignment_admin.py"] = _entry(b"not wheel code")
    else:
        extra = {"record": {}, "metadata": {INFO + "METADATA": b"Name: other\n\nreadme"},
                 "description": {INFO + "METADATA": b"Name: school-autograde\n\nother"},
                 "extra-module": {"extra.py": b"new"}, "changed-other": {"autograde/other.py": b"new"}}
        wheel = _wheel(b"current", extra=extra[error], corrupt=error == "record")
        files[build.WHEEL] = _entry(wheel)
    kits[b"currentgoogle"] = files, wheel, vendor
    with pytest.raises(ValueError):
        build.build(*paths)
    assert not any(output.iterdir())


@pytest.mark.skipif(sys.version_info[:2] != (3, 12) or (platform.system(), platform.machine()) not in
                    {("Darwin", "arm64"), ("Linux", "x86_64")}, reason="requires a supported installation host")
def test_offline_cli_reads_installed_python_and_suppresses_unknown_names(materials):
    paths, _ = materials
    output = paths[-1]
    build.build(*paths)
    root = output / "시험 설치"
    for name in (base.SOURCE, base.PYTHON, base.WEB):
        (root / name).mkdir(parents=True, exist_ok=True)
    lab = root / base.SOURCE / base.LAB
    lab.parent.mkdir()
    lab.write_bytes(b"lab")
    (root / base.SOURCE / "web/app.js").write_bytes(b"app")
    meta = root / base.PYTHON / INFO / "METADATA"
    meta.parent.mkdir()
    meta.write_bytes(b"meta")
    for key in build.MODULES:
        path = root / base.PYTHON / key
        path.parent.mkdir(exist_ok=True)
        path.write_bytes(b"current")
    for code in (0, 1):
        result = output / ("result" + str(code))
        if code:
            (root / base.PYTHON / "autograde/assignment_admin.py").write_bytes(b"changed")
            (root / base.SOURCE / "private-student").write_bytes(b"private-answer")
        run = subprocess.run([sys.executable, "-ISB", str(output / build.TOOL), "--root", str(root),
                              "--edition", "standard", "--output", str(result)], cwd=paths[0],
                             capture_output=True, timeout=30)
        assert run.returncode == code, run.stderr
        raw = (result / "report.json").read_bytes()
        report = json.loads(raw)
        assert report["passed"] == (code == 0) and not report["production_approved"]
        assert report["release"] == build.RELEASE and len(report["review"]) == 32
        assert b"private-" not in raw and b"private-" not in (result / "START.html").read_bytes()
        if code:
            assert report["groups"][base.PYTHON]["counts"]["changed"] == 1
            assert report["groups"][base.SOURCE]["counts"]["unexpected"] == 1
