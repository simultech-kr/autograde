"""The single-CPU QA payload is a verified subset, never the old application."""
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import sys
from zipfile import ZipFile

import pytest

if sys.platform == "win32":
    pytest.skip("The Ubuntu build station uses POSIX file checks", allow_module_level=True)

ROOT = Path(__file__).resolve().parents[2]
paths = sys.path[:]
try:
    sys.path.insert(0, str(ROOT))
    from scripts import station_media as qa
finally:
    sys.path[:] = paths


def _archive(files):
    raw = BytesIO()
    with ZipFile(raw, "w") as z:
        for name, body in files.items():
            z.writestr(name, body)
    return raw.getvalue()


def _sum(body):
    return sha256(body).hexdigest()


def test_digest_includes_the_exact_names_and_ordered_bytes():
    members = {"wheels/stub.whl": b"stub", "grader.pyz": b"grader"}
    expected = _sum(f"{_sum(b'grader')}  grader.pyz\n{_sum(b'stub')}  wheels/stub.whl\n".encode())
    assert qa.digest(members) == qa.digest(dict(reversed(members.items()))) == expected
    assert qa.digest({**members, "grader.pyz": b"changed"}) != expected
    assert qa.digest({"elsewhere": b"stub", "grader.pyz": b"grader"}) != expected


@pytest.fixture
def fixture_zip(tmp_path, monkeypatch):
    station, cpu = qa.station, "amd64"
    root = tmp_path.resolve()
    folder = root / station.FIELD
    folder.mkdir()
    wheels = {f"wheels/example{i}-1.0-py3-none-any.whl": str(i).encode() for i in range(25)}
    grader = b"not executable"
    kit = _archive({"grader.pyz": grader, "README.md": b"old", "app.py": b"old"})
    cache = _archive(dict(wheels, **{"app.whl": b"old", "settings.csv": b"old"}))
    raw = _archive({f"{station.FIELD}/{cpu}/{station.FIELD}-{cpu}.zip": kit,
                    f"{station.FIELD}/offline/google/ubuntu-{cpu}.zip": cache,
                    "other/diagnostic.py": b"old"})
    field = folder / (station.FIELD + ".zip")
    field.write_bytes(raw)
    monkeypatch.setattr(station, "FIELD_PIN", _sum(raw))
    for mapping, data in ((station.FIELD_KITS, kit), (station.QA_DEPS, cache), (station.GRADERS, grader)):
        monkeypatch.setitem(mapping, cpu, _sum(data))
    expected = {"grader.pyz": grader, **wheels}
    monkeypatch.setitem(qa.MEDIA_PINS, cpu, qa.digest(expected))
    return root, field, expected


def test_selection_excludes_prior_application_and_credentials(fixture_zip):
    root, _, expected = fixture_zip
    assert qa.material(root, "amd64") == expected


@pytest.mark.parametrize("fault", ["unsupported", "link", "field", "kit", "cache", "grader", "media"])
def test_inputs_are_locked_at_each_layer(fixture_zip, monkeypatch, fault):
    root, field, _ = fixture_zip
    if fault == "link":
        field.symlink_to(field.rename(field.with_name("other.zip")))
    elif fault == "field":
        field.write_bytes(b"changed")
    elif fault != "unsupported":
        lock = dict(kit=qa.station.FIELD_KITS, cache=qa.station.QA_DEPS, grader=qa.station.GRADERS,
                    media=qa.MEDIA_PINS)[fault]
        monkeypatch.setitem(lock, "amd64", "0" * 64)
    with pytest.raises(ValueError):
        qa.material(root, "x86" if fault == "unsupported" else "amd64")


