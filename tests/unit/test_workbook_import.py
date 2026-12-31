"""Real offline workbook exports and the institutional term import transaction."""
from base64 import b64decode
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from io import BytesIO
from itertools import product
import json
import shutil
import struct
import subprocess
from threading import Barrier
from zipfile import ZipFile
import zlib

import pytest

from autograde import python_term_archive as reader, python_term_import as transfer
from autograde.platform_state import PlatformConflict, PlatformNotFound
from scripts.score_workbook import build, handoff
from scripts.score_workshop import problems
from test_python_term_import import admin, COURSE, KEY, SOURCE, _counts, _import  # noqa: F401


@pytest.fixture(scope="module")
def rows():
    return [build.faculty._row(kind, n) for kind, values in problems.PARAMETERS.items() for n in values]


def test_private_allowlist_covers_the_reviewed_workbook_catalog(rows):
    assert len(reader._WORKBOOK_HASHES) == 22
    assert reader._WORKBOOK_HASHES == {
        f"{r['kind']}-{r['value']}": sha256(b64decode(r["instructor"])).hexdigest() for r in rows
    }


@pytest.fixture(scope="module")
def bundles(rows):
    if not shutil.which("node"):
        pytest.skip("Node.js required to exercise the actual workbook ZIP writer")
    choices = list(product(*([None, *values] for values in problems.PARAMETERS.values())))[1:]
    source = """
const {rows,choices} = JSON.parse(require("fs").readFileSync(0, "utf8"));
const payload = {rows}, selected = {}, location = {hash:""}, $ = () => ({});
""" + (build.HERE / "faculty.js").read_text(encoding="utf-8") + """
(async () => {
    for (const values of choices) {
        const picked = rows.filter(row => values[packKinds.indexOf(row.kind)] === row.value);
        console.log(Buffer.from(await instructorFiles(picked).arrayBuffer()).toString("base64"));
    }
})().catch(error => { console.error(error); process.exitCode = 1; });
"""
    output = subprocess.check_output(["node", "--input-type=commonjs", "-e", source], timeout=60,
                                     input=json.dumps(dict(rows=rows, choices=choices)).encode())
    return {c: b64decode(data, validate=True) for c, data in zip(choices, output.splitlines(), strict=True)}


@pytest.fixture(scope="module")
def pack(bundles):
    data = bundles[75, 80, 4]
    assert sha256(data).hexdigest() == handoff.INSTRUCTOR_PIN
    return data


def test_every_offline_workbook_combination_preserves_order_and_approved_identities(bundles):
    assert len(bundles) == 499
    for choices, data in bundles.items():
        records = reader.read_archive(data)
        expected = tuple(reader._WORKBOOK_HASHES[f"{kind}-{n}"] for kind, n in
                         zip(problems.PARAMETERS, choices, strict=True) if n is not None)
        assert records.digests == expected
        assert len(records) == len(expected)
        for doc, uploads, metadata, lesson in records:
            assert doc["language"] == "python" and not lesson
            assert set(uploads) == set(metadata) == {"starter", "solution", "negative"}


def _rewrite(pack, index, change):
    # Keep the original package layout and repair both CRCs. A rejection must
    # not rely on a broken ZIP checksum for tampered notes or grading data.
    with ZipFile(BytesIO(pack)) as archive:
        info = archive.infolist()[index]
        entries = archive.infolist()[:index]
        directory = archive.start_dir + sum(46 + len(e.filename) for e in entries)
        offset = info.header_offset + 30 + len(info.filename)
        edited = change(archive.read(info))
    assert len(edited) == info.file_size
    result = bytearray(pack)
    result[offset:offset+len(edited)] = edited
    for field in (info.header_offset + 14, directory + 16):
        struct.pack_into("<I", result, field, zlib.crc32(edited))
    return bytes(result)


def test_student_mixed_unreviewed_or_unsafe_archives_are_rejected_without_a_partial_write(admin, pack):
    with ZipFile(BytesIO(pack)) as archive:
        single = archive.read(archive.namelist()[1])
    with ZipFile(BytesIO(single)) as archive:
        student = archive.read("starter.zip")
    invalid = (
        student, single, pack + b"extra", pack[:-1],
        pack.replace(b"Autograde-Python-count", b"../grader-Python-count"),
        pack.replace(b"streak-80", b"count-750"),
        pack.replace(b"best-4", b"best-5"),
        _rewrite(pack, 0, lambda note: note.replace(b"75", b"85")),
        _rewrite(pack, 3, lambda raw: raw[:-1] + bytes([raw[-1] ^ 1])),
        _rewrite(pack, 3, lambda raw: student.ljust(len(raw), b" ")),
    )
    for content in invalid:
        with pytest.raises(ValueError, match="교수자용"):
            transfer.preview(admin, COURSE, content)
        with pytest.raises(ValueError, match="교수자용"):
            _import(admin, content, "0")
    assert not any(_counts(admin).values())


