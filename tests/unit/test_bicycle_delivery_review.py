"""Local release checks. Never launch or install packages from the release folders."""
from __future__ import annotations

import csv
from base64 import b64encode
from copy import deepcopy
from io import BytesIO, StringIO
import json
import os
from pathlib import Path
import sys
import tarfile
from zipfile import ZipFile, ZipInfo

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
try:
    from scripts import build_bicycle_review as build, verify_bicycle_delivery as verify
finally:
    sys.path.pop(0)


def index(files):
    return {**files, "SHA256SUMS": build.manifest(files)}


@pytest.mark.parametrize("path", ["", "/etc", "../a", "a/b/../c", r"dir\a", "a//b", ".", "a:b", "a\tb"])
def test_paths_must_be_portable_and_relative(path):
    with pytest.raises(ValueError):
        verify.relative(path)


def test_publish_reproducible_and_refuses_to_replace_or_leave_incomplete_review(tmp_path):
    files = index({"docs/info.txt": b"sample"})
    a = tmp_path / "alpha"
    b = tmp_path / "bravo"
    result = build.publish(files, a)
    assert result == build.publish(dict(reversed(list(files.items()))), b)
    assert not result["production_approved"]
    assert (tmp_path / "alpha.zip").read_bytes() == (tmp_path / "bravo.zip").read_bytes()
    with pytest.raises(ValueError):
        build.publish(files, a)
    with pytest.raises(ValueError):
        build.publish({**files, "docs/info.txt": b"wrong"}, tmp_path / "bad")
    assert not (tmp_path / "bad").exists() and not (tmp_path / "bad.zip").exists()
    with pytest.raises(ValueError):
        build.publish(index({"../extra": b"bad"}), tmp_path / "bad")
    assert not (tmp_path / "extra").exists()


@pytest.mark.parametrize("change", ["symlink", "hardlink", "extra", "alter", "index", "absent", "duplicate"])
def test_exact_index_uses_a_separate_pin_and_no_links(tmp_path, change):
    folder = tmp_path / "kit"
    folder.mkdir()
    data = folder / "file"
    data.write_bytes(b"right")
    external = tmp_path / "external"
    external.write_bytes(b"right")
    manifest = folder / "SHA256SUMS"
    manifest.write_bytes(build.manifest({"file": b"right"}))
    pin = verify.fingerprint(manifest)
    assert verify.verify_folder(folder, pin)["file"] == build.digest(b"right")
    if change == "extra":
        (folder / "extra").write_bytes(b"extra")
    elif change == "index":
        data.write_bytes(b"wrong")
        manifest.write_bytes(build.manifest({"file": b"wrong"}))
    elif change == "alter":
        data.write_bytes(b"wrong")
    elif change == "duplicate":
        manifest.write_bytes(manifest.read_bytes() * 2)
        pin = verify.fingerprint(manifest)
    else:
        data.unlink()
        if change == "hardlink":
            os.link(external, data)
        elif change == "symlink":
            try:
                data.symlink_to(external)
            except OSError:
                if os.name != "nt":
                    raise
                pytest.skip("Windows symlink permission unavailable")
    with pytest.raises(ValueError):
        verify.verify_folder(folder, pin)


@pytest.mark.skipif(os.name == "nt", reason="macOS application execution bits")
@pytest.mark.parametrize("change", ["data", "mode", "extra"])
def test_compare_application_checks_content_and_execute_bits(tmp_path, change):
    item = tmp_path / verify.APP / "Contents" / "code"
    item.parent.mkdir(parents=True)
    item.write_bytes(b"body")
    item.chmod(0o755)
    with ZipFile(tmp_path / verify.ZIP, "w") as archive:
        info = ZipInfo(verify.APP + "/Contents/code")
        info.external_attr = 0o100755 << 16
        archive.writestr(info, item.read_bytes())
    assert verify.compare_app(tmp_path, 1) == {"Contents/code": build.digest(b"body")}
    with pytest.raises(ValueError, match="파일 수"):
        verify.compare_app(tmp_path, 2)
    if change == "data":
        item.write_bytes(b"other")
    elif change == "mode":
        item.chmod(0o644)
    else:
        item.with_name("extra").touch()
    with pytest.raises(ValueError):
        verify.compare_app(tmp_path, 1)


