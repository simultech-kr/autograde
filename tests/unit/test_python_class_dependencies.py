"""A lesson kit contains a single arm64 tar, not the institutional pair of PYZs."""
from hashlib import sha256
import io
import json
from pathlib import Path
import runpy
import zipfile

import pytest


ROOT = Path(__file__).resolve().parents[2]
fixture_image = runpy.run_path(str(Path(__file__).with_name("test_build_python_runtime.py")))["fixture_image"]
WHEEL = "offline/demo-1.0-py3-none-any.whl"
OWN = "school_autograde-0.1.0-py3-none-any.whl"
IMAGE = "offline/python-arm64.tar"
SCRIPT = "scripts/demo_python_class.py"
BASE = "Autograde-Python-Class/teacher/server/"


def _zip(files):
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w", compression=zipfile.ZIP_DEFLATED) as bundle:
        for name, value in files.items():
            bundle.writestr(name, value)
    return stream.getvalue()


def _wheel(name="demo", licence=True):
    files = {
        "demo-1.0.dist-info/METADATA": f"Name: {name}\nVersion: 1.0\nLicense: Example\n".encode(),
        "demo/__init__.py": b"raise RuntimeError('not for redistribution')",
    }
    if licence:
        files["demo-1.0.dist-info/licenses/LICENSE"] = b"Original text\r\n"
    return _zip(files)


@pytest.fixture
def classroom(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / "scripts"))
    import python_class_dependencies as module

    _, manifest, image = fixture_image("arm64")
    payload = {
        IMAGE: image,
        WHEEL: _wheel(),
        OWN: _zip({
            "school_autograde-0.1.0.dist-info/METADATA": b"Name: school-autograde\nVersion: 0.1.0\n",
            "autograde/solution.py": b"private solution",
        }),
        SCRIPT: b"raise RuntimeError('private teacher script')",
    }
    lock = {BASE + WHEEL: (len(payload[WHEEL]), "sha256:" + sha256(payload[WHEEL]).hexdigest())}
    monkeypatch.setattr(module, "_wheel_lock", lambda: lock)
    monkeypatch.setitem(module.graders.BUILDER, "PINS", {"arm64": (manifest, sha256(image).hexdigest())})

    def inspect(*, edit=None, extra=None, pip=None):
        hashes = {name: sha256(data).hexdigest() for name, data in payload.items()}
        if edit:
            edit(hashes)
        files = {BASE + name: data for name, data in payload.items()}
        files[BASE + "KIT-SHA256.json"] = json.dumps(hashes).encode()
        files.update(extra or {})
        with zipfile.ZipFile(io.BytesIO(_zip(files))) as archive:
            return module.inspect_dependencies(archive, pip)

    return module, inspect, payload, lock


def test_verified_single_image_has_only_reviewable_evidence(classroom):
    _, inspect, payload, _ = classroom
    report, files = inspect()
    assert report["pip_source"] is None
    wheel, own = report["wheels"]["components"]
    assert own["first_party"] and own["path"] == BASE + OWN and not own["notices"]
    assert not wheel["first_party"] and wheel["path"] == BASE + WHEEL
    assert wheel["sha256"] == sha256(payload[WHEEL]).hexdigest()
    assert [files[path] for path in wheel["notices"]] == [b"Original text\r\n"]
    grader = report["grader"]
    assert grader["path"] == BASE + IMAGE and grader["arch"] == "arm64"
    assert grader["sha256"] == grader["archive_sha256"] == sha256(payload[IMAGE]).hexdigest()
    assert grader["debian_package_count"] == grader["pip_vendored_count"] == 1
    inv = json.loads(files[grader["inventory_path"]])
    assert inv["production_approved"] is inv["license_review_complete"] is False
    assert not inv["missing_notices"] and len(grader["notices"]) == grader["notice_count"] == 3
    for name, digest in inv["notices"].items():
        assert sha256(files["notices/graders/arm64/" + name]).hexdigest() == digest
    assert set(files) == set(grader["notices"] + wheel["notices"] + [grader["inventory_path"]])
    assert not any(b"private" in content or b"redistribution" in content for content in files.values())
    assert inspect() == (report, files)


@pytest.mark.parametrize("edit", [
    lambda hashes: hashes.pop(SCRIPT), lambda hashes: hashes.update({SCRIPT: "a" * 64}),
    lambda hashes: hashes.update({"absent.txt": "a" * 64}), lambda hashes: hashes.pop(IMAGE),
    lambda hashes: hashes.update({IMAGE: "f" * 64}), lambda hashes: hashes.update({WHEEL: "f" * 64}),
])
def test_manifest_must_cover_all_files_and_actual_hashes(classroom, edit):
    _, inspect, _, _ = classroom
    with pytest.raises(ValueError, match="manifest|SHA-256"):
        inspect(edit=edit)


@pytest.mark.parametrize("case", ["missing-wheel", "extra-wheel", "extra-offline", "changed-wheel",
                                  "missing-license", "metadata", "image", "missing-debian", "other-cpu"])