@pytest.mark.parametrize("fault", ["cpu", "extra", "dropped", "changed", "renamed"])
def test_unreviewed_subset_never_reaches_zip_readers(fixture_zip, monkeypatch, fault):
    _, _, files = fixture_zip
    key = next(k for k in files if k.startswith("wheels/"))
    if fault == "extra":
        files["credentials.txt"] = b"test"
    elif fault == "dropped":
        files.pop(key)
    elif fault == "changed":
        files[key] += b"changed"
    elif fault == "renamed":
        files["wheels/elsewhere.whl"] = files.pop(key)
    monkeypatch.setattr(qa, "ZipFile", lambda _: pytest.fail("opened an unpinned QA payload"))
    with pytest.raises(ValueError):
        qa.describe(files, "arm64" if fault == "cpu" else "amd64")


@pytest.mark.parametrize("legacy", [True, False])
def test_declared_license_and_notice_paths_are_from_the_wheel(legacy):
    license_key, relative = ("License", "LICENCE") if legacy else ("License-Expression", "licenses/LICENSE")
    prefix = "example-1.dist-info/"
    metadata = f"Name: example\nVersion: 1\n{license_key}: MIT\n"
    if not legacy:
        metadata += "License-File: LICENSE\n"
    members = {prefix + "METADATA": metadata, prefix + relative: b"example notice", "example/private.py": b"test"}
    name = "wheels/example-1-py3-none-any.whl"
    info = qa._wheel(name, _archive(members))
    assert info["declared"] == "MIT" and info["notices"] == {prefix + relative: _sum(b"example notice")}
    members.pop(prefix + relative)
    with pytest.raises(ValueError):
        qa._wheel(name, _archive(members))


@pytest.mark.parametrize(("cpu", "size", "arch"), [
    ("amd64", 55938157, "x86_64"), ("arm64", 55575847, "aarch64"),
])
def test_full_media_offline_inventory(cpu, size, arch):
    media = Path(os.environ.get("AUTOGRADE_SOURCE_TEST_KITS", ROOT.parent / "output")).resolve()
    if "AUTOGRADE_SOURCE_TEST_KITS" not in os.environ and not (media / qa.station.FIELD).exists():
        pytest.skip("Supply the archived Ubuntu field ZIP")
    files = qa.material(media, cpu)
    report = qa.describe(files, cpu)
    assert report["cpu"] == cpu and report["release"] == "R10.49.54"
    assert report["qa_sha256"] == qa.MEDIA_PINS[cpu] == qa.digest(files)
    assert report["size"] == size == sum(map(len, files.values()))
    assert report["internal_only"] and all(report[k] is False for k in (
        "production_approved", "license_review_complete", "full_sbom", "redistribution_approved"))
    assert str(media) not in json.dumps(report)
    assert report["origins"]["field"]["sha256"] == qa.station.FIELD_PIN
    assert report["origins"]["grader"]["sha256"] == qa.station.FIELD_KITS[cpu]
    assert report["origins"]["wheels"]["sha256"] == qa.station.QA_DEPS[cpu]
    wheels, grader = report["wheels"], report["grader"]
    assert len(wheels) == len({row["name"] for row in wheels}) == 25
    assert all(row["declared"] and row["version"] and row["notices"] for row in wheels)
    assert sum(len(row["notices"]) for row in wheels) == 34
    assert set(files) == {"grader.pyz", *(row["path"] for row in wheels)}
    assert any(arch in row["path"] for row in wheels)
    assert grader["arch"] == cpu and grader["os"] == "linux"
    assert grader["manifest_sha256"] == qa.station.IMAGES[cpu] and grader["sha256"] == qa.station.GRADERS[cpu]
    assert grader["debian_package_count"] == 105 and grader["pip_vendored_count"] == 18
    assert grader["notice_count"] == len(grader["notices"]) == 124
    for row in [*wheels, grader]:
        raw = files[row["path"]]
        assert _sum(raw) == row["sha256"] and len(raw) == row["size"]
        with ZipFile(BytesIO(raw)) as z:
            assert all(_sum(z.read(name)) == pin for name, pin in row["notices"].items())