def test_compare_server_recomputes_tar_contents_even_with_matching_external_digest(tmp_path):
    (tmp_path / "server").mkdir()
    (tmp_path / "inventory").mkdir()
    with tarfile.open(tmp_path / "server/standard.tar.gz", "w:gz") as archive:
        info = tarfile.TarInfo("deploy/file")
        info.size = 3
        archive.addfile(info, BytesIO(b"app"))
    manifest = tmp_path / "inventory/standard.json"
    manifest.write_bytes(build.encode({"deploy/file": build.digest(b"app")}))
    verify.compare_server(tmp_path, tmp_path, {"standard": 1})
    with pytest.raises(ValueError, match="파일 목록 불일치"):
        verify.compare_server(tmp_path, tmp_path, {"standard": 2})
    manifest.write_bytes(build.encode({"deploy/file": build.digest(b"bad")}))
    with pytest.raises(ValueError):
        verify.compare_server(tmp_path, tmp_path, {"standard": 1})


def test_installer_wheel_must_match_the_whole_desktop_backend(tmp_path):
    app = {build.APP_SOURCE + "src/autograde/semester_gradebook.py": build.digest(b"python"),
           build.APP_SOURCE + "web/src/app.tsx": build.digest(b"web")}
    sizes = verify.InventorySize(2, 1, 1, 1, 1)
    path = tmp_path / "server.tar.gz"
    wheel = BytesIO()
    with ZipFile(wheel, "w") as archive:
        archive.writestr("autograde/other.py", b"python")
    with tarfile.open(path, "w:gz") as archive:
        member = tarfile.TarInfo("server.whl")
        member.size = len(wheel.getvalue())
        archive.addfile(member, BytesIO(wheel.getvalue()))
    with pytest.raises(ValueError, match="서버 모듈 목록"):
        build.inventory(path, app, sizes)
    for wrong in (sizes._replace(backend=2), sizes._replace(web=0)):
        with pytest.raises(ValueError, match="공통 모듈"):
            build.inventory(path, app, wrong)


def example():
    return dict(group="server", name="  =SUM(1)", version="", declared="@scope", origin="pkg",
                evidence="a" * 64, issues=["+test"], note="</script><script>alert(1)</script>",
                notices=[], targets=["standard/macos-arm64"], id="xyz")


def test_browser_and_csv_are_data_only_and_evidence_not_binary_hash():
    component = example()
    report = {"components": [component], "artifacts": {"mac-app": "b" * 64},
              "mac_version": "1.6.0", "release": "R10.49.37"}
    html = build.render(report).decode()
    assert component["note"] not in html and html.count("</script>") == 1
    assert "%%" not in html and "script-src 'sha256-" in html
    output = list(csv.reader(StringIO(build.export_csv([component]).decode("utf-8-sig"))))
    assert output[1][2] == "'  =SUM(1)" and output[1][5:7] == ["'@scope", "'+test"]
    bom = build.sbom(report)
    package, dep = bom["components"]
    assert package["hashes"][0]["content"] == "b" * 64
    assert "version" not in dep and "hashes" not in dep
    assert any(prop["value"] == "a" * 64 for prop in dep["properties"])
    assert bom["compositions"] == [{"aggregate": "incomplete"}]


def test_missing_and_tampered_provenance_never_silently_accepted():
    row = example()
    row["notices"] = ["notices/" + "a" * 64 + ".txt"]
    for files in ({}, {row["notices"][0]: b"other"}):
        with pytest.raises(ValueError, match="고지 파일"):
            build._validate([row], files)
    with pytest.raises(ValueError, match="중복된"):
        build._validate([example(), example()], {})


def test_follow_up_groups_only_missing_texts_for_compatible_versions():
    first = {**example(), "name": "@scope/package", "version": "1", "group": "npm"}
    second = {**first, "id": "b", "group": "mac-web"}
    third = {**first, "id": "c", "version": "2"}
    linked = {**first, "id": "d", "notices": ["file"]}
    rows = build.follow_up([first, second, third, linked]).decode("utf-8-sig")
    header, v1, v2 = list(csv.reader(StringIO(rows)))
    assert len(header) == 10
    assert v1[1:5] == ["'@scope/package", "1", "xyz / b", "2"]
    assert v2[1:5] == ["'@scope/package", "2", "c", "1"]
    assert v1[-4:] == v2[-4:] == [""] * 4


