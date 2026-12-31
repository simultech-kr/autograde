"""The classroom handoff has both standalone and repackaged browser runtimes."""
from base64 import b64encode
import gzip
from io import BytesIO
import json
import os
from pathlib import Path
import sys
import tarfile
from zipfile import ZipFile

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import institution_feedback_browser as exam
finally:
    sys.path.pop(0)


pytestmark = pytest.mark.skipif(os.name != "posix", reason="Requires POSIX file checks")
portal = exam.portal
digest = exam.digest
ITEMS = [{"title": str(i)} for i in range(14)]
VERSIONS = [exam.RELEASE, exam.FOLLOWUP, exam.GUIDED]


def _zip(files):
    stream = BytesIO()
    with ZipFile(stream, "w") as archive:
        for key, data in files.items():
            archive.writestr(key, data)
    return stream.getvalue()


def _block(name, data):
    return f'<script type="application/json" id="{name}">{json.dumps(data)}</script>'.encode()


def _page(marker, worker="correct", notices=ITEMS):
    return _block(marker, dict(worker=worker, bridge="", assets={}, notices=notices))


def _server(stock, wheel_matches=True):
    supplement = json.dumps(ITEMS[9:]).encode()
    wheel = _zip({portal.STUDIO_NOTICES: supplement if wheel_matches else b"[]"})
    result = BytesIO()
    with tarfile.open(fileobj=result, mode="w:gz") as archive:
        files = {portal.kit.LAB: stock, "src/" + portal.STUDIO_NOTICES: supplement, portal.WHEEL: wheel}
        for path, data in files.items():
            member = tarfile.TarInfo("Autograde-Institution-Python/source/" + path)
            member.size = len(data)
            archive.addfile(member, BytesIO(data))
    return result.getvalue()


@pytest.fixture
def delivery(tmp_path, monkeypatch):
    root = tmp_path.resolve()
    # Substitute tiny runtime assets but still inspect the archives, notice
    # lists, embedded HTML data and both real tar -> wheel paths.
    monkeypatch.setitem(portal.NOTICES, "verify_runtime", lambda data: None)
    monkeypatch.setitem(portal.NOTICES, "extra_notices", lambda: ITEMS[9:])
    monkeypatch.setattr(portal, "FULL_DIGEST", portal.canonical(ITEMS))
    monkeypatch.setattr(exam.review.lineage.lab, "_embedded", lambda data: "tree")
    monkeypatch.setattr(portal, "notice_files", lambda items: (items, {"original": b"text"}))
    original = _page("data", notices=ITEMS[:9])
    stock = _zip({exam.review.PAGE: original})
    monkeypatch.setattr(portal.kit, "LAB_SHA256", digest(stock))
    monkeypatch.setattr(portal.kit, "PAGE_SHA256", digest(original))

    def make(*, changed_demo="", changed_both="", wheel="", room_items=ITEMS, other_student_file=False,
             release=exam.RELEASE, workshop_items=ITEMS, omit_workshop_copy=False):
        public = {exam.review.PAGE: _page("data")}
        if other_student_file:
            public["another.html"] = b"extra"
        files = {exam.STUDENT: _zip(public), **dict.fromkeys(exam.INSTRUCTOR, _page("runtime"))}
        if release == exam.GUIDED:
            files[exam.WORKSHOP] = _page("runtime", notices=workshop_items)
        if changed_both:
            files[changed_both] = _page("runtime", worker="different")
        packaged = dict(files)
        if changed_demo:
            packaged[changed_demo] += b" "
        if omit_workshop_copy:
            del packaged[exam.WORKSHOP]
        files[exam.DEMO] = _zip(packaged)
        seat = gzip.compress(_page("runtime"))
        room = (_block("licenses", room_items) + b'<script type="application/octet-stream" id="bundle">'
                + b64encode(seat) + b'</script><script>const TEMPLATE_HASH="' + digest(seat).encode()
                + b'";</script>')
        files[exam.ROOM] = _zip({"START.html": room, Path(portal.kit.LAB).name: stock})
        files[exam.INSTALLER] = _zip({ed + "/" + portal.KIT_NAME: _server(stock, ed != wheel)
                                     for ed in ("standard", "google")})
        files = {key.replace(exam.RELEASE, release): value for key, value in files.items()}
        for name, data in files.items():
            (root / name).parent.mkdir(parents=True, exist_ok=True)
            (root / name).write_bytes(data)
        manifest = "".join(f"{digest(v)}  {k}\n" for k, v in sorted(files.items())).encode()
        (root / "SHA256SUMS").write_bytes(manifest)
        attr = {exam.RELEASE: "MANIFEST", exam.FOLLOWUP: "FOLLOWUP_MANIFEST", exam.GUIDED: "GUIDED_MANIFEST"}[release]
        monkeypatch.setattr(exam, attr, digest(manifest))
        return root

    return make


