"""The institution reads teaching inputs emitted by the actual Mac writer, never executes them."""
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import struct
import sys
from unittest.mock import Mock
import zipfile

import pytest

from autograde import assignment_admin as admin, python_term_archive as term

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import build_python_first_class as cafe
    from scripts.portal_trial import trial_storage as mac
finally:
    sys.path.pop(0)


def _zip(files, method=zipfile.ZIP_STORED):
    output = BytesIO()
    with zipfile.ZipFile(output, "w", compression=method) as archive:
        for name, raw in files.items():
            archive.writestr(name, raw)
    return output.getvalue()


def _draft(**fields):
    return admin._document(dict(language="python", mode="direct", **fields))


def _parts(doc=None, uploads=None, lesson=None, version=1, count=1):
    raw = cafe.encoded(doc if doc is not None else _draft())
    uploads = uploads or {}
    item = {"document": sha256(raw).hexdigest(), "uploads": {
        role: sha256(content).hexdigest() for role, content in uploads.items()
    }}
    if lesson is not None:
        item["lesson"] = lesson
    members = {f"{i}/problem.json": raw for i in range(count)}
    members.update({f"{i}/{key}.zip": data for i in range(count) for key, data in uploads.items()})
    members["manifest.json"] = cafe.encoded(dict(format=f"autograde.python.authoring.v{version}", items=[item] * count))
    return members


def _reject(raw):
    with pytest.raises(ValueError, match="학기 ZIP") as error:
        term.read_archive(raw)
    assert "PRIVATE" not in str(error.value)


def test_three_real_cafe_drafts_and_nested_python_files_round_trip():
    originals = [cafe.material(key)[:2] for key in cafe.TOPICS]
    raw = cafe.collection(originals)
    records = term.read_archive(raw)
    assert records == mac._records(BytesIO(raw), len(raw))
    assert [(doc, uploads) for doc, uploads, _, _ in records] == originals
    for _, uploads, metadata, lesson in records:
        assert lesson is None and set(uploads) == {"starter", "solution", "negative"}
        assert metadata["starter"]["files"] == ["README.md", "main.py"]
        assert metadata == admin._draft_uploads(uploads, "python")


def test_nested_legacy_zip_points_to_role_and_repair_without_source_text():
    raw = _zip(_parts(uploads={"solution": _zip({"main.py": b"PRIVATE"}, zipfile.ZIP_BZIP2)}))
    with pytest.raises(ValueError, match="1번째.*정답.*Deflate") as error:
        term.read_archive(raw)
    assert "PRIVATE" not in str(error.value)


@pytest.mark.parametrize("scheduled", [False, True])
def test_mac_snapshot_with_a_lesson_and_incomplete_drafts(monkeypatch, scheduled):
    # Use the pinned app writer, substituting only the rows it reads from SQLite.
    dates = dict(opens_at="2027-03-01T01:00:00Z", due_at="2027-03-01T02:00:00Z") if scheduled else {}
    docs = [_draft(title="시간표 실습", **dates),
            _draft(title="개별 과제", result_policy="after_deadline", due_at="2027-03-02T03:00:00Z"),
            _draft(title="작업 중")]
    rows = [(dict(draft_id=f"d{i}", revision=1, published_assignment_id=None, description_version=0,
                  extended=None, selection_key="plan:01-studio" if i == 0 else None), doc)
            for i, doc in enumerate(docs)]
    monkeypatch.setattr(mac._native, "_rows", lambda *_: rows)
    connection = Mock()
    connection.execute.return_value = []
    stream = BytesIO()
    mac._native._snapshot(connection, "demo", "", stream)
    records = term.read_archive(stream.getvalue())
    assert records == mac._records(BytesIO(stream.getvalue()), len(stream.getvalue()))
    assert [doc for doc, _, _, _ in records] == docs
    assert [slot for _, _, _, slot in records] == ["01-studio", None, None]


def test_partial_role_order_max_items_and_size(monkeypatch):
    starter = admin._archive_files({"main.py": b"unfinished =", "docs/help.txt": b"TODO"})
    raw = _zip(_parts(uploads={"starter": starter}, count=100))
    result = term.read_archive(raw)
    assert len(result) == 100
    assert result[-1][1] == {"starter": starter}
    _reject(_zip(_parts(count=101)))
    assert term.MAX_TERM_BYTES == 64 << 20
    monkeypatch.setattr(term, "MAX_TERM_BYTES", len(raw) - 1)
    _reject(raw)