def test_mixed_review_inputs_rejected_before_opening_archives(tmp_path, monkeypatch):
    mac, site = tmp_path / "desktop", tmp_path / "site"
    desktop, servers = zip(*verify.PAIRS, strict=True)
    crossed = [(a, b) for a in desktop for b in (*servers, "0" * 64) if (a, b) not in verify.PAIRS]
    for pair in crossed:
        values = {mac: pair[0], site: pair[1]}
        monkeypatch.setattr(verify, "fingerprint", lambda path: values[path.parent])
        with pytest.raises(ValueError, match="함께 검증"):
            verify.compare_releases(mac, site)
    with pytest.raises(ValueError, match="검토 버전"):
        build.render({"mac_version": "1.6.0", "release": "R10.49.36"})


def test_review_guide_uses_counts_from_pinned_deliveries():
    assert set(verify.PAIRS.values()) == verify.SIZES.keys()
    for versions, sizes in verify.SIZES.items():
        mac, candidate = versions
        report = {"mac_version": mac, "release": candidate, "file_counts": {"mac-app": 7}}
        guide = build.release_text("bicycle_review.md", report)
        assert f"Mac 앱 파일 {sizes.mac:,}개" in guide and "%%" not in guide
        assert f"표준판 {sizes.standard:,}개와 Google 연동판 {sizes.google:,}개" in guide


@pytest.mark.parametrize(("mac", "server"), sorted(verify.FACULTY_RELEASES))
def test_local_json_and_markdown_downloads_are_exact_and_do_not_require_network(mac, server):
    report = {"components": [example()], "artifacts": {"mac-app": "b" * 64},
              "mac_version": mac, "release": server}
    html = build.render(report)
    assert html.count(b"</script>") == 1
    assert b64encode(build.encode(verify.sbom(report))) + b'" download="software.cdx.json"' in html
    manual = build.release_text("bicycle_review.md", report).encode()
    assert b64encode(manual) + b'" download="README.md"' in html
    if (mac, server) == verify.SECTION_RELEASE:
        for body in (html, manual):
            assert "이전 기관판 R10.49.39".encode() in body
    if (mac, server) in verify.PRACTICE_RELEASES:
        for body in (html, manual):
            if (mac, server) in verify.WORKBOOK_RELEASES:
                assert "시연 자료 9개".encode() in body and "교수자용 ZIP".encode() in body
            assert "이전 기관판 R10.49.40".encode() in body
            if (mac, server) == verify.QUIZ_RELEASE:
                assert "공통 수업 파일 370개".encode() in body and "문제 22개".encode() in body
            else:
                assert "공통 수업 파일 367개".encode() in body
            assert "40명 시험은 개발용 Mac".encode() in body
            assert verify.TOUR_SHA256.encode() in body


@pytest.mark.parametrize(("versions", "number", "baseline"), [
    (("1.9.0", "R10.49.40"), "10", "R10.49.39"),
    (("1.10.0", "R10.49.41"), "11", "R10.49.40"),
    (("1.11.0", "R10.49.43"), "12", "R10.49.40"),
    (("1.12.0", "R10.49.44"), "13", "R10.49.40"),
])
def test_section_release_binds_both_trials_and_keeps_private_files_in_room(tmp_path, versions, number, baseline):
    receipt = dict(version=versions[0], build_number=number, server=versions[1], production_approved=False,
                   changed_after_trial=False,
                   classroom_stages="ENGINE FILES PORTAL BROWSER AUTHOR SAVE FIRST RETRY CLEAN PASSED".split(),
                   section_stages=("ENGINE FILES PORTAL BROWSER CHECKCOPY CHECKPUBLISH CHECKRETRY "
                                   "CHECKRESULTS CLEAN PASSED").split())
    index = tmp_path / "CHECK.json"
    app = {verify.ROOM + name: build.digest(name.encode()) for name in verify.SECTION_FILES}
    if versions in verify.PRACTICE_RELEASES:
        index.write_bytes(build.encode(receipt))
        with pytest.raises(ValueError, match="기록"):
            verify.section_inputs(tmp_path, app, versions)
        receipt["section_stages"].insert(6, "CHECKRESTORE")
    index.write_bytes(build.encode(receipt))
    report = verify.section_inputs(tmp_path, app, versions)
    assert len(report["files"]) == 7 and report["performance_release"] == baseline
    with pytest.raises(ValueError, match="위치"):
        verify.section_inputs(tmp_path, {**app, "sample/section_room.py": "0" * 64}, versions)
    del app[verify.ROOM + "section_lesson.py"]
    with pytest.raises(ValueError, match="위치"):
        verify.section_inputs(tmp_path, app, versions)
    for change in ({"classroom_stages": ["PASSED"]}, {"section_stages": ["PASSED"]}, {"build_number": "9"}):
        index.write_bytes(build.encode({**receipt, **change}))
        with pytest.raises(ValueError, match="기록"):
            verify.section_inputs(tmp_path, app, versions)


