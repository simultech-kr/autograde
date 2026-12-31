"""Non-executing checks for Bicycle Mac dependency and notice evidence."""
from base64 import urlsafe_b64encode
from collections import Counter
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import sys
from zipfile import ZipFile

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import bicycle_native_review as review
finally:
    sys.path.pop(0)


pytestmark = pytest.mark.skipif(os.name != "posix", reason="Mac release evidence uses POSIX regular files")
RESOURCES = (review.SETUP.parents[1] / "Autograde-Python-Bicycle-Mac-1.5"
             / "Autograde Python.app/Contents/Resources")


def _zip(contents):
    data = BytesIO()
    with ZipFile(data, "w") as archive:
        for path, body in contents.items():
            archive.writestr(path, body)
    return data.getvalue()


def test_rebuild_selected_record_from_file_bytes():
    record = "greenlet-3.5.6.dist-info/RECORD"
    selected = "greenlet/__init__.py"
    payload = _zip({selected: b"abc", record: b"upstream", "greenlet/tests/example.py": b"x",
                    "greenlet-3.5.6.data/scripts/tool": b"x"})
    expected = {}
    with ZipFile(BytesIO(payload)) as archive:
        assert review._wheel(archive, expected) == review.PACKAGES + record
    digest = sha256(b"abc")
    token = urlsafe_b64encode(digest.digest()).rstrip(b"=").decode("ascii")
    generated = f"{selected},sha256={token},3\n{record},,\n".encode()
    assert expected == {review.PACKAGES + selected: digest.hexdigest(),
                        review.PACKAGES + record: sha256(generated).hexdigest()}


@pytest.mark.parametrize("change", ["missing", "extra", "changed", "symlink", "grader"])
def test_reject_drift_even_with_unchanged_version(tmp_path, change):
    resources = tmp_path.resolve()
    paths = ["Engine/Python/bin/python3", "Engine/Proxy/libexec/nginx", "Grader.pyz"]
    expected = {name: sha256(b"expected").hexdigest() for name in paths}
    for name in paths:
        (resources / name).parent.mkdir(parents=True, exist_ok=True)
        (resources / name).write_bytes(b"expected")
    review._verify(resources, expected)
    target = resources / paths[0]
    if change == "missing":
        target.unlink()
    if change == "changed":
        target.write_bytes(b"modified")
    if change == "extra":
        (target.parent / "unknown").write_bytes(b"extra")
    if change == "grader":
        (resources / "Grader.pyz").write_bytes(b"modified")
    if change == "symlink":
        target.unlink()
        target.symlink_to(resources / paths[1])
    with pytest.raises(ValueError, match="검토 원본"):
        review._verify(resources, expected)


def test_unknown_setup_rejected_before_parsing_zip(tmp_path, monkeypatch):
    path = tmp_path.resolve() / "setup.zip"
    path.write_bytes(b"not a zip")
    monkeypatch.setattr(review, "SETUP", path)
    with pytest.raises(ValueError, match="검토 원본"):
        review._trial()


@pytest.mark.parametrize("change", ["payload", "notice", "reference"])
def test_grader_requires_original_payload_inventory_and_notice_hashes(tmp_path, change):
    archive = tmp_path.resolve() / "grader"
    notices = {f"notices/{i}": b"notice" for i in range(124)}
    pins = {name: sha256(body).hexdigest() for name, body in notices.items()}
    original = {"graders/arm64/" + key: value for key, value in pins.items()}
    inv = dict(os="linux", arch="arm64", notices=pins, notice_count=124, missing_notices=[],
               archive_sha256=sha256(b"payload").hexdigest())
    contents = {**notices, "inventory.json": json.dumps(inv), "python.tar": b"payload"}
    archive.write_bytes(_zip(contents))
    review._grader(archive, original)
    if change == "reference":
        original["graders/arm64/notices/0"] = "0" * 64
    else:
        contents["python.tar" if change == "payload" else "notices/0"] = b"changed"
        archive.write_bytes(_zip(contents))
    with pytest.raises(ValueError, match="검토 원본"):
        review._grader(archive, original)


def test_failed_notice_check_never_publishes_partial_output(tmp_path, monkeypatch):
    subject = {"group": "python", "name": "foo", "version": "1", "license": "MIT",
               "source": "foo.whl", "notices": ["one", "two"]}
    catalog = {"components": [subject], "notices": {"one": sha256(b"one").hexdigest(), "two": "0" * 64}}
    payload = _zip({"notices/components.json": json.dumps(catalog), "notices/one": b"one", "notices/two": b"two"})
    monkeypatch.setattr(review, "_trial", lambda: ZipFile(BytesIO(payload)))
    monkeypatch.setattr(review, "_sources", lambda trial: ({"foo.whl": "example"}, {"example": "a" * 64}))
    monkeypatch.setattr(review, "_verify", lambda *args: None)
    monkeypatch.setattr(review, "_grader", lambda *args: None)
    files = {"existing": b"unchanged"}
    with pytest.raises(ValueError, match="two"):
        review.collect(tmp_path, files)
    assert files == {"existing": b"unchanged"}


def test_no_guess_for_missing_declaration_or_shared_notice():
    item = dict(group="python", name="foo", version="", source="foo.whl", license="PSFL", notices=[])
    row = review._component(item, {"foo.whl": "example"}, {"example": "0" * 64}, [])
    assert not row["declared"] and "PSFL" in row["note"]
    assert len(row["issues"]) == 3
    item.update(group="grader", license="Debian 공통 원문")
    assert review._component(item, {"foo.whl": "example"}, {}, []) is None
    item.update(group="native", evidence={"supplier_scope": "excluded"})
    assert review._component(item, {"foo.whl": "example"}, {}, []) is None


@pytest.mark.skipif(not (RESOURCES.is_dir() and review.SETUP.is_file()), reason="Local reviewed app and Trial required")
def test_15_mac_app_and_trial_match():
    files = {}
    rows = review.collect(RESOURCES, files)
    assert Counter(r["group"] for r in rows) == {"mac-native": 39, "mac-python": 35, "mac-grader": 125}
    assert len({(r["group"], r["name"], r["version"]) for r in rows}) == len(rows)
    origins = {r["origin"] for r in rows}
    hashes = {name: sha256((RESOURCES / name).read_bytes()).hexdigest() for name in origins}
    for row in rows:
        assert row["evidence"] == hashes[row["origin"]]
        assert row["targets"] == ["mac-app"] and row["notices"] and row["version"]
        assert row["declared"] or row["issues"]
    node, = [r for r in rows if r["name"] == "Node.js"]
    assert node["origin"] == "Engine/Python/packages/playwright/driver/node"
    assert node["version"] == "26.15.0"
    assert node["evidence"] == "01664f317e265db40aafb46abcc7c3800fda6f315a07349219d9041da0722e8b"
    assert {r["version"] for r in rows if r["name"] == "CPython"} == {"3.12.14", "3.12.16"}
    assert len(files) == 186
    assert set(files) == {n for r in rows for n in r["notices"]}
    assert all(key == "notices/" + sha256(value).hexdigest() + ".txt" for key, value in files.items())