def test_paths_and_fingerprints_are_for_the_actual_container_and_nested_page(delivery):
    root = delivery()
    rows, review, texts = exam.collect(root)
    assert review["notices"] == ITEMS and texts["original"] == b"text"
    assert len(rows) == len({(r["path"], r["inner"]) for r in rows}) == 15
    assert [r["notices"] for r in rows if r["path"] == exam.INSTALLER] == [9, 5, 9, 5]
    assert [r["notices"] for r in rows if r["path"] == exam.ROOM] == [14, 14, 9]
    by_path = {r["path"]: r for r in rows}
    for row in rows:
        assert row["sha256"] == digest((root / row["path"]).read_bytes())
        if row["path"] == exam.DEMO:
            direct = by_path[row["inner"].split("!/")[0]]
            assert row["payload_sha256"] == direct.get("payload_sha256", direct["sha256"])


@pytest.mark.parametrize("version,other", [(a, b) for a in VERSIONS for b in VERSIONS if a != b])
def test_requested_release_selects_its_own_manifest_and_all_three_archive_names(delivery, version, other):
    root = delivery(release=version)
    with pytest.raises(ValueError, match="SHA256SUMS"):
        exam.collect(root, release=other)
    with pytest.raises(ValueError, match="기관 평가판"):
        exam.collect(root, release="../R10.49.16")
    rows, review, texts = exam.collect(root, release=version)
    assert len(rows) == (17 if version == exam.GUIDED else 15)
    assert review["notices"] == ITEMS and texts["original"] == b"text"
    paths = {row["path"] for row in rows}
    assert (exam.WORKSHOP in paths) == (version == exam.GUIDED)
    for path in (exam.INSTALLER, exam.DEMO, exam.ROOM):
        assert path.replace(exam.RELEASE, version) in paths
        assert path.replace(exam.RELEASE, other) not in paths
    for row in rows:
        assert digest((root / row["path"]).read_bytes()) == row["sha256"]


def test_workshop_records_the_file_and_identical_instructor_zip_member(delivery):
    root = delivery(release=exam.GUIDED)
    rows, _, _ = exam.collect(root, release=exam.GUIDED)
    assert len({(r["path"], r["inner"]) for r in rows}) == 17
    direct, = [row for row in rows if row["path"] == "faculty/workshop.html"]
    nested, = [row for row in rows if row["inner"] == "faculty/workshop.html"]
    assert direct["notices"] == nested["notices"] == 14
    assert direct["sha256"] == digest((root / exam.WORKSHOP).read_bytes()) == nested["payload_sha256"]
    assert nested["path"] == exam.DEMO.replace(exam.RELEASE, exam.GUIDED)
    assert nested["sha256"] == digest((root / nested["path"]).read_bytes())
    (root / exam.WORKSHOP).write_bytes(b"other")
    with pytest.raises(ValueError, match="workshop.html"):
        exam.collect(root, release=exam.GUIDED)


@pytest.mark.parametrize("options", [
    {"changed_demo": exam.WORKSHOP}, {"omit_workshop_copy": True},
    {"changed_both": exam.WORKSHOP}, {"workshop_items": ITEMS[:9]}, {"workshop_items": ITEMS[::-1]},
])
def test_workshop_rejects_missing_copy_different_runtime_or_altered_notices(delivery, options):
    root = delivery(release=exam.GUIDED, **options)
    with pytest.raises(ValueError):
        exam.collect(root, release=exam.GUIDED)


@pytest.mark.parametrize("version", VERSIONS)
@pytest.mark.parametrize("name", [exam.DEMO, exam.STUDENT, *exam.INSTRUCTOR, exam.ROOM, exam.INSTALLER, "SHA256SUMS"])
def test_changed_file_rejected_before_nested_archive_read(delivery, name, version):
    root = delivery(release=version)
    (root / name.replace(exam.RELEASE, version)).write_bytes(b"other")
    with pytest.raises(ValueError):
        exam.collect(root, release=version)


@pytest.mark.parametrize("version", VERSIONS)
@pytest.mark.parametrize("name", [exam.STUDENT, *exam.INSTRUCTOR])
def test_each_demo_copy_must_equal_its_direct_source(delivery, name, version):
    with pytest.raises(ValueError, match="시연 ZIP"):
        exam.collect(delivery(changed_demo=name, release=version), release=version)


@pytest.mark.parametrize("version", VERSIONS)
@pytest.mark.parametrize("options", [
    {"changed_both": "faculty/instructor-only/START.html"},
    {"other_student_file": True}, {"wheel": "standard"}, {"wheel": "google"},
    {"room_items": ITEMS[::-1]},
])
def test_reviewed_outer_hash_is_not_a_substitute_for_runtime_and_supplement_checks(delivery, options, version):
    with pytest.raises(ValueError):
        exam.collect(delivery(**options, release=version), release=version)