def test_preview_private_schedule_and_replay(admin, pack, bundles):
    review = transfer.preview(admin, COURSE, pack)
    assert not any(_counts(admin).values())
    assert review["workbook"] and review["sha256"] == handoff.INSTRUCTOR_PIN
    for item in review["items"]:
        assert item["test_count"] == 5 and item["public_count"] == item["practice_count"] == 3
        assert item["max_score"] == 100 and item["negative_score"] == 60
        assert item["complete"] and not item["blocked"] and not item["scheduled"]
    assert "solution" not in json.dumps(review) and "negative.py" not in json.dumps(review)
    for options in ({"confirmed": False}, {"review_sha256": sha256(bundles[80, 80, 4]).hexdigest()}):
        with pytest.raises(ValueError):
            _import(admin, pack, **options)
    assert not any(_counts(admin).values())
    schedule = "0@2099-03-02T09:00/2099-03-02T11:00,2@2099-03-09T09:00/2099-03-09T11:00"
    token = _import(admin, pack, "0,2", schedule=schedule)
    assert _import(admin, pack, "0,2", schedule=schedule) == token
    with pytest.raises(PlatformConflict):
        _import(admin, pack, "0,1")
    with pytest.raises(PlatformNotFound):
        transfer.receipt(admin, SOURCE, token)
    first, second = transfer.receipt(admin, COURSE, token)
    assert first["opens_at"].startswith("2099-03-02T00:")
    assert second["due_at"].startswith("2099-03-09T02:")
    assert not first["published"] and not second["published"]
    assert _counts(admin)["uploads"] == 6
    for draft in admin.list_drafts(COURSE):
        assert draft["visibility"] == "draft" and not draft["latest_check"]


def test_renamed_problem_is_still_blocked_across_overlapping_bundles_until_deleted(admin, pack, bundles):
    token = _import(admin, pack, "1")
    draft, = transfer.receipt(admin, COURSE, token)
    admin.update_draft(COURSE, draft["draft_id"], 1, title="다른 제목")
    overlap = bundles[None, 80, 5]
    assert [bool(i["blocked"]) for i in transfer.preview(admin, COURSE, overlap)["items"]] == [True, False]
    assert not any(i["blocked"] for i in transfer.preview(admin, SOURCE, overlap)["items"])
    with pytest.raises(PlatformConflict):
        _import(admin, overlap, "0,1", key=KEY + "-other")
    assert _counts(admin)["drafts"] == 1
    admin.delete_draft(COURSE, draft["draft_id"], 2)
    assert _import(admin, pack, "1") == token and transfer.receipt(admin, COURSE, token) == [None]
    assert not any(i["blocked"] for i in transfer.preview(admin, COURSE, overlap)["items"])
    new = _import(admin, overlap, "0,1", key=KEY + "-new")
    assert len(transfer.receipt(admin, COURSE, new)) == 2


def test_second_draft_disk_error_rolls_back_markers_and_all_uploads(admin, pack, monkeypatch):
    insert = admin._insert_draft

    def fail_on_second(db, *args, **kwargs):
        insert(db, *args, **kwargs)
        if db.execute("SELECT COUNT(*) FROM instructor_assignment_drafts").fetchone()[0] == 2:
            raise OSError("simulated disk failure")

    monkeypatch.setattr(admin, "_insert_draft", fail_on_second)
    with pytest.raises(OSError):
        _import(admin, pack)
    assert not any(_counts(admin).values())


def test_simultaneous_overlapping_imports_commit_only_one_bundle(admin, bundles):
    barrier = Barrier(2)

    def submit(input_pair):
        key, data = input_pair
        barrier.wait(timeout=10)
        try:
            return _import(admin, data, "0,1", key=key)
        except PlatformConflict:
            return None

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(submit, [(KEY, bundles[75, 80, None]), (KEY + "-other", bundles[None, 80, 4])]))
    assert results.count(None) == 1
    assert _counts(admin)["drafts"] == 2 and _counts(admin)["uploads"] == 6