@pytest.mark.parametrize("versions", sorted(verify.PRACTICE_RELEASES))
@pytest.mark.parametrize("change", ["none", "renamed", "copy", "receipt", "source", "google", "missing"])
def test_walkthrough_and_shared_file_checks_bind_all_three_artifacts(tmp_path, monkeypatch, change, versions):
    # Avoid depending on optional delivered archives for negative coverage.
    resources = tmp_path / verify.APP / "Contents/Resources"
    resources.mkdir(parents=True)
    count = 370 if versions == verify.QUIZ_RELEASE else 367
    sources = {f"src/autograde/{i}.py": build.digest(str(i).encode()) for i in range(count - 1)}
    sources["web/next-env.d.ts"] = build.digest(b"env")
    pin = build.digest(json.dumps(sources, sort_keys=True).encode())
    key = {verify.PRACTICE_RELEASE: "PRACTICE_SOURCE", verify.WORKBOOK_RELEASE: "WORKBOOK_SOURCE",
           verify.QUIZ_RELEASE: "QUIZ_SOURCE"}[versions]
    monkeypatch.setattr(verify, key, pin)
    app = {build.APP_SOURCE + k: v for k, v in sources.items()}
    app[verify.TOUR] = verify.TOUR_SHA256
    demo = verify.PRACTICE_FACULTY_ZIP if versions == verify.PRACTICE_RELEASE else verify.WORKBOOK_FACULTY_ZIP
    receipt = dict(classroom_tour_sha256=verify.TOUR_SHA256, faculty_sha256=demo)
    identity = dict(**receipt, production_approved=False, server=versions[1], shared_source_sha256=pin)
    inventories = {ed: {build.PREFIX + k: v for k, v in sources.items()} for ed in ("google", "standard")}
    if change in ("renamed", "copy"):
        app[verify.ROOM + "Python-Class.html"] = verify.TOUR_SHA256
        if change == "renamed":
            del app[verify.TOUR]
    if change == "receipt":
        receipt["classroom_tour_sha256"] = "6" * 64
    if change == "source":
        app[build.APP_SOURCE + "web/next-env.d.ts"] = "e" * 64
    if change == "google":
        inventories["google"][build.PREFIX + "web/next-env.d.ts"] = "f" * 64
    if change == "missing":
        del inventories["standard"][build.PREFIX + "src/autograde/1.py"]
    (resources / "Build.json").write_bytes(build.encode(identity))
    (tmp_path / "CHECK.json").write_bytes(build.encode(receipt))
    if change != "none":
        with pytest.raises(ValueError):
            verify.practice_inputs(tmp_path, app, inventories, versions)
    else:
        checked = verify.practice_inputs(tmp_path, app, inventories, versions)
        assert checked["sha256"] == verify.TOUR_SHA256 and checked["shared_files"] == count


