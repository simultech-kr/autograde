"""A Mac app's complete previous review is required before reusing external notice evidence."""
from hashlib import sha256
import importlib.util
import io
import json
from pathlib import Path
import stat
from zipfile import ZipFile, ZipInfo

import pytest


SPEC = importlib.util.spec_from_file_location(
    "component_continuity", Path(__file__).resolve().parents[2] / "scripts/semester_component_continuity.py")
audit = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(audit)


def package(entries):
    result = io.BytesIO()
    with ZipFile(result, "w") as out:
        for key, data in entries:
            info = ZipInfo(key)
            info.external_attr = (stat.S_IFREG | 0o600) << 16
            out.writestr(info, data)
    return result.getvalue()


def test_reports_are_stable_private_and_never_overwrite(tmp_path):
    target = tmp_path.resolve() / "comparison.json"
    body = dict(approvals=audit.FLAGS, label="교수자 앱")
    pin = audit._publish(target, body)
    assert pin == sha256(target.read_bytes()).hexdigest()
    assert json.loads(target.read_bytes()) == body
    assert "교수자 앱" in target.read_text(encoding="utf-8")
    assert audit._publish(target, dict(reversed(list(body.items()))), check=True) == pin
    with pytest.raises(ValueError):
        audit._publish(target, {})
    target.write_bytes(target.read_bytes().replace(b"false", b"true "))
    with pytest.raises(ValueError):
        audit._publish(target, body, check=True)


def test_only_known_unchanged_inputs_are_read(tmp_path, monkeypatch):
    fake = tmp_path.resolve() / "app.zip"
    fake.write_bytes(b"no archive")
    with pytest.raises(ValueError):
        audit._target(fake)
    target = audit.TARGETS["R10.22"]._replace(size=fake.stat().st_size)
    monkeypatch.setattr(audit, "TARGETS", {"R10.22": target})
    monkeypatch.setattr(audit, "ZipFile", lambda *_: pytest.fail("parsed unverified bytes"))
    with pytest.raises(ValueError, match="hash mismatch"):
        audit._app(fake, *audit._target(fake))
    monkeypatch.setattr(audit, "REVIEW_SIZE", fake.stat().st_size)
    with pytest.raises(ValueError, match="hash mismatch"):
        audit._review(fake)
    monkeypatch.setattr(audit, "TARGETS", {"R10.22": target, "other": target})
    with pytest.raises(ValueError):
        audit._target(fake)


@pytest.mark.parametrize("kind", ["added", "missing", "substitution", "incomplete"])
def test_comparison_requires_the_exact_approved_delta(kind):
    before = {"a": "old", "b": "keep"}
    after = {"a": "new", "b": "keep"}
    assert audit._compare(before, after, {"a"}) == dict(
        files=2, identical=1, changed={"a": {"before": "old", "after": "new"}})
    if kind == "added":
        after["c"] = "extra"
    elif kind == "missing":
        del after["b"]
    elif kind == "substitution":
        after["b"] = "altered"
    else:
        after["a"] = "old"
    with pytest.raises(ValueError):
        audit._compare(before, after, {"a"})


def test_nested_server_wheel_and_offline_files_are_checked():
    meta = audit.DIST + "METADATA"
    declaration = b"Metadata-Version: 2.4\nRequires-Dist: example"
    metadata = declaration + b"\n\nExample project"
    wheel = package([("autograde/feature.py", b"not executed"), (meta, metadata)])
    pin = sha256(wheel).hexdigest()
    key = audit.WHEEL.removeprefix(audit.SERVER)
    kit = {key: pin, "offline/third-party.whl": sha256(b"pkg").hexdigest()}

    def archive(entries):
        return package([(audit.KIT, json.dumps(entries)), (audit.WHEEL, wheel),
                        (audit.SERVER + "offline/third-party.whl", b"pkg")])

    members, code, headers = audit._nested(archive(kit), pin)
    assert members[audit.WHEEL] == pin and code["autograde/feature.py"] == sha256(b"not executed").hexdigest()
    assert headers == declaration and code[meta] == sha256(metadata).hexdigest()
    with pytest.raises(ValueError, match="wheel"):
        audit._nested(archive(kit), "0" * 64)
    with pytest.raises(ValueError):
        audit._nested(archive({key: pin}), pin)
    with pytest.raises(ValueError):
        audit._nested(archive(kit | {"offline/third-party.whl": pin}), pin)


