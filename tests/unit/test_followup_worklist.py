"""Internal review sheets. Full offline checks need AUTOGRADE_SOURCE_TEST_KITS and AUTOGRADE_FOLLOWUP_CACHE."""
import json
import os
from pathlib import Path

import pytest

from scripts import build_portal_sources as tool
from scripts.portal_followup import worklist
from scripts.portal_followup.releases import for_number


OLD, CURRENT = for_number(53), for_number(54)


def test_release_notes_distinguish_added_members_from_changed_members():
    assert "변경 파일 두 개와 RECORD" in tool._readme(54).decode()
    note = tool._readme(55).decode()
    assert "변경 파일 5개, 추가 파일 1개와 RECORD" in note
    assert "변경 파일 두 개" not in note


TARGETS = {
    "standard/macos-arm64": ("표준판 · Mac ARM64", 33),
    "standard/ubuntu-amd64": ("표준판 · Ubuntu x86-64", 33),
    "standard/ubuntu-arm64": ("표준판 · Ubuntu ARM64", 34),
    "google/macos-arm64": ("Google 연동판 · Mac ARM64", 34),
    "google/ubuntu-amd64": ("Google 연동판 · Ubuntu x86-64", 34),
    "google/ubuntu-arm64": ("Google 연동판 · Ubuntu ARM64", 35),
    "update": ("프로그램 갱신", 8),
}


@pytest.fixture
def nested():
    child, parent = "a" * 64, "b" * 64
    row = dict(id="child", title="@example/embedded", group="웹 내장 코드", version="",
               sha256=child, archive_scope="container", archive_sha256=parent,
               basis=dict(kind="license-file", version_source="unknown", sha256=child, path="path/LICENSE"),
               targets=["google/ubuntu-arm64"], update=False, reference="private-reference",
               remaining="superseded question", additional=dict(remaining="current question"))
    profiles = [dict(key=k, cases=["child"] if k in row["targets"] else [],
                     file=f"fixture-{i}.zip", sha256=str(i) * 64) for i, k in enumerate(TARGETS)]
    return row, profiles, {parent: dict(name="outer", version="1.0", sha256=parent)}


def test_child_evidence_and_containing_archive_are_separate(nested):
    row, profiles, packages = nested
    team, raw = worklist.brief(row, profiles, CURRENT, packages)
    text = raw.decode("utf-8")
    assert team == "웹 내장 코드 담당"
    assert "버전 미확인" in text and "라이선스 파일" in text and "path/LICENSE" in text
    assert "SHA-256      " + row["sha256"] in text
    assert "상위 SHA-256 " + row["archive_sha256"] in text and "outer 1.0" in text
    assert "current question" in text and "superseded question" not in text and "private-reference" not in text
    assert [p["key"] for p in profiles if p["file"] in text] == ["google/ubuntu-arm64"]
    assert CURRENT.review_sha256 in text and OLD.review_sha256 not in text


@pytest.mark.parametrize("fault", ["parent-pin", "wrong-cpu", "absent", "missing-case", "spurious-case", "updater"])
def test_sheet_refuses_inconsistent_scope_or_digest(nested, fault):
    row, profiles, packages = nested
    arm = next(p for p in profiles if p["key"] == "google/ubuntu-arm64")
    if fault == "parent-pin":
        row["basis"]["sha256"] = row["archive_sha256"]
    elif fault == "wrong-cpu":
        row["targets"] = ["google/ubuntu-amd64"]
    elif fault == "absent":
        profiles.remove(arm)
    elif fault == "missing-case":
        arm["cases"].clear()
    elif fault == "spurious-case":
        profiles[0]["cases"].append("child")
    else:
        row["update"] = True
    with pytest.raises(ValueError, match="지문" if fault == "parent-pin" else "적용 범위"):
        worklist.brief(row, profiles, CURRENT, packages)