def test_quiz_desk_is_private_and_every_catalog_item_matches_the_offline_lesson(tmp_path):
    items = [dict(kind=kind, value=k, instructor=b64encode(f"{kind}:{k}".encode()).decode())
             for kind in ("count", "streak", "best")
             for k in (range(50, 91, 5) if kind != "best" else range(2, 6))]
    path = tmp_path / verify.APP / verify.QUIZ_CATALOG
    path.parent.mkdir(parents=True)
    path.write_bytes(build.encode({f"{row['kind']}-{row['value']}": row["instructor"] for row in items}))
    app = {verify.ROOM + k: build.digest(k.encode()) for k in verify.QUIZ_FILES}
    app[verify.QUIZ_CATALOG] = verify.fingerprint(path)
    assert verify._quiz_inputs(tmp_path, app, items) == app
    for file in app:
        with pytest.raises(ValueError, match="위치"):
            verify._quiz_inputs(tmp_path, {**app, "web/" + Path(file).name: app[file]}, items)
        with pytest.raises(ValueError, match="위치"):
            verify._quiz_inputs(tmp_path, {k: v for k, v in app.items() if k != file}, items)
    for rows in (items[:-1], [*items[:-1], items[0]], [*items[:-1], dict(items[-1], instructor="new")]):
        with pytest.raises(ValueError, match="22개"):
            verify._quiz_inputs(tmp_path, app, rows)
    path.write_bytes(path.read_bytes() + b" ")
    with pytest.raises(ValueError, match="22개"):
        verify._quiz_inputs(tmp_path, app, items)


@pytest.mark.parametrize(("app_version", "candidate"), verify.PAIRS.values())
def test_match_pinned_deliveries_and_reject_missing_component_groups(tmp_path, app_version, candidate, monkeypatch, capsys):
    out = ROOT.parent / "output"
    short = app_version.removesuffix(".0")
    mac = Path(os.environ.get("AUTOGRADE_TEST_MAC_RELEASES", out)) / f"Autograde-Python-Bicycle-Mac-{short}"
    if not mac.exists():
        mac = out / mac.name
    site = out / f"Autograde-Python-Institution-{candidate}"
    reference = out / "Autograde-Python-Review-R10.49.32"
    if not all(path.exists() for path in (mac, site, reference)):
        pytest.skip("Requires the local internal evaluation releases")
    files = build.collect(mac, site, reference)
    report = json.loads(files["review.json"])
    assert (report["mac_version"], report["release"]) == (app_version, candidate)
    for name in ("START.html", "README.md"):
        assert candidate.encode() in files[name] and short.encode() in files[name] and b"%%" not in files[name]
    assert f"Mac 시연 앱 {short}" in files["components.csv"].decode("utf-8-sig")
    packages = json.loads(files["software.cdx.json"])["components"][:3]
    assert {p["bom-ref"]: p["version"] for p in packages} == {
        "mac-app": app_version, "standard": candidate, "google": candidate}
    rows = report["components"]
    notices = {k: v for k, v in files.items() if k.startswith("notices/")}
    assert len(rows) == 628 and len(notices) == report["notice_count"] == 349
    assert not any(report[k] for k in ("complete_sbom", "production_approved", "license_review_complete"))
    assert all(not item["flags"] or item["issues"] for item in rows)
    assert len(report["lab_notices"]) == 14
    for item in report["lab_notices"]:
        assert notices[item["notice"]] in files["lab-notices.txt"]
    incomplete = deepcopy([row for row in rows if row["group"] != "mac-grader"])
    subset = {name: notices[name] for row in incomplete for name in row["notices"]}
    with pytest.raises(ValueError, match="누락"):
        build._validate(incomplete, subset)
    output = tmp_path / "review"
    summary = build.publish(files, output)
    previous = {
        ("1.5.0", "R10.49.36"): "4408bfc156ead3465581392fecfa839f80cc7d81b1ce7aca0ae5765cb02aa688",
        ("1.6.0", "R10.49.37"): "7703431988cb95ff1a2beb32dbbe0abc660bcec0fb54e44ee55fefab60ca765f",
        ("1.7.0", "R10.49.38"): "202d43f3a8131b2a99062cddbf00d957a748daf0ce42d3da42ce3b046664ceed",
        ("1.8.0", "R10.49.39"): "bf74dc1b6985378768b54b3552bf276958c8202b0a713850380c163397cd8a6f",
        ("1.9.0", "R10.49.40"): "5d6a6352e62989c6874c19a95050f36a0b2eca44ec176c0345b84cdc6caf7d1c",
        ("1.10.0", "R10.49.41"): "8cb35e94c3aadeb4278cf6389430e6617d9a6f9ab481b1fe4083094260bcd973",
        ("1.11.0", "R10.49.43"): "a8dcdb4b1766cdd068f37ccfb9d2e364abbfc16d1644ab66c31e73d7eaf18757",
        ("1.12.0", "R10.49.44"): "d6693ef2b3742c89c86b146579da775963d252639f0db3ce3ef2e2d7091206d9",
    }
    if (app_version, candidate) in previous:
        assert summary["zip_sha256"] == previous[app_version, candidate]
    if (app_version, candidate) in verify.FACULTY_RELEASES:
        assert report["faculty"]["student_notices"] == 14
        children = packages[0]["components"]
        workbook = (app_version, candidate) in verify.WORKBOOK_RELEASES
        quiz = (app_version, candidate) == verify.QUIZ_RELEASE
        assert len([part for part in children if part["bom-ref"].startswith("faculty/")]) == (9 if workbook else 6)
        if workbook:
            assert report["workbook"]["exercises"] == 3 and report["workbook"]["variants"] == 22
            assert report["workbook"]["shared_runtime"] is True
            attached = [p["name"] for p in children if p["bom-ref"].startswith("workbook/")]
            assert len(attached) == (5 if quiz else 2)
            if quiz:
                assert verify.QUIZ_CATALOG in attached
                assert all(verify.ROOM + k in attached for k in verify.QUIZ_FILES)
        if (app_version, candidate) in verify.SECTION_BUILDS:
            if workbook or (app_version, candidate) == verify.PRACTICE_RELEASE:
                assert len(children) == (22 if quiz else 19 if workbook else 14)
                assert report["practice"]["shared_files"] == (370 if quiz else 367)
                assert report["sections"]["performance_release"] == "R10.49.40"
                tour, = [p for p in children if p["bom-ref"].startswith("walkthrough/")]
                assert tour["hashes"] == [{"alg": "SHA-256", "content": verify.TOUR_SHA256}]
                assert tour["name"] == verify.TOUR
            else:
                assert len(children) == 13
            assert {p["name"]: p["hashes"][0]["content"] for p in children if p["bom-ref"].startswith("room/")} == {
                verify.ROOM + k: v for k, v in report["sections"]["files"].items()}
        else:
            assert len(children) == 6
    assert len(verify.verify_folder(output, summary["manifest_sha256"])) == len(files) - 1
    sizes = verify.SIZES[app_version, candidate]
    assert report["file_counts"] == sizes.files
    monkeypatch.setattr(sys, "argv", ["verify.py", "--mac", str(mac), "--installation", str(site),
                                    "--review", str(output), "--manifest-sha256", summary["manifest_sha256"]])
    verify.main()
    verdict = json.loads(capsys.readouterr().out)
    assert verdict == {"matched": True, "review_files": len(files) - 1, "app_files": sizes.mac,
                       "server_editions": 2, "production_approved": False}