@pytest.mark.parametrize("options", [
    {"count": 0}, {"version": 4}, {"version": 3}, {"lesson": "01-studio"},
    {"lesson": "PRIVATE", "version": 2}, {"lesson": "01-studio", "version": 2, "count": 2},
    {"doc": _draft(due_at="2027-03-01T01:00:00Z")},
    {"doc": _draft(opens_at="2027-03-01T01:00:00Z"), "version": 2, "lesson": "01-studio"},
    {"doc": admin._document({"language": "cpp"})}, {"doc": _draft() | {"platform": "windows"}},
    {"doc": _draft() | {"tests": [{"PRIVATE": 3}]}}, {"doc": _draft() | {"due_at": "PRIVATE"}},
    {"uploads": {"grades": b"PRIVATE"}}, {"uploads": {"starter": b"PRIVATE"}},
])
def test_invalid_or_inconsistent_records_are_never_imported(options):
    _reject(_zip(_parts(**options)))


@pytest.mark.parametrize("raw", [None, b"", b"PRIVATE", "text", b"PK\x05\x06" + bytes(18)])
def test_not_a_term_zip(raw):
    _reject(raw)


@pytest.mark.parametrize("files", [
    {"main.py": b"ok", "../PRIVATE.txt": b"x"}, {"PRIVATE.py": b"x"},
    {"main.py": b"ok", "PRIVATE.exe": b"x"}, {"main.py": b"\xff"},
    {"main.py": b"a" * (512 * 1024 + 1)}, {"main.py": b"a", "MAIN.py": b"b"},
])
def test_even_correctly_hashed_student_bundles_must_meet_python_upload_rules(files):
    _reject(_zip(_parts(uploads={"starter": _zip(files)})))


def test_role_methods_match_web_import_and_files_must_be_regular():
    role = _zip({"main.py": b"x"}, zipfile.ZIP_BZIP2)
    _reject(_zip(_parts(uploads={"solution": role})))
    link = zipfile.ZipInfo("0/problem.json")
    link.external_attr = 0o120777 << 16
    files = _parts()
    files[link] = files.pop("0/problem.json")
    _reject(_zip(files))


def test_reject_noncanonical_json_mismatched_hashes_and_unlisted_entries():
    files = _parts(uploads={"negative": _zip({"main.py": b"code"})})
    _reject(_zip(files | {"1/PRIVATE.txt": b"x"}))
    _reject(_zip(files, zipfile.ZIP_DEFLATED))
    _reject(_zip(files) + b"PRIVATE")
    corrupted = bytearray(_zip(files))
    corrupted[14] ^= 1  # Local CRC differs from the central index.
    _reject(bytes(corrupted))
    _reject(_zip(files | {"0/negative.zip": _zip({"main.py": b"changed"})}))
    _reject(_zip(files | {"0/problem.json": cafe.encoded(_draft(title="changed"))}))
    _reject(_zip(files | {"manifest.json": files["manifest.json"] + b" "}))
    for body in (files["0/problem.json"] + b" ", b'{"title":"PRIVATE",' + files["0/problem.json"][1:]):
        manifest = json.loads(files["manifest.json"])
        manifest["items"][0]["document"] = sha256(body).hexdigest()
        _reject(_zip(files | {"manifest.json": cafe.encoded(manifest), "0/problem.json": body}))


def test_bound_directory_before_zipfile_indexes_it_even_with_a_forged_entry_count(monkeypatch):
    over = _zip({str(i): b"x" for i in range(402)})
    forged = bytearray(_zip(_parts() | {"extra": b"x"}))
    struct.pack_into("<HH", forged, len(forged) - 14, 2, 2)
    nested = _zip(_parts(uploads={"starter": _zip({f"{i}.md": b"x" for i in range(1001)})}))
    factory = Mock(wraps=zipfile.ZipFile)
    monkeypatch.setattr(zipfile, "ZipFile", factory)
    _reject(over)
    _reject(bytes(forged))
    factory.assert_not_called()
    _reject(nested)
    assert factory.call_count == 1  # Only the outer ZIP was indexed.
