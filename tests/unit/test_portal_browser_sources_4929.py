"""Offline comparison must bind current handouts, not a prior release's good result."""
from base64 import b64encode
from io import BytesIO
from pathlib import Path
import json
from zipfile import ZipFile

import pytest

from scripts import portal_browser_sources_4929 as check


def _zip(files):
    result = BytesIO()
    with ZipFile(result, "w") as z:
        for name, raw in files.items():
            z.writestr(name, raw)
    return result.getvalue()


@pytest.fixture()
def source(tmp_path, monkeypatch):
    folder = tmp_path.resolve() / "classroom"
    for name, (role, base, _, _) in check.CATALOG.packages.items():
        raw = role.encode()
        target = folder / base / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(raw)
        monkeypatch.setitem(check.CATALOG.packages, name, (role, base, len(raw), check.digest(raw)))
    return folder


@pytest.mark.parametrize("name", [check.CATALOG.instructor, check.intake.STUDENT, check.intake.UPDATE])
def test_verifies_all_three_handoffs_before_opening_any_container(source, monkeypatch, name):
    def refuse(*args):
        pytest.fail("read an unpinned ZIP")
    monkeypatch.setattr(check, "ZipFile", refuse)
    role, base, _, _ = check.CATALOG.packages[name]
    file = source / base / name
    file.write_bytes(role.upper().encode())
    with pytest.raises(ValueError, match="원본"):
        check.inspect(source)
    file.unlink()
    original = source.parent / "outside"
    original.write_bytes(role.encode())
    file.symlink_to(original)
    with pytest.raises(ValueError, match="원본"):
        check.inspect(source)


def test_current_release_has_no_other_delivery_targets():
    assert check.RELEASE == "R10.49.29"
    assert set(check.CATALOG.versions.values()) == {check.RELEASE}
    assert set(check.CATALOG.packages) == {check.CATALOG.instructor, check.intake.UPDATE, check.intake.STUDENT}
    assert check.intake.OPERATIONS not in check.CATALOG.packages
    assert check.digest(check.REFERENCE.read_bytes()) == check.PRIOR_PROOF


@pytest.mark.parametrize("error", ["missing", "mixed-student", "stale-notices", "wrong-release", "approved", "ok"])
def test_embedded_inventory_and_separate_student_must_match(monkeypatch, error):
    proof = dict(release="unrelated" if error == "wrong-release" else check.faculty.WORKSHOP_RELEASE,
                 runtime_match=True, status="pending", pages=[], **check.FLAGS)
    proof["production_approved"] = error == "approved"
    notices = _zip({"inventory.json": json.dumps(proof).encode()})
    pages = {"lab/" + name: b"example" for name in (check.faculty.PRACTICE, *check.faculty.PINS)}
    if error != "missing":
        pages["lab/Browser-Notices.zip"] = b"other" if error == "stale-notices" else notices

    def rebuild(files, **kwargs):
        assert kwargs == dict(review_points=True, guided=True, workshop=True)
        assert files[check.faculty.STUDENT] == b"example"
        return notices
    monkeypatch.setattr(check.faculty, "review", rebuild)
    demo = _zip(pages)
    if error == "ok":
        inventory, report = check._professor(demo, b"example")
        assert inventory == proof and report["sha256"] == check.digest(demo)
        assert report["notices_archive_sha256"] == check.digest(notices)
    else:
        with pytest.raises(ValueError):
            check._professor(demo, b"other" if error == "mixed-student" else b"example")


@pytest.mark.parametrize("error", ["missing", "mixed", "notice", "runtime", "wheel", "page", "lock", "ok"])
def test_both_server_editions_and_wheel_supplements_are_required(error, monkeypatch):
    fixtures = dict(standard=b"standard", google=b"google")
    archives = {f"server/{edition}.tar.gz": raw for edition, raw in fixtures.items()}
    if error == "mixed":
        archives["server/google.tar.gz"] = fixtures["standard"]
    if error == "missing":
        del archives["server/google.tar.gz"]
    inventory = {"notices": [1], "components": [2]}
    monkeypatch.setattr(check, "PORTAL", {edition: check.digest(raw) for edition, raw in fixtures.items()})

    def inspect(raw, edition):
        assert raw == fixtures[edition]
        drift = error if edition == "google" else "ok"
        src = dict(archive_sha256=check.digest(raw), page_sha256="other" if drift == "page" else "same",
                   wheel_sha256="other" if drift == "wheel" else "same")
        return src, [3] if drift == "notice" else [1], [4] if drift == "runtime" else [2]

    def locks(raw, edition):
        if edition == "google" and error == "lock":
            raise ValueError("changed locks")
        return {"server-requirements.txt": raw}

    monkeypatch.setattr(check.opening, "_browser", inspect)
    monkeypatch.setattr(check.opening.browser, "notice_files", lambda notices: (notices, {}))
    monkeypatch.setattr(check.opening, "_locks", locks)
    if error != "ok":
        with pytest.raises(ValueError):
            check._servers(_zip(archives), inventory)
    else:
        report = check._servers(_zip(archives), inventory)
        assert set(report) == set(fixtures)
        assert report["google"]["locks"] != report["standard"]["locks"]


