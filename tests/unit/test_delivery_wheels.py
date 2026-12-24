"""Exercise the offline presenter reader without fetching or installing a wheel."""
from hashlib import sha256
import io
import json
from pathlib import Path
import stat
import zipfile

import pytest


DIST = "example_tool-1.0.dist-info/"
NAME = "offline/example_tool-1.0-py3-none-any.whl"
META = b"Metadata-Version: 2.4\nName: example-tool\nVersion: 1.0\n"


@pytest.fixture
def inspect(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2] / "scripts"))
    from delivery_wheels import inspect_wheels

    def read(data):
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            return inspect_wheels(archive)
    return read


def zipped(files):
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, raw in files.items():
            archive.writestr(name, raw)
    return stream.getvalue()


def kit(files=None, *, manifest_change=None, extra=None):
    wheel = zipped(files or {DIST + "METADATA": META})
    payload = {
        NAME: wheel,
        "school_autograde-0.1.0-py3-none-any.whl": zipped({
            "school_autograde-0.1.0.dist-info/METADATA": b"Name: school-autograde\nVersion: 0.1.0\n",
            "private/solution.py": b"do not distribute",
        }),
        "offline/python-arm64.tar": b"do not load",
        **(extra or {}),
    }
    manifest = {key: sha256(raw).hexdigest() for key, raw in payload.items()}
    if manifest_change:
        manifest_change(manifest)
    payload["KIT-SHA256.json"] = json.dumps(manifest).encode()
    return zipped({"server/" + key: raw for key, raw in payload.items()})


def test_reads_both_generations_of_license_files_and_preserves_exact_bytes(inspect):
    files = {
        DIST + "METADATA": (META + b"License-Expression: Apache-2.0 OR MIT\nLicense-File: NOTICE\n"
                            b"License-File: LICENCE.rst\nLicense-File: AUTHORS.txt\n"
                            b"Author: private email\n\nprivate body\n"),
        DIST + "licenses/NOTICE": b"Notice\r\n",
        DIST + "LICENCE.rst": b"Conditions\n",
        DIST + "AUTHORS.txt": "기여자\n".encode(),
        DIST + "LICENSE": b"Optional extra text",
        DIST + "entry_points.txt": b"private other metadata",
        "example_tool/__init__.py": b"raise RuntimeError('never import')",
    }
    data = kit(files)
    facts, notices = inspect(data)
    assert (facts, notices) == inspect(data)
    row, own = facts["components"]
    assert row["name"] == "example-tool" and row["version"] == "1.0" and not row["first_party"]
    assert row["declared"] == "Apache-2.0 OR MIT"
    assert row["path"] == "server/" + NAME
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        assert row["sha256"] == sha256(archive.read(row["path"])).hexdigest()
    assert own["first_party"] and not own["notices"] and own["declared"] == ""
    assert row["notices"] == sorted(notices)
    assert all(path.startswith("notices/wheels/example-tool-1.0/") and path.endswith(".txt")
               for path in notices)
    assert list(notices.values()) == ["기여자\n".encode(), b"Conditions\n", b"Optional extra text", b"Notice\r\n"]
    assert "private" not in json.dumps(facts)


def test_declared_license_is_not_substituted_for_missing_notice(inspect):
    facts, notices = inspect(kit({DIST + "METADATA": META + b"License: MIT\n"}))
    assert facts["components"][0]["declared"] == "MIT"
    assert facts["components"][0]["notices"] == [] and notices == {}


@pytest.mark.parametrize("change", [
    lambda manifest: manifest.pop(NAME),
    lambda manifest: manifest.update({NAME: "f" * 64}),
    lambda manifest: manifest.update({"offline/missing.whl": "a" * 64}),
])
def test_reject_manifest_changes(inspect, change):
    with pytest.raises(ValueError, match="wheel set|SHA-256"):
        inspect(kit(manifest_change=change))


@pytest.mark.parametrize("files", [
    {DIST + "RECORD": b"metadata missing"},
    {DIST + "METADATA": META.replace(b"1.0", b"1.1")},
    {DIST + "METADATA": META.replace(b"example-tool", b"school-autograde")},
    {DIST + "METADATA": META + b"Name: duplicate\n"},
    {DIST + "METADATA": META + b"License-File: absent\n"},
    {DIST + "METADATA": META + b"License-File: METADATA\n\nprivate body"},
    {DIST + "METADATA": META + b"License-File: LICENSE\n",
     DIST + "LICENSE": b"a", DIST + "licenses/LICENSE": b"b"},
    {DIST + "METADATA": META, DIST + "licenses/../LICENSE": b"a"},
    {DIST + "METADATA": META, "Other.dist-info/NOTICE": b"b"},
    {DIST + "METADATA": META, DIST + "LICENSE": b"a", DIST + "license": b"b"},
    {DIST + "METADATA": META, DIST + "LICENSE": b"\x00"},
    {DIST + "METADATA": META, DIST + "LICENSE": b"A" * ((1 << 20) + 1)},
])
def test_reject_partial_ambiguous_or_unsafe_distribution_metadata(inspect, files):
    with pytest.raises(ValueError):
        inspect(kit(files))


def test_reject_notice_symlink(inspect):
    link = zipfile.ZipInfo(DIST + "LICENSE")
    link.external_attr = (stat.S_IFLNK | 0o777) << 16
    with pytest.raises(ValueError, match="Unsafe"):
        inspect(kit({DIST + "METADATA": META, link: b"elsewhere"}))


@pytest.mark.parametrize("path", ["../unlisted.whl", "offline\\hidden.whl",
                                  "offline/example_tool-2.0-py3-none-any.whl"])
def test_reject_aliases_and_duplicate_distribution_versions(inspect, path):
    with pytest.raises(ValueError, match="Unsafe|duplicate"):
        inspect(kit(extra={path: b"no inspection"}))
