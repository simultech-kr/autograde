"""The .27 comparator uses its own references and no earlier approval."""
from io import BytesIO
import json
from pathlib import Path
import sys
from zipfile import ZipFile

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import build_classroom_comparison as build, school_comparison
finally:
    sys.path.pop(0)

base = build.base


def _wheel(members):
    stream = BytesIO()
    with ZipFile(stream, "w") as z:
        for key, value in sorted(members.items()):
            z.writestr(key, value)
    return stream.getvalue()


@pytest.fixture
def inputs(tmp_path, monkeypatch):
    old, new, offline, output = [tmp_path.resolve() / s for s in ("prior", "current", "offline", "result")]
    for folder in (old, new, offline, output):
        folder.mkdir()
    kits = {}
    for root, pins in ((old, base.BULK), (new, build.SERVERS)):
        for edition in pins:
            raw = f"{root.name}-{edition}".encode()
            monkeypatch.setitem(pins, edition, build.digest(raw))
            (root / (edition + ".tar.gz")).write_bytes(raw)
            modules = {k: b"original" for k in build.CHANGED}
            if root == new:
                modules = {k: b"current" for k in build.CHANGED | build.ADDED}
            source = {"src/" + name: ["src", len(data), build.digest(data)] for name, data in modules.items()}
            kits[raw] = ({base.LAB: ["browser", 1, build.digest(b"lab")], **source}, _wheel(modules), "vendor")
    scopes = [edition + "/" + target for edition in base.BULK for target in base.TARGETS]
    components = [
        dict(group="browser" if i else "server", name=str(i) if i else "school-autograde",
             version="fixture", origin="fixture", evidence=build.digest(str(i).encode()),
             issues=["review"], targets=[s for s in scopes if i < 28 or s.endswith("arm64") == (i < 32)],
             status="approved", note="old-decision") for i in range(36)]
    index = old / base.INDEX
    index.write_bytes(base.encode(dict(release=base.BULK_VERSION, kits=base.BULK, components=components,
                                       production_approved=True, signed=True, license_review_complete=True)))
    monkeypatch.setattr(build, "BULK_INDEX", build.digest(index.read_bytes()))
    monkeypatch.setattr(base.core.opening, "_locks", lambda *_: "same")
    monkeypatch.setattr(base.core, "source_files", kits.__getitem__)

    def dependencies(raw, edition, target, path):
        assert path == offline / edition / (target + ".zip")
        roots = {base.SOURCE: kits[raw][0], base.WEB: {},
                 base.PYTHON: {"school.dist-info/METADATA": ["school-autograde", 1, build.digest(b"metadata")]}}
        return dict(roots=roots, kit=build.digest(raw), bins={}, transfer=build.digest(target.encode()))

    monkeypatch.setattr(base.core, "dependencies", dependencies)
    return (old, index, new, offline, output), kits


def test_pending_review_and_reproducible_standalone_comparator(inputs):
    paths, _ = inputs
    output = paths[-1]
    pin = build.build(*paths)
    assert pin == build.build(*paths, check=True)
    with pytest.raises(ValueError, match="새 경로"):
        build.build(*paths)
    data = (output / base.INDEX).read_bytes()
    with ZipFile(output / build.TOOL) as z:
        assert z.read(base.INDEX) == data and b"old-decision" not in data
    index = json.loads(data)
    assert index["release"] == "R10.49.27" and index["kits"] == build.SERVERS
    assert index["target_list_source"] == {"release": "R10.49.25", "sha256": build.BULK_INDEX}
    assert not any(index[k] for k in ("production_approved", "signed", "license_review_complete"))
    assert len(index["components"]) == 36
    assert len(build.CHANGED) == 15 and len(build.ADDED) == 2
    for edition in build.SERVERS:
        for target in base.TARGETS:
            ref = school_comparison.reference(output / build.TOOL, edition, target)
            assert ref["report_sha256"] == build.digest(data)
            assert all(item["status"] == "pending" for item in ref["review"])
            server, = [item for item in ref["review"] if item["group"] == "server"]
            assert set(server["changed_modules"]) == build.CHANGED | build.ADDED
            assert server["wheel_sha256"] == server["evidence"] == index["server_wheel_sha256"]
    (output / base.INDEX).write_bytes(data.replace(b"pending", b"approved"))
    with pytest.raises(ValueError, match="목록"):
        build.build(*paths, check=True)


@pytest.mark.parametrize("wrong", ["index", "old", "new", "wheel", "source"])
def test_rejects_substituted_material_and_wrong_wheel_delta_before_publication(inputs, wrong):
    paths, kits = inputs
    old, index, new, _, output = paths
    if wrong == "index":
        index.write_bytes(b"untrusted review list")
    elif wrong in {"old", "new"}:
        ((old if wrong == "old" else new) / "standard.tar.gz").write_bytes(b"untrusted")
    else:
        key = b"current-google"
        table, wheel, vendor = kits[key]
        if wrong == "wheel":
            kits[key] = (table, _wheel({k: b"current" for k in build.CHANGED}), vendor)
        else:
            del table["src/autograde/workshops/faculty/score_notice.js"]
    with pytest.raises(ValueError):
        build.build(*paths)
    assert not list(output.iterdir())