def _demo(tmp_path, monkeypatch, change):
    app = tmp_path / verify.APP / "Contents/Resources"
    directory = app / "Faculty"
    directory.mkdir(parents=True)
    runtime = dict(lessons=["demo"], worker="w", bridge="b", version=1, pyodide="python",
                   assets={"main": "stub"}, notices=list(range(14)))
    if change == "notice-count":
        runtime["notices"].pop()

    def page(data):
        return b'<script type="application/json" id="data">' + build.encode(data) + b'</script>'

    practice = {**runtime, "lessons": ["different assignment"]}
    if change == "assets":
        practice["assets"] = {"main": "changed"}
    if change == "notices":
        practice["notices"] = list(range(1, 15))
    (app / "Practice.html").write_bytes(page(practice))
    payload = BytesIO()
    with ZipFile(payload, "w") as z:
        exported = dict(runtime, lessons=[]) if change == "lesson" else runtime
        z.writestr("Autograde-Python-Lab.html", page(exported))
        if change == "extra":
            z.writestr("answer.txt", "extra")
    data = {"runtimeData": runtime, "exports": {"student": b64encode(payload.getvalue()).decode()}}
    files = {key: b"sample" for key in verify.FACULTY_FILES}
    files["practice.html"] = (b'<script id="workshopData" type="application/json">'
                              + build.encode(data) + b'</script>')
    if change == "missing":
        del files["score-input.xlsx"]
    inventory = {}
    for k, data in index(files).items():
        (directory / k).write_bytes(data)
        inventory[verify.FACULTY + k] = build.digest(data)
    monkeypatch.setattr(verify, "FACULTY_INDEX", build.digest(build.manifest(files)))
    if change == "substituted":
        inventory[verify.FACULTY + "START.html"] = "f" * 64
    if change == "drift":
        (directory / "scores.html").write_bytes(b"altered")
    return inventory