def test_duplicates_and_links_are_never_valid_components():
    with pytest.warns(UserWarning, match="Duplicate name"):
        bad = package([("x", b"first"), ("x", b"second")])
    with ZipFile(io.BytesIO(bad)) as source, pytest.raises(ValueError):
        audit._inventory(source)
    with ZipFile(io.BytesIO(package([("x", b"text")]))) as source:
        source.getinfo("x").external_attr = (stat.S_IFLNK | 0o777) << 16
        with pytest.raises(ValueError):
            audit._inventory(source)


def test_notice_indices_keep_unassigned_material_and_require_identical_evidence():
    notices = {f"notices/ide/{n}.txt": sha256(str(n).encode()).hexdigest() for n in range(682)}
    external = dict(group="Mac 학생 IDE", links=[], status="원문 후보", attention=[])
    rows = [dict(external, links=[["text", path]], attention=["확인"] if n < 26 else [])
            for n, path in enumerate(list(notices)[:-1])]
    rows.extend([external] * (1418 - len(rows)))
    rows.extend([dict(external, status="자체 제품")] * 4)
    rows.append(dict(external, group="교수자 서버", location=audit.WHEEL, status="자체 제품"))
    reference = dict(rows=rows, groups={"Mac 학생 IDE": 1422, "교수자 서버": 1},
                     unassigned=[["nested", list(notices)[-1]]], notice_count=682, component_count=1442,
                     priority_count=26)
    anchors = {"Mac 학생 IDE": {"identical": True}, audit.WHEEL: {"identical": False}}
    result, texts, counts = audit._component_rows(reference, notices, anchors)
    assert counts["unchanged_external_rows"] == 1418 and counts["priority_rows"] == 26
    assert result[-1]["evidence"] == audit.WHEEL and texts == notices
    with pytest.raises(ValueError):
        audit._component_rows(reference, notices, anchors | {"Mac 학생 IDE": {"identical": False}})
    with pytest.raises(ValueError):
        audit._component_rows(reference, dict(list(notices.items())[:-1]), anchors)
    assert not any(audit.FLAGS.values()) and audit.PENDING


@pytest.mark.parametrize("folder,release,expected", [
    ("python-handoff-040/trial", "R10.22", "3e21caff7db7951d285a9be736b4f616f06e15423225fb459d882a2f7f6d617a"),
    ("python-handoff-041/trial", "R10.23", "b6d9496aa836b7c06c2a9032a3f8d310825633f967f53101d84e596e1fec4afb"),
])
def test_local_archives_match_verified_notice_map(tmp_path, folder, release, expected):
    base = Path(__file__).resolve().parents[2] / "build/python-class-demo"
    baseline = base / "python-handoff-038/final-trial" / audit.semester.ARCHIVE
    review = base / "semester-institution-r1020/delivery/institution/Autograde-Class-Mac-Review-R10.20.zip"
    candidate = base / folder / audit.semester.ARCHIVE
    if not all(p.is_file() for p in (baseline, review, candidate)):
        pytest.skip("requires both local Mac trials and the original institutional review")
    report = audit.audit(baseline, review, candidate)
    assert report["release"] == release
    assert report["coverage"] == dict(inventory_rows=1423, unchanged_external_rows=1418,
                                      first_party_rows=5, notice_texts=682, priority_rows=26,
                                      baseline_sbom_components=1442)
    assert all(report[k] is False for k in audit.FLAGS)
    assert all(anchor["identical"] == (key != audit.WHEEL) for key, anchor in report["anchors"].items())
    assert report["anchors"]["Mac 학생 IDE"]["sha256"] == audit.BASE.IDE
    assert report["anchors"]["학생 실습실"]["sha256"] == audit.BASE.LAB
    assert report["comparison"]["teacher"]["identical"] == 25
    assert report["comparison"]["app"]["identical"] == 28
    output = tmp_path.resolve() / "component-continuity.json"
    assert audit._publish(output, report) == audit._publish(output, report, check=True) == expected
