"""Keep the official review independent of nearby unapproved ZIPs and other editions."""
import json
import os
from io import BytesIO
from pathlib import Path
import sys
from zipfile import ZIP_DEFLATED, ZIP_STORED, ZipFile

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import institution_feedback_release as release
finally:
    sys.path.pop(0)


@pytest.fixture
def handoff(tmp_path, monkeypatch, request):
    version = getattr(request, "param", release.RELEASE)
    root = tmp_path / "kit"
    names = list(release.FILES) + [f"reference/{i}.json" for i in range(16)]
    if version == release.GUIDED:
        names.extend(("faculty/workshop.html", "check-files.html"))
    lines = []
    for name in names:
        name = name.replace(release.RELEASE, version)
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        data = ("test:" + name).encode()
        path.write_bytes(data)
        lines.append(release.digest(data) + "  " + name + "\n")
    manifest = "".join(lines).encode()
    (root / "SHA256SUMS").write_bytes(manifest)
    pin = {release.RELEASE: "MANIFEST", release.FOLLOWUP: "FOLLOWUP_MANIFEST",
           release.GUIDED: "GUIDED_MANIFEST"}[version]
    monkeypatch.setattr(release.browser, pin, release.digest(manifest))
    return root


@pytest.mark.skipif(os.name != "posix", reason="POSIX release-builder input")
def test_delivery_is_pinned_before_inspection(handoff):
    entries, items = release.verify(handoff)
    assert len(entries) == 22 and len(items) == 6
    for path, item in items.items():
        raw = release.source(handoff, entries, path)
        assert item["size"] == len(raw) and item["sha256"] == release.digest(raw)
        assert (item["kind"] == "student") == (path == release.browser.STUDENT)
    (handoff / release.browser.DEMO).write_bytes(b"a different demo")
    with pytest.raises(ValueError, match="도중"):
        release.source(handoff, entries, release.browser.DEMO)


@pytest.mark.skipif(os.name != "posix", reason="POSIX release-builder input")
@pytest.mark.parametrize("handoff", [release.FOLLOWUP], indirect=True)
def test_followup_verifies_only_its_release_and_labels_all_catalog_entries(handoff):
    with pytest.raises(ValueError, match="SHA256SUMS"):
        release.verify(handoff)
    with pytest.raises(ValueError, match="기관 평가판"):
        release.verify(handoff, release="R10.49.16-preview")
    entries, items = release.verify(handoff, release=release.FOLLOWUP)
    assert len(entries) == 22 and len(items) == 6
    assert set(items) == {name.replace(release.RELEASE, release.FOLLOWUP) for name in release.FILES}
    assert [name for name in items if items[name]["kind"] == "student"] == [release.browser.STUDENT]
    page = release.files_page(items, release=release.FOLLOWUP).decode()
    assert release.RELEASE not in page and release.FOLLOWUP in page
    assert all(name in page for name in items)
    with pytest.raises(ValueError, match="배포 확인"):
        release.files_page(items, release="<script>")
    (handoff / release.browser.ROOM).write_bytes(b"older archive")
    with pytest.raises(ValueError, match="검수 대상"):
        release.verify(handoff, release=release.FOLLOWUP)


@pytest.mark.skipif(os.name != "posix", reason="POSIX release-builder input")
@pytest.mark.parametrize("case", ["extra", "missing", "swapped", "manifest", "linked", "alias", "hardlink"])
@pytest.mark.parametrize("handoff", [release.RELEASE, release.FOLLOWUP, release.GUIDED], indirect=True)
def test_changed_or_aliased_input_cannot_publish(handoff, case):
    public = handoff / release.browser.STUDENT
    alternative = handoff.parent / "another"
    version = next(v for v in (release.RELEASE, release.FOLLOWUP, release.GUIDED)
                   if (handoff / release.browser.DEMO.replace(release.RELEASE, v)).is_file())
    if case == "extra":
        (handoff / "abandoned").mkdir()
    elif case == "missing":
        public.unlink()
    elif case == "swapped":
        public.write_bytes((handoff / release.browser.DEMO.replace(release.RELEASE, version)).read_bytes())
    elif case == "manifest":
        with (handoff / "SHA256SUMS").open("ab") as stream:
            stream.write(b"\n")
    elif case == "hardlink":
        os.link(public, alternative)
    else:
        original = public if case == "linked" else public.parent
        original.rename(alternative)
        original.symlink_to(alternative)
    with pytest.raises((ValueError, release.offline.Stop)):
        release.verify(handoff, release=version)