def test_changed_payload_is_rejected_even_with_fresh_manifest(classroom, case):
    module, inspect, payload, lock = classroom
    if case == "missing-wheel":
        del payload[WHEEL]
    elif case == "extra-wheel":
        payload["offline/other-1.0-py3-none-any.whl"] = _wheel()
    elif case == "extra-offline":
        payload["offline/another.tar"] = b"unreviewed"
    elif case == "changed-wheel":
        payload[WHEEL] += b"modified"
    elif case in ("missing-license", "metadata"):
        payload[WHEEL] = _wheel(licence=False) if case == "missing-license" else _wheel("other")
        lock[BASE + WHEEL] = (len(payload[WHEEL]), "sha256:" + sha256(payload[WHEEL]).hexdigest())
    elif case == "image":
        payload[IMAGE] += b"modified"
    else:
        _, manifest, image = fixture_image("amd64" if case == "other-cpu" else "arm64",
                                           missing_notice=case == "missing-debian")
        payload[IMAGE] = image
        module.graders.BUILDER["PINS"]["arm64"] = manifest, sha256(image).hexdigest()
    with pytest.raises(ValueError):
        inspect()


@pytest.mark.parametrize("path", [
    "Autograde-Python-Class/student/extra.whl", BASE + WHEEL.upper(), BASE + "../outside.txt",
])
def test_unexpected_wheels_and_unsafe_zip_paths_are_not_rebased(classroom, path):
    _, inspect, _, _ = classroom
    with pytest.raises(ValueError):
        inspect(extra={path: _wheel()})


def test_optional_source_requires_verified_supplement(classroom, tmp_path):
    _, inspect, _, _ = classroom
    supplement = tmp_path / "different.zip"
    supplement.write_bytes(_zip({"review.json": b"{}"}))
    with pytest.raises(ValueError, match="SHA-256"):
        inspect(pip=supplement)


@pytest.mark.parametrize("change", [None, "archive", "manifest", "notice", "vendors", "count", "approved"])
def test_pip_source_is_bound_to_one_exact_image_and_cannot_claim_approval(classroom, monkeypatch, change):
    module, _, _, _ = classroom
    image = dict(arch="arm64", archive_sha256="a" * 64, manifest_sha256="b" * 64)
    record = dict(**image, matched_files=280)
    vendor = dict(name="demo", version="1.0")
    target = {**image, "pip_version": "25.0.1", "pip_vendored": [vendor]}
    raw = b"Source notice"
    entry = dict(path="notices/demo.txt", sha256=sha256(raw).hexdigest())
    source = dict(images=[record, {"arch": "amd64"}], vendors=[dict(**vendor, notices=[entry])],
                  notice_count=1, matched_sha256={str(k): "0" * 64 for k in range(280)},
                  license_review_complete=False, production_approved=False)
    if change in ("archive", "manifest"):
        record[change + "_sha256"] = "c" * 64
    elif change == "notice":
        raw += b"!"
    elif change == "vendors":
        source["vendors"][0]["version"] = "1.1"
    elif change == "count":
        record["matched_files"] = 0
    elif change == "approved":
        source["production_approved"] = True
    files = {"review.json": json.dumps(source).encode(), entry["path"]: raw}
    monkeypatch.setattr(module.pip, "_contents", lambda _: files)
    if change:
        with pytest.raises(ValueError):
            module._pip_source(None, target)
    else:
        result, originals = module._pip_source(None, target)
        assert not result["shipped_in_grader"]
        assert result["vendor_count"] == result["notice_count"] == 1
        assert originals[module.pip.PREFIX + entry["path"]] == raw


def test_real_mac_wheel_selection(monkeypatch):
    pytest.importorskip("tomllib")
    monkeypatch.syspath_prepend(str(ROOT / "scripts"))
    import python_class_dependencies as module
    lock = module._wheel_lock()
    assert len(lock) == 9
    assert lock[BASE + "offline/pycparser-3.12-py3-none-any.whl"] == (
        62600, "sha256:a076f3f489b39b43ed13563a1dafe42447445bec2e294154ec5c57fcdda4c85e")
    assert all(name.startswith(BASE + "offline/") and name.endswith(".whl")
               and size > 0 and digest.startswith("sha256:") for name, (size, digest) in lock.items())


@pytest.mark.parametrize("change", ["earlier-lock", "unreviewed", "duplicate", "wrong-cpu"])
def test_mac_inventory_and_kit_agree_before_reading_wheels(monkeypatch, change):
    tomllib = pytest.importorskip("tomllib")
    monkeypatch.syspath_prepend(str(ROOT / "scripts"))
    import python_class_dependencies as module

    builder = runpy.run_path(str(ROOT / "examples/python-workshop/offline_kit.py"))
    expected = module._wheel_lock()
    data = tomllib.loads((ROOT / "uv.lock").read_text(encoding="utf-8"))
    monkeypatch.setattr(tomllib, "loads", lambda text: data)
    target, = [p for p in data["package"] if p["name"] == "pycparser" and p["version"] == "3.12"]
    if change == "earlier-lock":
        target["resolution-markers"] = ["python_full_version >= '3.11'"]
        assert module._wheel_lock() == expected
        assert {BASE + "offline/" + name: pin for name, pin in builder["mac_wheel_lock"]().items()} == expected
        return
    if change == "unreviewed":
        target["resolution-markers"].append("python_full_version < '3.11'")
    elif change == "duplicate":
        data["package"].append(target)
    else:
        target, = [p for p in data["package"] if p["name"] == "cffi"]
        target["wheels"] = [item for item in target["wheels"] if "arm64" not in item["url"]]
    for select in (module._wheel_lock, builder["mac_wheel_lock"]):
        with pytest.raises(ValueError, match=target["name"]):
            select()
