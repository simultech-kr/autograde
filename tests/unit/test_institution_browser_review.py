"""Test delivery-only copies and compressed classroom content without a real distribution."""
from base64 import b64encode
import gzip
from io import BytesIO
import json
import os
from pathlib import Path
import sys
from zipfile import ZipFile

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import institution_browser_review as reader
finally:
    sys.path.pop(0)


pytestmark = pytest.mark.skipif(os.name != "posix", reason="Offline verification requires POSIX")
handoff, review, portal = reader.handoff, reader.review, reader.portal
digest = portal.digest
ROOM = f"room/Autograde-Field-{handoff.RELEASE}.zip"
CAFE = "Autograde-Cafe.html"
TITLES = [{"title": str(i)} for i in range(14)]


def _zipped(files):
    output = BytesIO()
    with ZipFile(output, "w") as bundle:
        for name, data in files.items():
            bundle.writestr(name, data)
    return output.getvalue()


def _block(key, data):
    return f'<script type="application/json" id="{key}">{json.dumps(data)}</script>'.encode()


def _room(packed, titles=TITLES):
    return (_block("licenses", titles) + b'<script type="application/octet-stream" id="bundle">'
            + b64encode(packed) + b'</script><script>const TEMPLATE_HASH="' + digest(packed).encode() + b'";</script>')


@pytest.fixture
def sample(tmp_path, monkeypatch):
    root = tmp_path.resolve()
    for directory in ("student", "room", "instructor-only", "preview"):
        (root / directory).mkdir()
    preview = "preview/" + CAFE
    cafe = b"student"
    (root / preview).write_bytes(cafe)
    (root / handoff.CAFE_ZIP).write_bytes(portal.delivery._pack_preview({CAFE: cafe}))
    monkeypatch.setitem(review.APPROVED_EDITIONS[handoff.RELEASE], "cafe", (preview, len(cafe), digest(cafe)))
    monkeypatch.setattr(portal, "FULL_DIGEST", portal.canonical(TITLES))
    monkeypatch.setitem(portal.NOTICES, "verify_runtime", lambda data: None)
    monkeypatch.setattr(review.lineage.lab, "_embedded", lambda data: None)
    runtime = dict(notices=TITLES, worker="ok", bridge="ok", assets={})
    original = b"stock"
    stock = _zipped({review.PAGE: original})
    monkeypatch.setattr(portal.kit, "LAB_SHA256", digest(stock))
    monkeypatch.setattr(portal.kit, "PAGE_SHA256", digest(original))

    def write(room, lab=stock):
        data = _zipped({"START.html": room, Path(portal.kit.LAB).name: lab})
        (root / ROOM).write_bytes(data)
        monkeypatch.setitem(handoff.SUPPORT, ROOM, (len(data), digest(data)))

    write(_room(gzip.compress(_block("runtime", runtime))))
    report = dict(components=portal.components(runtime), notices=TITLES, pages=[], distribution=[], server_templates={})
    for role, path in (("student", "student/decimal.zip"), ("cafe", preview),
                       ("teaching", "teacher.zip"), ("institution", "kits.zip")):
        report["distribution"].append(dict(role=role, name=path, sha256=digest(path.encode())))
    for role, inner in (("student", review.PAGE), ("cafe", CAFE), ("teaching", "practice.html"),
                        ("teaching", "MAKE-LESSON.html")):
        if role == "teaching":
            (root / "instructor-only" / inner).write_bytes(inner.encode())
        report["pages"].append(dict(role=role, location=inner, page_sha256=digest(inner.encode()),
                                    title=inner, notices=14))
    for edition in ("standard", "google"):
        report["pages"].append(dict(role="institution", title=edition, edition=edition, notices=9,
                                    location="stock", page_sha256=digest(original)))
        report["server_templates"][edition] = dict(wheel_file="server.whl", supplemental_file="extra.json",
                                                   supplemental_file_sha256=digest(b"extra"))
    monkeypatch.setattr(review, "inspect", lambda *args: (report, {}))
    return root, runtime, write


def test_paths_distinguish_delivery_files_room_and_separate_server_supplements(sample):
    root, _, _ = sample
    rows = reader.collect(root)
    assert len({(r["path"], r["inner"]) for r in rows}) == len(rows) == 14
    assert [r["notices"] for r in rows if r["path"] == ROOM] == [14, 14, 9]
    assert [r["notices"] for r in rows if r["path"] == "kits.zip"] == [9, 5, 9, 5]
    for row in rows:
        if row["path"] in (ROOM, handoff.CAFE_ZIP):
            assert row["sha256"] == digest((root / row["path"]).read_bytes())
            assert row["sha256"] != row["payload_sha256"]


@pytest.mark.parametrize("name", [handoff.CAFE_ZIP, "instructor-only/practice.html",
                                  "instructor-only/MAKE-LESSON.html", ROOM])
def test_copy_change_cannot_hide_behind_verified_preview_or_instructor_package(sample, name):
    root, _, _ = sample
    (root / name).write_bytes(b"changed")
    with pytest.raises(ValueError):
        reader.collect(root)


@pytest.mark.parametrize("fault", ["room", "seat", "worker", "stock", "pin", "duplicate", "tail", "broken"])
def test_reviewed_outer_pin_does_not_replace_room_comparison(sample, fault):
    root, runtime, write = sample
    if fault == "seat":
        runtime["notices"] = TITLES[:9]
    if fault == "worker":
        runtime["worker"] = "changed"
    packed = gzip.compress(_block("runtime", runtime))
    if fault == "tail":
        packed += gzip.compress(b"extra")
    if fault == "broken":
        packed = b"corrupt"
    room = _room(packed, TITLES[::-1] if fault == "room" else TITLES)
    if fault == "pin":
        room = room.replace(digest(packed).encode(), b"0" * 64)
    if fault == "duplicate":
        room += _block("licenses", TITLES)
    if fault == "stock":
        write(room, b"unexpected")
    else:
        write(room)
    with pytest.raises(ValueError):
        reader.collect(root)


def test_template_decompression_has_a_hard_output_limit(monkeypatch):
    monkeypatch.setattr(reader, "_MAX_HTML", 128)
    assert reader._seat(_room(gzip.compress(b"x" * 128))) == b"x" * 128
    with pytest.raises(ValueError):
        reader._seat(_room(gzip.compress(b"x" * 129)))