def test_board_selection_is_explicit_and_cannot_fall_back(monkeypatch, tmp_path):
    assert tool.index_pin(53) == tool.INDEX_PIN != tool.index_pin(54)
    assert tool.archive_name(53) == tool.NAME != tool.archive_name(54)
    assert tool.index_pin(55) == tool.INDEX_PIN55 != tool.index_pin(54)
    assert tool.archive_name(55) == "Autograde-Sources-R10.49.55.zip"
    assert tool.index_pin(56) == tool.INDEX_PIN56 != tool.index_pin(55)
    assert tool.archive_name(56) == "Autograde-Sources-R10.49.56.zip"
    assert tool.index_pin(57) == tool.INDEX_PIN57 != tool.index_pin(56)
    assert tool.archive_name(57) == "Autograde-Sources-R10.49.57.zip"
    assert tool.index_pin(58) == tool.INDEX_PIN58 != tool.index_pin(57)
    assert tool.archive_name(58) == "Autograde-Sources-R10.49.58.zip"
    assert tool.index_pin(59) == tool.INDEX_PIN59 != tool.index_pin(58)
    assert tool.archive_name(59) == "Autograde-Sources-R10.49.59.zip"
    assert tool.index_pin(60) == tool.INDEX_PIN60 != tool.index_pin(59)
    assert tool.archive_name(60) == "Autograde-Sources-R10.49.60.zip"
    assert tool.index_pin(61) == tool.INDEX_PIN61 != tool.index_pin(60)
    assert tool.archive_name(61) == "Autograde-Sources-R10.49.61.zip"
    assert "변경 파일 22개, 추가 파일 4개와 RECORD" in tool._readme(61).decode()
    for bad in ("54", 54.0, "55", 55.0, "56", 56.0, "57", 57.0, "58", 58.0, "59", 59.0, "60", 60.0,
                "61", 61.0, None, 62):
        with pytest.raises(ValueError):
            tool.index_pin(bad)
    calls = []

    def collect(media, cache, *, number):
        calls.append(number)
        return {"index.json": b"old data"}

    monkeypatch.setattr(tool.dossier, "collect", collect)
    monkeypatch.setattr(tool, "INDEX_PIN", tool.digest(b"old data"))
    assert tool.data(tmp_path, tmp_path)["index.json"] == b"old data"
    with pytest.raises(ValueError, match="발행 목록"):
        tool.data(tmp_path, tmp_path, number=54)
    with pytest.raises(ValueError, match="발행 목록"):
        tool.data(tmp_path, tmp_path, number=55)
    with pytest.raises(ValueError, match="발행 목록"):
        tool.data(tmp_path, tmp_path, number=56)
    with pytest.raises(ValueError, match="발행 목록"):
        tool.data(tmp_path, tmp_path, number=57)
    with pytest.raises(ValueError, match="발행 목록"):
        tool.data(tmp_path, tmp_path, number=58)
    with pytest.raises(ValueError, match="발행 목록"):
        tool.data(tmp_path, tmp_path, number=59)
    for release in (60, 61):
        with pytest.raises(ValueError, match="발행 목록"):
            tool.data(tmp_path, tmp_path, number=release)
    assert calls == list(range(53, 62))


def test_account_release_keeps_new_files_visible_and_previous_decisions_separate(inputs):
    media, cache = inputs
    files = tool.data(media, cache, number=55)
    doc = json.loads(files["index.json"])
    owned, = [r for r in doc["cases"] if r.get("first_party")]
    details = owned["first_party"]
    assert details["added"] == ["autograde/instructor_account_history.py"]
    assert details["previous"] == CURRENT.version and details["previous_sha256"] == CURRENT.release.WHEEL
    assert owned["sha256"] == for_number(55).release.WHEEL
    assert len(details["changed"]) == 5 and details["unchanged"] == 274
    assert doc["summary"]["briefs"] == len(doc["cases"]) == 43
    assert not doc["production_approved"] and not doc["license_review_complete"]
    assert "새로 포함한 파일".encode() in tool.render(files["index.json"], None, number=55)
    assert all(for_number(55).review_sha256.encode() in files[row["worklist"]["path"]]
               and CURRENT.review_sha256.encode() not in files[row["worklist"]["path"]] for row in doc["cases"])


@pytest.fixture(scope="module")
def inputs():
    if not all(os.environ.get(k) for k in ("AUTOGRADE_SOURCE_TEST_KITS", "AUTOGRADE_FOLLOWUP_CACHE")):
        pytest.skip("Supply both offline release kits and the pinned source cache")
    return (Path(os.environ["AUTOGRADE_SOURCE_TEST_KITS"]).resolve(strict=True),
            Path(os.environ["AUTOGRADE_FOLLOWUP_CACHE"]).resolve(strict=True))


@pytest.fixture(scope="module")
def kit(inputs, tmp_path_factory):
    media, cache = inputs
    folder = tmp_path_factory.mktemp("followup") / "current"
    receipt = tool.build(media, cache, folder, number=54)
    assert receipt["index_sha256"] == tool.index_pin(54)
    assert receipt["release"] == "R10.49.54" and receipt["archive"] == "Autograde-Sources-R10.49.54.zip"
    path = folder / receipt["archive"]
    files = tool.contents(path.read_bytes(), number=54)
    return path, files, json.loads(files["index.json"])