@pytest.mark.parametrize("change", ["assets", "notices", "notice-count", "lesson", "extra", "missing",
                                    "drift", "substituted"])
def test_verified_teaching_input_and_student_export_boundaries(tmp_path, monkeypatch, change):
    inventory = _demo(tmp_path, monkeypatch, change)
    with pytest.raises(ValueError):
        verify.faculty_inputs(tmp_path, inventory)


def test_mac_practice_can_have_other_lessons_but_uses_same_student_runtime(tmp_path, monkeypatch):
    index = _demo(tmp_path, monkeypatch, None)
    faculty = verify.faculty_inputs(tmp_path, index)
    report = {"components": [example()], "artifacts": {"mac-app": "b" * 64}, "faculty": faculty,
              "mac_version": "1.8.0", "release": "R10.49.39"}
    assert faculty["shared_runtime"] and faculty["student_notices"] == 14
    assert len(faculty["files"]) == 6
    bom = verify.sbom(report)
    bundled = bom["components"][0]["components"]
    assert all(c["type"] == "file" for c in bundled)
    assert {c["name"]: c["hashes"][0]["content"] for c in bundled} == index
    assert "hashes" not in bom["components"][1]
    assert bom["compositions"] == [{"aggregate": "incomplete"}]


def test_new_release_rejects_older_quick_demo_even_with_valid_runtime(tmp_path, monkeypatch):
    index = _demo(tmp_path, monkeypatch, None)
    previous = verify.faculty_inputs(tmp_path, index, verify.SECTION_RELEASE)
    assert previous["student_notices"] == 14
    with pytest.raises(ValueError, match="SHA256SUMS"):
        verify.faculty_inputs(tmp_path, index, verify.PRACTICE_RELEASE)
    monkeypatch.setattr(verify, "PRACTICE_FACULTY_INDEX", verify.FACULTY_INDEX)
    assert verify.faculty_inputs(tmp_path, index, verify.PRACTICE_RELEASE) == previous


def test_standalone_checker_rejects_inconsistent_sbom_or_notices(tmp_path):
    entries = {f"notices/{n:064x}.txt": f"{n:064x}" for n in range(349)}
    rows = [{**example(), "id": f"part-{i:04d}", "notices": [f"notices/{i%349:064x}.txt"]}
            for i in range(1, 629)]
    archives = {"mac-app": "b" * 64, "standard": "c" * 64, "google": "d" * 64}
    report = {"components": rows, "artifacts": archives, "notice_count": 349,
              "mac_version": "1.8.0", "release": "R10.49.39"}
    path = tmp_path / "software.cdx.json"
    path.write_bytes(build.encode(build.sbom(report)))
    # A serialized report sorts object keys, even if a BOM keeps the original order.
    report = json.loads(build.encode(report))
    verify.compare_notices(tmp_path, entries, report)
    with pytest.raises(ValueError, match="고지"):
        verify.compare_notices(tmp_path, {**entries, next(iter(entries)): "0" * 63 + "1"}, report)
    changed = verify.sbom(report)
    changed["compositions"][0]["aggregate"] = "complete"
    path.write_bytes(build.encode(changed))
    with pytest.raises(ValueError, match="부분"):
        verify.compare_notices(tmp_path, entries, report)


def test_previously_delivered_verifier_tamper_refused(monkeypatch, tmp_path):
    original = build.HERE / "distribution_inputs/bicycle-verifiers.zip"
    directory = tmp_path / "distribution_inputs"
    directory.mkdir()
    with ZipFile(original) as prior, ZipFile(directory / original.name, "w") as z:
        for key in prior.namelist():
            z.writestr(key, prior.read(key) + b"\n")
    monkeypatch.setattr(build, "HERE", tmp_path)
    for versions in build.PRIOR_VERIFIERS:
        with pytest.raises(ValueError, match="검증기"):
            build.verifier(versions)