@pytest.mark.parametrize("handoff", [release.GUIDED], indirect=True)
def test_guided_files_use_the_student_copy_inside_the_verified_instructor_zip(handoff):
    entries, items = release.verify(handoff, release=release.GUIDED)
    assert len(entries) == 24 and len(items) == 6
    with pytest.raises(ValueError):
        release.verify(handoff, release=release.FOLLOWUP)
    student = handoff / release.browser.STUDENT
    demo = handoff / release.browser.DEMO.replace(release.RELEASE, release.GUIDED)
    with ZipFile(demo, "w") as archive:
        archive.writestr("private.txt", b"never share")
        archive.writestr(release.browser.STUDENT, student.read_bytes())
    page = release.guided_files_page(handoff).decode()
    assert "수업 시연으로 돌아가기" in page and release.GUIDED in page and release.RELEASE not in page
    assert "never share" not in page and release.digest(demo.read_bytes()) in page
    assert '"offset": ' + str(demo.read_bytes().index(student.read_bytes())) in page
    (handoff / "other.zip").write_bytes(b"unexpected")
    with pytest.raises(ValueError, match="여섯"):
        release.guided_files_page(handoff)
    (handoff / "other.zip").unlink()
    student.write_bytes(b"teacher")
    with pytest.raises(ValueError, match="학생용"):
        release.guided_files_page(handoff)


def test_student_range_is_a_verified_copy_not_a_filename_lookup():
    def make(data, coding=ZIP_STORED):
        stream = BytesIO()
        with ZipFile(stream, "w", compression=coding) as archive:
            archive.writestr("private.txt", b"hidden")
            archive.writestr(release.browser.STUDENT, data)
        return stream.getvalue()
    student = b"approved practice"
    raw = make(student)
    start = release.student_range(raw, student)
    assert raw[start:start + len(student)] == student
    for invalid in (make(b"x"*len(student)), make(student, ZIP_DEFLATED)):
        with pytest.raises(ValueError):
            release.student_range(invalid, student)
    page = release.files_page({"x": {"label": "</script><script>unexpected()"}})
    assert b"@ARCHIVES@" not in page and b"</script><script>unexpected()" not in page


def test_target_lists_exclude_other_architectures_and_wrong_editions():
    labels = [f"{ed} · {system}" for ed in release.packages.EDITIONS.values()
              for system in release.packages.SYSTEMS.values()]
    rows = ["브라우저 실습", "Linux 채점기 · arm64", "Linux 채점기 · amd64", *labels]
    entries = [dict(name=t, version="1", targets=[t], group="browser", evidence="1" * 64, origin="",
                    declared="", note="", notices=[], issues=["manual review"]) for t in rows]
    transfers = {f"{ed}/{system}.zip": "2"*64 for ed in release.packages.EDITIONS
                 for system in release.packages.SYSTEMS}
    report = dict(release=release.RELEASE, sha256sums="1"*64, components=entries, dependency_archives=transfers)
    files = release.targets(report)
    assert len(files) == 8
    for ed, label in release.packages.EDITIONS.items():
        for system, platform in release.packages.SYSTEMS.items():
            folder = f"targets/{ed}/{system}/"
            expected = ["브라우저 실습", "Linux 채점기 · " + system.split("-")[1], label + " · " + platform]
            assert [part["name"] for part in json.loads(files[folder+"software.cdx.json"])["components"]] == expected
            assert len(files[folder+"issues.csv"].decode("utf-8-sig").splitlines()) == 4
    entries.pop()
    with pytest.raises(ValueError, match="명세"):
        release.targets(report)