def test_all_43_requests_match_their_exact_evidence_and_delivery_set(kit):
    _, files, doc = kit
    assert doc["review_sha256"] == CURRENT.review_sha256
    assert doc["summary"]["briefs"] == len(doc["cases"]) == 43
    assert all(doc[k] is v for k, v in tool.notices.FLAGS.items())
    profiles = doc["profiles"]
    assert {p["key"]: len(p["cases"]) for p in profiles} == {k: count for k, (_, count) in TARGETS.items()}
    assert {p["file"]: p["sha256"] for p in profiles} == CURRENT.release.DELIVERIES
    expected = {f"worklist/{r['id']}.txt" for r in doc["cases"]}
    assert len(expected) == 43 and expected == {name for name in files if name.startswith("worklist/")}
    assert len({r["worklist"]["team"] for r in doc["cases"]}) == 5
    for r in doc["cases"]:
        ticket = r["worklist"]
        assert ticket["path"] == f"worklist/{r['id']}.txt"
        text = files[ticket["path"]].decode()
        assert text.startswith("Autograde R10.49.54  |  " + r["id"] + "\n")
        assert "미발송" in text and "승인 효력 없음" in text and ticket["team"] in text
        assert CURRENT.review_sha256 in text and OLD.review_sha256 not in text
        assert (r["additional"] or r)["remaining"] in text
        evidence = json.loads(files["review/" + r["path"]])["evidence"]
        assert evidence == r["basis"] and evidence["path"] in text and "SHA-256      " + evidence["sha256"] in text
        if r["archive_scope"] == "container":
            assert "상위 SHA-256 " + r["archive_sha256"] in text and r["archive_sha256"] != r["sha256"]
        else:
            assert "상위 SHA-256" not in text
        for p in profiles:
            included = r["update"] if p["key"] == "update" else p["key"] in r["targets"]
            assert (r["id"] in p["cases"]) == included
            for label in (TARGETS[p["key"]][0], p["file"], p["sha256"]):
                assert (label in text) == included, (r["id"], p["key"], label)


def test_previous_source_kit_preserved_and_only_server_target_changed(inputs, kit):
    media, cache = inputs
    _, files, doc = kit
    prior = tool.data(media, cache)
    assert tool.digest(prior["index.json"]) == "43d09cb7bdeb5e15b72fe4c71cda9c30ab86da1108e48f278f43e9ddf46b6842"
    old = json.loads(prior["index.json"])
    assert old["release"] == OLD.version and old["review_sha256"] == OLD.review_sha256
    assert old["packages"] == doc["packages"] and len(old["packages"]) == 96
    assert not any(k.startswith(("worklist/", "first-party/")) for k in prior)
    assert not any("worklist" in r or "first_party" in r for r in old["cases"])
    # Neither the old instructions nor the viewer are covered by the index pin.
    previous_html = tool.render(prior["index.json"], None)
    assert tool.digest(previous_html) == "b26f38b6a0035d8493a9b3858fa2d89db49376214254da3bcfd0fa95fe96e983"
    assert tool.digest(tool._readme(53)) == "616b440d5ff9a9be7ad18d7864177c6efb7ad5fe9d61f9474a73a97a962a77f7"
    for name in ("START.html", "README.md"):
        assert "검토 요청서 열기" in files[name].decode()
    previous = {r["id"]: r["sha256"] for r in old["cases"]}
    assert set(previous) == {r["id"] for r in doc["cases"]}
    owned, = [r for r in doc["cases"] if r["sha256"] != previous[r["id"]]]
    assert owned["id"] == "component-0261" and owned["sha256"] == CURRENT.release.WHEEL
    assert doc["summary"]["first_party"] == sum("first_party" in r for r in doc["cases"]) == 1
    change = owned["first_party"]
    assert change["previous"] == OLD.version
    assert change["previous_sha256"] == previous[owned["id"]] == OLD.release.WHEEL
    assert change["proof"] in files[owned["worklist"]["path"]].decode()
    proof = json.loads(files[change["proof"]])
    assert proof["wheel_sha256"] == CURRENT.release.WHEEL and proof["previous_wheel_sha256"] == OLD.release.WHEEL
    assert change["changed"] == ["autograde/instructor_browser.py", "autograde/web_tokens.css"]
    assert change["metadata"] == ["school_autograde-0.1.0.dist-info/RECORD"] and change["unchanged"] == 277


def test_offline_audit_is_bound_to_board_and_checks_the_worklist(inputs, kit):
    media, _ = inputs
    path, files, doc = kit
    raw = path.read_bytes()
    status = tool.audit(media, path, tool.digest(raw), path.parent, number=54)
    assert status["checked"] and status["unpacked_checked"]
    assert status["deliveries"] == 7 and status["records"] == len(doc["files"])
    with pytest.raises(ValueError, match="검토 목록"):
        tool.contents(raw)
    name = doc["cases"][0]["worklist"]["path"]
    replaced = {**files, name: files[doc["cases"][1]["worklist"]["path"]]}
    replaced["SHA256SUMS"] = tool.sums({k: tool.digest(v) for k, v in replaced.items() if k != "SHA256SUMS"})
    with pytest.raises(ValueError, match="근거 원문"):
        tool.contents(tool.archive(replaced), number=54)