@pytest.mark.parametrize("error", ["lineage", "tree", "notices", "changed-text", "missing", "paths", "marker", "ok"])
def test_source_lineage_cannot_be_transferred_to_unrelated_runtime(tmp_path, monkeypatch, error):
    reference = json.loads(check.REFERENCE.read_bytes())
    tree = reference["runtime_tree_sha256"]
    notices = [dict(key=k, sha256=v["notice_sha256"]) for k, v in reference["pending"].items()]
    notices += [dict(key=str(index), sha256="example") for index in range(14 - len(notices))]
    inventory = dict(components=list(range(5)), notices=notices, upstream=dict(tree_sha256=tree),
                     notices_sha256=reference["notices_sha256"])
    paths = [b"system/lib/compiler-rt/" + x.encode() for x in reference["verified_compiler_paths"]]
    markers = [value.encode() for value in check.lineage.MARKERS.values()]
    if error == "lineage":
        other = tmp_path.resolve() / "unverified.json"
        other.write_bytes(check.REFERENCE.read_bytes() + b" ")
        monkeypatch.setattr(check, "REFERENCE", other)
    if error == "tree":
        inventory["upstream"]["tree_sha256"] = ""
    if error == "notices":
        inventory["notices_sha256"] = ""
    if error == "changed-text":
        notices[0]["sha256"] = ""
    if error == "missing":
        notices.pop()
    if error == "paths":
        paths[0] = paths[1]
    if error == "marker":
        markers.pop()
    wasm = b"\x00".join([*paths, *markers, b""])
    monkeypatch.setattr(check.faculty, "_student", lambda data: data)
    monkeypatch.setattr(check.opening.browser, "block",
                        lambda page, name: {"assets": {"pyodide.asm.wasm": b64encode(wasm)}})
    monkeypatch.setattr(check.lineage.upstream.lab, "_embedded", lambda _: tree)
    if error != "ok":
        with pytest.raises(ValueError):
            check._sources(b"student", inventory)
    else:
        assert check._sources(b"student", inventory) == reference


def test_report_binds_all_roles_and_never_overwrites_or_elevates(source, monkeypatch):
    notices = [{"key": "public"}]
    inventory = dict(components=[1], upstream=dict(tree_sha256="tree"), notices=notices,
                     notices_sha256="notices", python="test", pyodide="test")
    monkeypatch.setattr(check, "_professor", lambda payload, student: (inventory, {"pages": []}))
    monkeypatch.setattr(check, "_servers", lambda payload, inventory: {})
    monkeypatch.setattr(check, "_sources", lambda student, inventory: {"pending": {"review": True}})
    output = source.parent / "browser-sources.json"
    with pytest.raises(ValueError, match="밖"):
        check.build(source, source / output.name)
    assert check.build(source, output) == check.build(source, output, check=True)
    got = json.loads(output.read_bytes())
    assert got["release"] == check.RELEASE
    assert set(got["packages"]) == {"instructor", "institution", "student"}
    assert list(got["professor"]) == [check.RELEASE]
    assert got["source_review"]["pending"] and got["signed"] is False
    assert all(got[k] is False for k in check.FLAGS)
    assert bytes(source) not in output.read_bytes()
    with pytest.raises(FileExistsError):
        check.build(source, output)
    output.write_bytes(output.read_bytes().replace(b'"production_approved": false', b'"production_approved": true'))
    with pytest.raises(ValueError, match="다릅니다"):
        check.build(source, output, check=True)


def test_sibling_folder_works_without_accepting_a_symlink(tmp_path, monkeypatch):
    folder = tmp_path.resolve()
    checkout, output = folder / "checkout", folder / "output"
    checkout.mkdir()
    output.mkdir()
    alias = checkout / "alias"
    alias.symlink_to(output, target_is_directory=True)
    monkeypatch.chdir(checkout)
    assert check._path(Path("../output")) == output
    with pytest.raises(ValueError):
        check._path(alias)
    with pytest.raises(ValueError):
        check._path(alias / ".." / "report.json")
