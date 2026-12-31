"""An unchanged Python module tree does not authorize reusing the .27 review."""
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
    from scripts import build_receipt_comparison as build, school_comparison
finally:
    sys.path.pop(0)

base = build.base


def _file(data, owner="source"):
    return [owner, len(data), build.digest(data)]


def _wheel(description, *, code=b"pass", header=b"Name: school-autograde", bad_record=False):
    members = {"autograde/app.py": code, build.INFO + "METADATA": header + b"\n\n" + description}
    rows = []
    for name, data in members.items():
        pin = urlsafe_b64encode(bytes.fromhex(build.digest(data))).decode().rstrip("=")
        rows.append(f"{name},sha256={pin},{len(data)}\n")
    record = build.INFO + "RECORD"
    members[record] = ("".join(rows[1:] if bad_record else rows) + record + ",,\n").encode()
    out = BytesIO()
    with ZipFile(out, "w") as archive:
        for name, data in members.items():
            archive.writestr(ZipInfo(name), data)
    return out.getvalue(), members


@pytest.fixture
def materials(tmp_path, monkeypatch):
    old, new, deps, output = [tmp_path.resolve() / d for d in ("old", "new", "offline", "result")]
    for directory in (old, new, deps, output):
        directory.mkdir()
    kits = {}
    for directory, pins in ((old, build.PREVIOUS), (new, build.SERVERS)):
        for edition in pins:
            label = directory.name.encode()
            raw = label + edition.encode()
            (directory / (edition + ".tar.gz")).write_bytes(raw)
            monkeypatch.setitem(pins, edition, build.digest(raw))
            wheel, _ = _wheel(label)
            files = {path: _file(label) for path in build.CHANGED}
            files.update({build.WHEEL: _file(wheel), build.MANIFEST: _file(label),
                          base.LAB: _file(b"lab", "browser")})
            kits[raw] = files, wheel, "vendor"

    origins = [edition + "/" + target for edition in build.SERVERS for target in base.TARGETS]
    components = [dict(
        group="browser" if i else "server", name=f"demo{i}" if i else "school-autograde",
        version="fixture", origin="fixture", evidence=build.digest(str(i).encode()),
        issues=["review"], targets=[s for s in origins if i < 28 or s.endswith("arm64") == (i < 32)],
        status="approved", old_decision="carry-no-decisions") for i in range(36)]
    index = old / base.INDEX
    previous_wheel = build.digest(kits[b"oldstandard"][1])
    components[0]["evidence"] = previous_wheel
    index.write_bytes(base.encode(dict(release=build.PREVIOUS_RELEASE, kits=build.PREVIOUS, components=components,
                                       production_approved=True, signed=True, license_review_complete=True,
                                       server_wheel_sha256=previous_wheel)))
    monkeypatch.setattr(build, "PREVIOUS_INDEX", build.digest(index.read_bytes()))
    monkeypatch.setattr(base.core.opening, "_locks", lambda *_: "same")
    monkeypatch.setattr(base.core, "source_files", kits.__getitem__)

    def dependencies(raw, edition, target, bundle):
        assert bundle == deps / edition / (target + ".zip")
        roots = {base.SOURCE: {base.LAB: _file(b"lab", "browser"), "web/app.js": _file(b"app")}, base.WEB: {},
                 base.PYTHON: {build.INFO + "METADATA": _file(b"meta", "school-autograde")}}
        return dict(roots=roots, kit=build.digest(raw), bins={}, transfer=build.digest(target.encode()))

    monkeypatch.setattr(base.core, "dependencies", dependencies)
    return (old, index, new, deps, output), kits


def test_all_four_scopes_are_regenerated_without_review_decisions(materials):
    paths, kits = materials
    output = paths[-1]
    pin = build.build(*paths)
    assert pin == build.build(*paths, check=True)
    with pytest.raises(ValueError, match="새 경로"):
        build.build(*paths)
    raw = (output / base.INDEX).read_bytes()
    index = json.loads(raw)
    with ZipFile(output / build.TOOL) as tool:
        assert tool.read(base.INDEX) == raw and b"carry-no-decisions" not in raw
    assert index["release"] == "R10.49.28" and index["kits"] == build.SERVERS
    assert index["target_list_source"] == dict(release="R10.49.27", sha256=build.PREVIOUS_INDEX)
    assert not any(index[k] for k in ("production_approved", "signed", "license_review_complete"))
    assert index["changed_server_modules"] == {}
    assert len(index["components"]) == 36 and len(index["changed_source_files"]) == 7
    assert index["changed_source_files"] == {path: build.digest(b"new") for path in build.CHANGED}
    assert index["server_wheel_sha256"] == build.digest(kits[b"newstandard"][1])
    for edition in build.SERVERS:
        for target in base.TARGETS:
            ref = school_comparison.reference(output / build.TOOL, edition, target)
            assert ref["kit"] == build.SERVERS[edition] and ref["report_sha256"] == build.digest(raw)
            assert all(item["status"] == "pending" for item in ref["review"])
            server, = [x for x in ref["review"] if x["group"] == "server"]
            assert server["changed_modules"] == {}
            assert server["wheel_sha256"] == server["evidence"] == index["server_wheel_sha256"]
    (output / base.INDEX).write_bytes(raw.replace(b"pending", b"approved"))
    with pytest.raises(ValueError, match="검토 대상 목록"):
        build.build(*paths, check=True)


@pytest.mark.parametrize("problem", [
    "index", "old", "new", "dependencies", "vendor", "lab", "missing-update", "different-editions",
    "module", "metadata", "description", "record",
])
def test_reject_replaced_input_and_undocumented_change(materials, monkeypatch, problem):
    paths, kits = materials
    old, index, new, _, output = paths
    table, wheel, vendor = kits[b"newgoogle"]
    if problem == "index":
        index.write_bytes(b"not the previous index")
    elif problem in {"old", "new"}:
        ((old if problem == "old" else new) / "google.tar.gz").write_bytes(b"not the release")
    elif problem == "dependencies":
        monkeypatch.setattr(base.core.opening, "_locks", lambda raw, edition: raw)
    elif problem == "vendor":
        vendor = "updated"
    elif problem == "lab":
        table[base.LAB] = _file(b"updated", "browser")
    elif problem in {"missing-update", "different-editions"}:
        table["web/src/features/student/StudentPortal.tsx"] = _file(
            b"old" if problem == "missing-update" else b"other")
    else:
        wheel, _ = _wheel(b"wrong" if problem == "description" else b"new",
                          header=b"Name: other" if problem == "metadata" else b"Name: school-autograde",
                          code=b"new code" if problem == "module" else b"pass", bad_record=problem == "record")
        table[build.WHEEL] = _file(wheel)
    kits[b"newgoogle"] = table, wheel, vendor
    with pytest.raises(ValueError):
        build.build(*paths)
    assert not any(output.iterdir())


@pytest.mark.skipif(sys.version_info[:2] != (3, 12) or (platform.system(), platform.machine()) not in
                    {("Darwin", "arm64"), ("Linux", "x86_64")}, reason="requires a supported installation host")
def test_standalone_from_unrelated_cwd_detects_changes_without_revealing_unknown_paths(materials):
    paths, _ = materials
    output = paths[-1]
    build.build(*paths)
    root = output / "수업 시험"
    for name in (base.SOURCE, base.PYTHON, base.WEB):
        (root / name).mkdir(parents=True, exist_ok=True)
    (root / base.SOURCE / base.LAB).parent.mkdir()
    lab = root / base.SOURCE / base.LAB
    lab.write_bytes(b"lab")
    (root / base.SOURCE / "web/app.js").write_bytes(b"app")
    meta = root / base.PYTHON / build.INFO / "METADATA"
    meta.parent.mkdir()
    meta.write_bytes(b"meta")
    for label, code in (("match", 0), ("changed", 1)):
        if code:
            lab.write_bytes(b"new")
            (root / base.SOURCE / "private-student").write_bytes(b"private-answer")
        result = output / label
        completed = subprocess.run([sys.executable, "-ISB", str(output / build.TOOL), "--root", str(root),
                                    "--edition", "standard", "--output", str(result)], cwd=paths[0],
                                   capture_output=True, timeout=30)
        assert completed.returncode == code, completed.stderr
        raw = (result / "report.json").read_bytes()
        report = json.loads(raw)
        assert report["passed"] == (code == 0) and not report["production_approved"]
        assert report["release"] == "R10.49.28" and len(report["review"]) == 32
        assert b"private-" not in raw and b"private-" not in (result / "START.html").read_bytes()
        if code:
            counts = report["groups"][base.SOURCE]["counts"]
            assert counts["changed"] == counts["unexpected"] == 1
