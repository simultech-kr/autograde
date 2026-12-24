"""An evaluation ZIP must describe the two exact binaries and only completed synthetic trials."""
import hashlib
import json
import os
from pathlib import Path
import re
import runpy
import zipfile

import pytest
from test_render_python_capacity import synthetic


KIT = "Autograde-Institution-Python.tar.gz"
RUNNER = "Autograde-Check.pyz"
SCENARIOS = {
    "mac-new.json": ("fresh",),
    "ubuntu-switch.json": ("fresh", "upgrade"),
    "ubuntu-source.json": ("source",),
    "ubuntu-recover.json": ("recover",),
}
COMMON = "runtime repeat_install css_failure api_failure readiness probe mfa export scores backup"
CHECKS = {
    "fresh": COMMON + " preview delivery",
    "upgrade": COMMON + " upgrade backup_age missing_css rollback transition draft damage",
    "source": "ready preview delivery scores mfa exported",
    "recover": "ready rotation integrity recovery",
}


@pytest.fixture
def build(monkeypatch):
    scripts = Path(__file__).resolve().parents[2] / "scripts"
    monkeypatch.syspath_prepend(str(scripts))
    return runpy.run_path(str(scripts / "build_python_evaluation.py"))["build"]


@pytest.fixture
def source(tmp_path):
    folder = tmp_path.resolve() / "input"
    folder.mkdir()
    (folder / KIT).write_bytes(b"synthetic kit")
    (folder / RUNNER).write_bytes(b"synthetic runner")
    (folder / "receipt.json").write_bytes(b"private-host-path")
    for minute, (name, scenarios) in enumerate(SCENARIOS.items()):
        mac = name.startswith("mac-")
        data = dict(
            schema="autograde.institution-rehearsal.v1", synthetic=True, production_approved=False,
            started_utc=f"2026-12-15T11:5{minute}:00.000000+00:00", passed=True,
            os="Darwin" if mac else "Ubuntu 24.04.5 LTS", arch="arm64" if mac else "aarch64",
            python="3.12.7" if mac else "3.12.3", image_platform="linux/arm64",
            kit_sha256=hashlib.sha256((folder / KIT).read_bytes()).hexdigest(),
            runner_sha256=hashlib.sha256((folder / RUNNER).read_bytes()).hexdigest(),
            image_sha256=("a" if mac else "b") * 64,
            runs=[dict(scenario=s, passed=True, seconds=25.3, checks=dict.fromkeys(CHECKS[s].split(), True))
                  for s in scenarios],
        )
        if "upgrade" in scenarios:
            data["previous_sha256"] = "8db1d4ecda64eec859b6c4beb9d3773fefc6376ceb3b847ca3306853996cf3f0"
        (folder / name).write_text(json.dumps(data))
    return folder


def test_allowlisted_reproducible_bundle_with_verified_checksums(build, source):
    first, second = (source.parent / name for name in ("one.zip", "two.zip"))
    result = build(source, first)
    build(source, second)
    contents = first.read_bytes()
    assert contents == second.read_bytes()
    assert result["sha256"] == hashlib.sha256(contents).hexdigest()
    with zipfile.ZipFile(first) as archive:
        members = {KIT, RUNNER, *SCENARIOS, "README.md", "Python-Readiness.html"}
        assert sorted(archive.namelist()) == sorted(members | {"SHA256SUMS"})
        lines = archive.read("SHA256SUMS").decode().splitlines()
        assert sorted(lines) == sorted(f"{hashlib.sha256(archive.read(n)).hexdigest()}  {n}" for n in members)
        assert all(b"private-host-path" not in archive.read(n) for n in members)
        assert all(archive.read(n) == (source / n).read_bytes() for n in (KIT, RUNNER))
    with pytest.raises((ValueError, FileExistsError)):
        build(source, first)
    assert first.read_bytes() == contents


@pytest.mark.parametrize("change", [
    lambda d: d.update(student_password="sensitive"),
    lambda d: d.update(os="Ubuntu 24.04.5 LTS<script>"),
    lambda d: d.update(production_approved=True),
    lambda d: d.update(synthetic=False),
    lambda d: d.update(passed=False),
    lambda d: d.update(kit_sha256="c" * 64),
    lambda d: d.update(runner_sha256="d" * 64),
    lambda d: d.update(image_sha256="e" * 64),
    lambda d: d["runs"][0].update(passed=False),
    lambda d: d["runs"][0]["checks"].pop("rotation"),
    lambda d: d["runs"][0]["checks"].update(integrity=False),
])
def test_partial_inconsistent_or_private_records_are_rejected(build, source, change):
    path, output = source / "ubuntu-recover.json", source.parent / "bad.zip"
    data = json.loads(path.read_text())
    change(data)
    path.write_text(json.dumps(data))
    with pytest.raises(ValueError):
        build(source, output)
    assert not output.exists()


def test_linked_reports_are_not_shipped(build, source):
    path, output = source / "mac-new.json", source.parent / "bad.zip"
    target = path.rename(source.parent / "report.json")
    try:
        path.symlink_to(target)
    except PermissionError:
        if os.name == "nt":
            pytest.skip("Windows test host cannot create symbolic links")
        raise
    with pytest.raises(ValueError):
        build(source, output)
    assert not output.exists()


@pytest.fixture
def tls_matrix(source, build, monkeypatch):
    diagnostic = "Autograde-Public-Check.pyz"
    (source / diagnostic).write_bytes(b"standalone")
    for name in (KIT, RUNNER, diagnostic):
        monkeypatch.setitem(build.__globals__["R83_DIGESTS"], name, hashlib.sha256((source / name).read_bytes()).hexdigest())
    for platform in ("mac", "ubuntu"):
        report = json.loads((source / "ubuntu-switch.json").read_text())
        if platform == "mac":
            report.update(os="Darwin", arch="arm64")
        report["previous_sha256"] = "f1424dea872659ab245419e5a87ee3f5216e181405bbb6082b3473e8cc927191"
        fresh, upgrade = report["runs"]
        fresh["checks"].update(tls_cli=True, tls_portal=True)
        upgrade["checks"].pop("draft")
        upgrade["checks"].pop("transition")
        upgrade["checks"].update(tls_cli=True, tls_transition=True)
        (source / f"{platform}-switch.json").write_text(json.dumps(report))
    return source


def test_tls_evaluation_only_ships_current_records_and_reproducible_summary(build, tls_matrix):
    out = tls_matrix.parent / "trial.zip"
    second = tls_matrix.parent / "trial-2.zip"
    for path in (out, second):
        build(tls_matrix, path, "R8.3")
    assert out.read_bytes() == second.read_bytes()
    with zipfile.ZipFile(out) as archive:
        assert set(archive.namelist()) == {
            KIT, RUNNER, "Autograde-Public-Check.pyz", "mac-switch.json", "ubuntu-switch.json",
            "README.md", "SHA256SUMS", "Python-Readiness.html",
        }
        page = archive.read("Python-Readiness.html").decode()
        assert "R8.3" in page and "4개 시나리오" in page and "R5" not in page
        assert page.count("14 / 14 통과") == page.count("17 / 17 통과") == 2
        assert "R8.2" in archive.read("README.md").decode()
        assert "Autograde-Public-Check.pyz" in archive.read("README.md").decode()
        for line in archive.read("SHA256SUMS").decode().splitlines():
            digest, name = line.split("  ")
            assert hashlib.sha256(archive.read(name)).hexdigest() == digest


@pytest.mark.parametrize("item", [
    KIT, RUNNER, "Autograde-Public-Check.pyz", "tls_portal", "tls_cli", "tls_transition", "previous_sha256",
])
def test_tls_evaluation_rejects_changed_binaries_and_unverified_transitions(build, tls_matrix, item):
    if item.endswith((".gz", ".pyz")):
        (tls_matrix / item).write_bytes(b"modified")
    else:
        name = tls_matrix / "mac-switch.json"
        report = json.loads(name.read_text())
        if item == "previous_sha256":
            report[item] = "0" * 64
        else:
            report["runs"][int(item != "tls_portal")]["checks"][item] = False
        name.write_text(json.dumps(report))
    out = tls_matrix.parent / "trial.zip"
    with pytest.raises(ValueError):
        build(tls_matrix, out, "R8.3")
    assert not out.exists()


@pytest.fixture
def grader_matrix(tls_matrix, build, monkeypatch):
    module = build.__globals__
    for key in ("ARM", "AMD"):
        (tls_matrix / module[key]).write_bytes(key.encode())
    for name in module["R84_DIGESTS"]:
        digest = hashlib.sha256((tls_matrix / name).read_bytes()).hexdigest()
        monkeypatch.setitem(module["R84_DIGESTS"], name, digest)
    for platform in ("mac", "ubuntu"):
        path = tls_matrix / f"{platform}-switch.json"
        data = json.loads(path.read_text())
        data.update(previous_sha256=module["PREVIOUS"]["R8.4"], image_sha256=module["R84_IMAGE"])
        fresh, upgrade = data["runs"]
        fresh["checks"].update(grade_withdrawn=True, access_review=True)
        del upgrade["checks"]["tls_transition"]
        upgrade["checks"]["review_transition"] = True
        path.write_text(json.dumps(data))
    return tls_matrix


def test_evaluation_includes_both_reviewed_grader_files_and_access_checks(build, grader_matrix):
    out = grader_matrix.parent / "trial.zip"
    assert build(grader_matrix, out, "R8.4")["files"] == 10
    with zipfile.ZipFile(out) as archive:
        assert sorted(archive.namelist()) == sorted([
            *build.__globals__["R84_DIGESTS"], "mac-switch.json", "ubuntu-switch.json",
            "README.md", "SHA256SUMS", "Python-Readiness.html",
        ])
        page = archive.read("Python-Readiness.html").decode()
        assert "R8.3 → R8.4 → R8.3" in page and "성적 공개 취소" in page
        assert page.count("16 / 16 통과") == page.count("17 / 17 통과") == 2
        assert page.count("<li>") == 66
        for key in ("ARM", "AMD"):
            assert archive.read(build.__globals__[key]) == key.encode()
        assert b"--verify-only" in archive.read("README.md")


@pytest.mark.parametrize("item", [
    "ARM", "AMD", "grade_withdrawn", "access_review", "review_transition", "image_sha256", "previous_sha256",
])
def test_evaluation_rejects_changed_grader_or_missing_review(build, grader_matrix, item):
    if item in ("ARM", "AMD"):
        (grader_matrix / build.__globals__[item]).write_bytes(b"other")
    else:
        path = grader_matrix / "ubuntu-switch.json"
        data = json.loads(path.read_text())
        if item.endswith("_sha256"):
            data[item] = "0" * 64
        else:
            del data["runs"][int(item == "review_transition")]["checks"][item]
        path.write_text(json.dumps(data))
    out = grader_matrix.parent / "trial.zip"
    with pytest.raises(ValueError):
        build(grader_matrix, out, "R8.4")
    assert not out.exists()


def _classroom_matrix(grader_matrix, build, monkeypatch, mac_size):
    module = build.__globals__
    for name in module["R85_DIGESTS"]:
        path = grader_matrix / name
        if not path.exists():
            path.write_text(name)
        monkeypatch.setitem(module["R85_DIGESTS"], name, hashlib.sha256(path.read_bytes()).hexdigest())
    for platform, count in (("mac", mac_size), ("ubuntu", 40)):
        path = grader_matrix / f"{platform}-switch.json"
        trial = json.loads(path.read_text())
        trial["previous_sha256"] = module["PREVIOUS"]["R8.5"]
        checks = trial["runs"][1]["checks"]
        del checks["review_transition"]
        checks["proxy_transition"] = True
        path.write_text(json.dumps(trial))
        report = synthetic(count)
        for key in ("os", "arch", "python", "image_sha256", "kit_sha256", "runner_sha256"):
            report[key] = trial[key]
        (grader_matrix / f"{platform}-class.json").write_text(json.dumps(report))
    return grader_matrix


@pytest.fixture
def classroom_matrix(grader_matrix, build, monkeypatch):
    return _classroom_matrix(grader_matrix, build, monkeypatch, 60)


def test_classroom_evidence_regenerated_from_exact_release_and_host(build, classroom_matrix):
    out = classroom_matrix.parent / "trial.zip"
    (classroom_matrix / "mac-class.html").write_bytes(b"do not include an untrusted recording")
    result = build(classroom_matrix, out, "R8.5")
    assert result["files"] == 16 and result["production_approved"] is False
    with zipfile.ZipFile(out) as z:
        assert "모의 학생 60명" in z.read("mac-class.html").decode()
        assert "모의 학생 40명" in z.read("ubuntu-class.html").decode()
        assert "R8.4 → R8.5 → R8.4" in z.read("Python-Readiness.html").decode()
        assert all(hashlib.sha256(z.read(name)).hexdigest() == digest for digest, name in (
            line.split("  ") for line in z.read("SHA256SUMS").decode().splitlines()))


@pytest.mark.parametrize("omission", ["", "teaching", "teaching_transition", "teaching_revert", "wrong_prior"])
def test_projector_release_requires_both_hosts_and_proven_rollback(build, classroom_matrix, monkeypatch, omission):
    module = build.__globals__
    pins = module["R86_DIGESTS"]
    for name in pins:
        monkeypatch.setitem(pins, name, hashlib.sha256((classroom_matrix / name).read_bytes()).hexdigest())
    renderer = runpy.run_path(str(module["HERE"] / "render_python_capacity.py"))
    renderer["RELEASES"][pins[KIT]] = ("R8.6", pins[RUNNER])
    monkeypatch.setattr(module["runpy"], "run_path", lambda path: renderer)
    for platform in ("mac", "ubuntu"):
        for kind in ("switch", "class"):
            path = classroom_matrix / f"{platform}-{kind}.json"
            report = json.loads(path.read_text())
            if kind == "switch":
                report["previous_sha256"] = module["PREVIOUS"]["R8.6"]
                upgraded = report["runs"][1]["checks"]
                del upgraded["proxy_transition"]
                upgraded.update(teaching_transition=True, teaching_revert=True)
                if platform == "ubuntu" and omission == "wrong_prior":
                    report["previous_sha256"] = module["PREVIOUS"]["R8.5"]
            for run in report["runs"]:
                run["checks"]["teaching"] = True
                if platform == "ubuntu":
                    run["checks"].pop(omission, None)
            path.write_text(json.dumps(report))
    output = classroom_matrix.parent / "new-trial.zip"
    if omission:
        with pytest.raises(ValueError):
            build(classroom_matrix, output, "R8.6")
        assert not output.exists()
        return
    assert build(classroom_matrix, output, "R8.6")["production_approved"] is False
    with zipfile.ZipFile(output) as z:
        html = z.read("Python-Readiness.html").decode()
        assert "R8.5 → R8.6 → R8.5" in html and "공개 연습 입력 31" in html
        assert html.count("17 / 17 통과") == html.count("19 / 19 통과") == 2
        for host in ("mac", "ubuntu"):
            classroom = z.read(f"{host}-class.html").decode()
            assert "기관 평가판 · R8.6" in classroom and "18개 항목 통과" in classroom


@pytest.mark.parametrize("error", ["swap", "image", "private", "python", "proxy", "launcher", "transition"])
def test_bad_classroom_evidence_or_unreviewed_operator_tools_block_release(build, classroom_matrix, error):
    path = classroom_matrix / ("ubuntu-switch.json" if error == "transition" else "ubuntu-class.json")
    data = json.loads(path.read_text())
    if error == "transition":
        del data["runs"][1]["checks"]["proxy_transition"]
    elif error == "swap":
        data = json.loads((classroom_matrix / "mac-class.json").read_text())
    elif error == "image":
        data["image_sha256"] = "0" * 64
    elif error == "private":
        data["runs"][0]["capacity"]["identities"] = ["private"]
    elif error == "python":
        data["python"] = "3.12.39"
    else:
        (classroom_matrix / ("export_classroom_proxy.py" if error == "proxy"
                             else "Autograde-Classroom.pyz")).write_bytes(b"modified")
    path.write_text(json.dumps(data))
    out = classroom_matrix.parent / "trial.zip"
    with pytest.raises(ValueError):
        build(classroom_matrix, out, "R8.5")
    assert not out.exists()


@pytest.fixture
def arrival_matrix(build, classroom_matrix, monkeypatch):
    module = build.__globals__
    pins = module["R89_DIGESTS"]
    for name in pins:
        monkeypatch.setitem(pins, name, hashlib.sha256((classroom_matrix / name).read_bytes()).hexdigest())
    renderer = runpy.run_path(str(module["HERE"] / "render_python_capacity.py"))
    renderer["RELEASES"][pins[KIT]] = ("R8.9", pins[RUNNER])
    monkeypatch.setattr(module["runpy"], "run_path", lambda path: renderer)
    for host in ("mac", "ubuntu"):
        for kind in ("switch", "class"):
            path = classroom_matrix / f"{host}-{kind}.json"
            report = json.loads(path.read_text())
            report["runs"][0]["checks"].update(teaching=True, direct_claim_route=True)
            if kind == "switch":
                report["previous_sha256"] = module["R86_DIGESTS"][KIT]
                upgraded = report["runs"][1]["checks"]
                del upgraded["proxy_transition"]
                upgraded.update(teaching=True, classroom_start_transition=True, teaching_continuity=True)
            path.write_text(json.dumps(report))
    return classroom_matrix


def test_classroom_start_kit_links_only_bundled_reports_and_preserves_release_evidence(build, arrival_matrix):
    paths = [arrival_matrix.parent / f"{i}.zip" for i in (1, 2)]
    for path in paths:
        result = build(arrival_matrix, path, "R8.9")
        assert result["production_approved"] is False and result["files"] == 16
    assert paths[0].read_bytes() == paths[1].read_bytes()
    with zipfile.ZipFile(paths[0]) as archive:
        pages = {name for name in archive.namelist() if name.endswith(".html")}
        assert pages == {"Python-Readiness.html", "mac-class.html", "ubuntu-class.html"}
        for name in pages:
            html = archive.read(name).decode()
            assert set(re.findall(r'href="([^"]+)"', html)) == pages - {name}
            assert html.count('aria-current="page"') == 1
            assert "기관 평가판 · R8.9" in html and "<script" not in html
            if name == "Python-Readiness.html":
                assert "R8.6 → R8.9 → R8.6" in html and "분반 링크" in html
                assert html.count("18 / 18 통과") == html.count("19 / 19 통과") == 2
                assert "설명 화면 경로 해제" not in html
            else:
                assert "19개 항목 통과" in html
        assert sorted(archive.read("SHA256SUMS").decode().splitlines()) == sorted(
            f"{hashlib.sha256(archive.read(n)).hexdigest()}  {n}" for n in archive.namelist() if n != "SHA256SUMS")


@pytest.mark.parametrize("kind,index,field", [
    ("class", 0, "direct_claim_route"), ("switch", 0, "direct_claim_route"),
    ("switch", 1, "classroom_start_transition"), ("switch", 1, "teaching_continuity"),
    ("switch", 1, "teaching"), ("switch", 1, "previous_sha256"),
    ("switch", 1, "export_classroom_proxy.py"),
])
def test_classroom_start_rejects_stale_or_partial_approval(build, arrival_matrix, kind, index, field):
    path = arrival_matrix / f"ubuntu-{kind}.json"
    report = json.loads(path.read_text())
    if field == "previous_sha256":
        report[field] = build.__globals__["R85_DIGESTS"][KIT]
    elif field.endswith(".py"):
        (arrival_matrix / field).write_bytes(b"unverified")
    else:
        del report["runs"][index]["checks"][field]
    path.write_text(json.dumps(report))
    output = arrival_matrix.parent / "unverified.zip"
    with pytest.raises(ValueError):
        build(arrival_matrix, output, "R8.9")
    assert not output.exists()


def test_classroom_start_operator_guide_uses_exact_release_and_new_proxy_exporter(build):
    module = build.__globals__
    pins, prior = module["R89_DIGESTS"], module["R86_DIGESTS"]
    assert module["PREVIOUS"]["R8.9"] == prior[KIT]
    assert set(pins) == set(prior)
    changed = {KIT, RUNNER, "Autograde-Classroom.pyz", "export_classroom_proxy.py"}
    assert {k for k in pins if pins[k] != prior[k]} == changed
    assert all(re.fullmatch("[0-9a-f]{64}", digest) for digest in pins.values())
    guide = (module["HERE"] / "python_evaluation_r89.md").read_text("utf-8")
    assert "--sha256 " + pins[KIT] in guide and "--previous-sha256 " + prior[KIT] in guide
    assert pins[RUNNER] in guide and "manual-review-required" in guide
    assert "classroom-start-r8.6-r8.9" in guide and "portal_course" in guide
    renderer = runpy.run_path(str(module["HERE"] / "render_python_capacity.py"))
    assert renderer["RELEASES"][pins[KIT]] == ("R8.9", pins[RUNNER])


def _teaching_matrix(build, classroom_matrix, monkeypatch, release):
    module = build.__globals__
    pins = module["REVIEWED_FILES"][release]
    for name in pins:
        monkeypatch.setitem(pins, name, hashlib.sha256((classroom_matrix / name).read_bytes()).hexdigest())
    renderer = runpy.run_path(str(module["HERE"] / "render_python_capacity.py"))
    renderer["RELEASES"][pins[KIT]] = (release, pins[RUNNER])
    monkeypatch.setattr(module["runpy"], "run_path", lambda path: renderer)
    for system in ("mac", "ubuntu"):
        for kind in ("class", "switch"):
            path = classroom_matrix / f"{system}-{kind}.json"
            report = json.loads(path.read_text())
            report["runs"][0]["checks"].update(teaching=True, direct_claim_route=True, practice=True)
            if kind == "switch":
                report["previous_sha256"] = module["PREVIOUS"][release]
                upgrade = report["runs"][1]["checks"]
                del upgrade["proxy_transition"]
                upgrade.update(teaching=True, practice=True)
                if release == "R9.0":
                    upgrade.update(practice_transition=True, practice_revert=True)
                elif release == "R9.5":
                    upgrade.update(case_regressed=True, case_repeated=True, progress_rollback=True,
                                   feedback_transition=True, feedback_revert=True)
                elif release == "R10.4":
                    upgrade.update(case_regressed=True, case_repeated=True, progress_rollback=True,
                                   feedback_rollback=True, portal_practice_transition=True, portal_practice_revert=True)
                elif release == "R10.8":
                    upgrade.update(case_regressed=True, case_repeated=True, progress_rollback=True,
                                   feedback_rollback=True, portal_practice_rollback=True,
                                   precheck_transition=True, precheck_revert=True)
                elif release == "R10.10":
                    upgrade.update(case_regressed=True, case_repeated=True, progress_rollback=True,
                                   feedback_rollback=True, portal_practice_rollback=True,
                                   table_transition=True, table_revert=True)
            if release in {"R9.5", "R10.4", "R10.8", "R10.10"}:
                for scenario in report["runs"]:
                    scenario["checks"].update(case_resolved=True, grading_progress=True,
                                              workshop_catalog=True, receipt_feedback=True)
            if release in {"R10.4", "R10.8", "R10.10"}:
                report["runs"][0]["checks"]["web_results_scope"] = True
                for scenario in report["runs"]:
                    scenario["checks"]["portal_practice"] = True
                    if release in {"R10.8", "R10.10"}:
                        scenario["checks"]["precheck_lesson"] = True
                    if release == "R10.10":
                        scenario["checks"]["table_authoring"] = True
            path.write_text(json.dumps(report))
    return classroom_matrix


@pytest.fixture
def practice_matrix(build, classroom_matrix, monkeypatch):
    return _teaching_matrix(build, classroom_matrix, monkeypatch, "R9.0")


@pytest.fixture
def feedback_matrix(build, classroom_matrix, monkeypatch):
    return _teaching_matrix(build, classroom_matrix, monkeypatch, "R9.5")


@pytest.fixture
def portal_matrix(build, grader_matrix, monkeypatch):
    classroom = _classroom_matrix(grader_matrix, build, monkeypatch, 40)
    return _teaching_matrix(build, classroom, monkeypatch, "R10.4")


@pytest.fixture
def precheck_matrix(build, grader_matrix, monkeypatch):
    classroom = _classroom_matrix(grader_matrix, build, monkeypatch, 40)
    return _teaching_matrix(build, classroom, monkeypatch, "R10.8")


@pytest.fixture
def table_matrix(build, grader_matrix, monkeypatch):
    classroom = _classroom_matrix(grader_matrix, build, monkeypatch, 40)
    (classroom / "Autograde-Prepare.py").write_bytes(b"standalone preparation utility")
    return _teaching_matrix(build, classroom, monkeypatch, "R10.10")


def test_practice_release_tools_agree_on_exact_installer_and_runner(build):
    module = build.__globals__
    pins, prior = module["R90_DIGESTS"], module["R89_DIGESTS"]
    assert module["PREVIOUS"]["R9.0"] == prior[KIT]
    assert set(pins) == set(prior)
    assert {k for k in pins if pins[k] != prior[k]} == {KIT, RUNNER, "Autograde-Classroom.pyz"}
    assert all(re.fullmatch("[0-9a-f]{64}", digest) for digest in pins.values())
    renderer = runpy.run_path(str(module["HERE"] / "render_python_capacity.py"))
    assert pins["Autograde-Classroom.pyz"] == "d1d73499a008ba925ef328f24bf7f04bc329bff256660288fd9f6d824f527bd4"
    assert renderer["RELEASES"][pins[KIT]] == ("R9.0", pins[RUNNER])
    assert renderer["RELEASE_CHECKS"]["R9.0"] == {
        *module["TRIALS"]["R9.0"][1]["fresh"][1].split(), "capacity"}


def test_practice_evaluation_ships_three_linked_reports_and_matching_operator_commands(build, practice_matrix):
    first, second = (practice_matrix.parent / name for name in ("one.zip", "two.zip"))
    (practice_matrix / "ubuntu-class.html").write_text("unverified recording")
    for path in (first, second):
        result = build(practice_matrix, path, "R9.0")
        assert result["files"] == 16 and not result["production_approved"]
    assert first.read_bytes() == second.read_bytes()
    with zipfile.ZipFile(first) as archive:
        pins = build.__globals__["R90_DIGESTS"]
        previous = build.__globals__["PREVIOUS"]["R9.0"]
        guide = archive.read("README.md").decode()
        assert "{{" not in guide and pins[RUNNER] in guide and "--sha256 " + pins[KIT] in guide
        assert "--previous-sha256 " + previous in guide and "instructor-practice-r8.9-r9.0" in guide
        assert "예제로 수업 시작" in guide and "practice_revert" in guide
        pages = {"Python-Readiness.html", "mac-class.html", "ubuntu-class.html"}
        assert set(re.findall(r"\]\(([^)]+)\)", guide)) == pages
        assert sorted(archive.read("SHA256SUMS").decode().splitlines()) == sorted(
            f"{hashlib.sha256(archive.read(n)).hexdigest()}  {n}" for n in archive.namelist() if n != "SHA256SUMS")
        for name in pages:
            html = archive.read(name).decode()
            assert set(re.findall(r'href="([^"]+)"', html)) == pages - {name}
            assert html.count('aria-current="page"') == 1 and "기관 평가판 · R9.0" in html
            assert "<script" not in html and "unverified recording" not in html
            if name == "Python-Readiness.html":
                assert "R8.9 → R9.0 → R8.9" in html and "첫 제출 전 연습" in html
                assert html.count("19 / 19 통과") == html.count("20 / 20 통과") == 2
                assert "연습 화면 경로 해제와 새 검증 기록 보존" in html
            else:
                assert "20개 항목 통과" in html
                assert ("60명의 제출 120건" if name == "mac-class.html" else "40명의 제출 80건") in html


@pytest.mark.parametrize("system", ["mac", "ubuntu"])
@pytest.mark.parametrize("kind,index,field", [
    ("class", 0, "practice"), ("class", 0, "capacity"), ("class", 0, "direct_claim_route"),
    ("switch", 0, "practice"), ("switch", 1, "practice"), ("switch", 1, "teaching"),
    ("switch", 1, "practice_transition"), ("switch", 1, "practice_revert"),
    ("switch", 1, "previous_sha256"), ("switch", 1, "runner_sha256"), ("class", 0, "kit_sha256"),
])
def test_practice_evaluation_rejects_stale_or_incomplete_records(build, practice_matrix, system, kind, index, field):
    path = practice_matrix / f"{system}-{kind}.json"
    report = json.loads(path.read_text())
    if field.endswith("_sha256"):
        prior = build.__globals__["R89_DIGESTS"]
        report[field] = dict(previous_sha256=build.__globals__["R86_DIGESTS"][KIT],
                             runner_sha256=prior[RUNNER], kit_sha256=prior[KIT])[field]
    else:
        del report["runs"][index]["checks"][field]
    path.write_text(json.dumps(report))
    output = practice_matrix.parent / "unverified.zip"
    with pytest.raises(ValueError):
        build(practice_matrix, output, "R9.0")
    assert not output.exists()


def test_selected_feedback_kit_uses_reviewed_servers_and_current_launcher(build):
    module = build.__globals__
    pins, old = module["R95_DIGESTS"], module["R90_DIGESTS"]
    assert module["PREVIOUS"]["R9.5"] == "e9b3219b61f182dab474737c3485ac6ec6810d37fb2bef51fbc5e40202f98917"
    assert set(pins) == set(old)
    assert {k for k in pins if pins[k] != old[k]} == {KIT, RUNNER, "Autograde-Classroom.pyz"}
    assert all(re.fullmatch("[0-9a-f]{64}", digest) for digest in pins.values())
    launcher = runpy.run_path(str(module["HERE"] / "classroom_trial.py"))
    renderer = runpy.run_path(str(module["HERE"] / "render_python_capacity.py"))
    assert (launcher["RELEASE"], launcher["KIT_SHA"], launcher["RUNNER_SHA"]) == ("R9.5", pins[KIT], pins[RUNNER])
    assert renderer["RELEASES"][pins[KIT]] == ("R9.5", pins[RUNNER])
    assert renderer["RELEASE_CHECKS"]["R9.5"] == {
        *module["TRIALS"]["R9.5"][1]["fresh"][1].split(), "capacity"}


def test_selected_feedback_report_binds_the_verification_guide_to_the_actual_release(build, feedback_matrix):
    first, second = (feedback_matrix.parent / name for name in ("one.zip", "two.zip"))
    for path in (first, second):
        result = build(feedback_matrix, path, "R9.5")
        assert result["files"] == 16 and result["production_approved"] is False
    assert first.read_bytes() == second.read_bytes()
    with zipfile.ZipFile(first) as archive:
        guide = archive.read("README.md").decode()
        pins = build.__globals__["R95_DIGESTS"]
        assert "{{" not in guide and pins[RUNNER] in guide and "--sha256 " + pins[KIT] in guide
        assert "--previous-sha256 " + build.__globals__["PREVIOUS"]["R9.5"] in guide
        assert "receipt-feedback-r9.3-r9.5" in guide and "feedback_revert" in guide
        assert "신규 설치 | 23" in guide and "R9.3 → R9.5 → R9.3 | 27" in guide and "동시 수업 | 24" in guide
        assert "코드·이력 보기" in guide and "이력·코드 확인" in guide
        pages = {"Python-Readiness.html", "mac-class.html", "ubuntu-class.html"}
        assert set(re.findall(r"\]\(([^)]+)\)", guide)) == pages
        for name in pages:
            page = archive.read(name).decode()
            assert "기관 평가판 · R9.5" in page and "R9.0" not in page
            assert set(re.findall(r'href="([^"]+)"', page)) == pages - {name}
            assert page.count('aria-current="page"') == 1 and "<script" not in page
            if name == "Python-Readiness.html":
                assert page.count("23 / 23 통과") == page.count("27 / 27 통과") == 2
                assert page.count("<li>") == 100
                assert "R9.3 → R9.5 → R9.3" in page and "비공개 입출력 숨김" in page
                assert "최신 60점 · 이전 최고 100점" in page and "테스트 3·4" in page
            else:
                assert "24개 항목 통과" in page
        assert sorted(archive.read("SHA256SUMS").decode().splitlines()) == sorted(
            f"{hashlib.sha256(archive.read(n)).hexdigest()}  {n}" for n in archive.namelist() if n != "SHA256SUMS")


@pytest.mark.parametrize("system", ["mac", "ubuntu"])
@pytest.mark.parametrize("kind,index,field", [
    ("class", 0, "receipt_feedback"), ("class", 0, "workshop_catalog"),
    ("switch", 0, "receipt_feedback"), ("switch", 0, "grading_progress"),
    ("switch", 1, "receipt_feedback"), ("switch", 1, "feedback_transition"),
    ("switch", 1, "feedback_revert"), ("switch", 1, "progress_rollback"),
    ("switch", 1, "case_regressed"), ("switch", 1, "case_repeated"),
    ("switch", 1, "previous_sha256"), ("class", 0, "runner_sha256"),
])
def test_selected_feedback_requires_completed_checks_on_both_hosts(build, feedback_matrix, system, kind, index, field):
    path = feedback_matrix / f"{system}-{kind}.json"
    data = json.loads(path.read_text())
    if field.endswith("_sha256"):
        data[field] = build.__globals__["R90_DIGESTS"][KIT if field == "previous_sha256" else RUNNER]
    else:
        del data["runs"][index]["checks"][field]
    path.write_text(json.dumps(data))
    output = feedback_matrix.parent / "unverified.zip"
    with pytest.raises(ValueError):
        build(feedback_matrix, output, "R9.5")
    assert not output.exists()


def test_portal_kit_requires_the_approved_launcher_and_r98_transition(build):
    module = build.__globals__
    pins, old = module["R104_DIGESTS"], module["R95_DIGESTS"]
    assert set(pins) == set(old)
    assert {name for name in pins if pins[name] != old[name]} == {KIT, RUNNER, "Autograde-Classroom.pyz"}
    assert module["PREVIOUS"]["R10.4"] == "52c7f942840ec99a52ddd26fde82bc618a91c32fa8842ab4799bddcbec6c19fc"
    renderer = runpy.run_path(str(module["HERE"] / "render_python_capacity.py"))
    assert renderer["RELEASES"][pins[KIT]] == ("R10.4", pins[RUNNER])
    assert renderer["RELEASE_CHECKS"]["R10.4"] == {
        *module["TRIALS"]["R10.4"][1]["fresh"][1].split(), "capacity"}
    # The launcher embeds its release's capacity renderer. Preserve the archived
    # R10.4 digest rather than rebuilding that binary with a newer renderer.
    assert pins[RUNNER] == "1c584880afa483f437a6795e79388b531be7c65372987acbcdf3d97b06b5e1ca"
    assert pins["Autograde-Classroom.pyz"] == "93bca3fa29784bbba2dc8532671942076b9604edaf09d7e72299d8ab1d0d0eaa"


def test_portal_kit_compares_same_size_trials_and_links_verified_reports(build, portal_matrix):
    output = portal_matrix.parent / "operator.zip"
    result = build(portal_matrix, output, "R10.4")
    assert result["files"] == 16 and result["production_approved"] is False
    with zipfile.ZipFile(output) as archive:
        pins = build.__globals__["R104_DIGESTS"]
        previous = build.__globals__["PREVIOUS"]["R10.4"]
        guide = archive.read("README.md").decode()
        assert "{{" not in guide and pins[RUNNER] in guide and "--sha256 " + pins[KIT] in guide
        assert "--previous-sha256 " + previous in guide and "python-portal-practice-r9.8-r10.4" in guide
        assert "portal_practice_revert" in guide
        pages = {"Python-Readiness.html", "mac-class.html", "ubuntu-class.html"}
        assert set(re.findall(r"\]\(([^)]+)\)", guide)) == pages
        for name in pages:
            html = archive.read(name).decode()
            assert set(re.findall(r'href="([^"]+)"', html)) == pages - {name}
            assert html.count('aria-current="page"') == 1 and "<script" not in html
            assert "기관 평가판 · R10.4" in html and "연습 ZIP" in html
            assert "Mac 40명" in html and "Ubuntu 40명" in html and "Mac 60명" not in html
            if name == "Python-Readiness.html":
                assert html.count("25 / 25 통과") == html.count("29 / 29 통과") == 2
                assert "R9.8 → R10.4 → R9.8" in html and "R9.8로 복귀 후 연습 파일 접근 차단" in html
            else:
                assert "26개 항목 통과" in html and "40명의 제출 80건" in html
        assert sorted(archive.read("SHA256SUMS").decode().splitlines()) == sorted(
            f"{hashlib.sha256(archive.read(n)).hexdigest()}  {n}" for n in archive.namelist() if n != "SHA256SUMS")


@pytest.mark.parametrize("host", ["mac", "ubuntu"])
@pytest.mark.parametrize("kind,index,field", [
    ("class", 0, "portal_practice"), ("class", 0, "web_results_scope"),
    ("class", 0, "wrong_size"), ("switch", 0, "portal_practice"), ("switch", 0, "web_results_scope"),
    ("switch", 1, "portal_practice"), ("switch", 1, "portal_practice_transition"),
    ("switch", 1, "portal_practice_revert"), ("switch", 1, "feedback_rollback"),
    ("switch", 1, "previous_sha256"), ("switch", 1, "unexpected_check"),
])
def test_portal_kit_rejects_missing_stale_or_unexpected_evidence(build, portal_matrix, host, kind, index, field):
    path = portal_matrix / f"{host}-{kind}.json"
    data = json.loads(path.read_bytes())
    checks = data["runs"][index]["checks"]
    if field == "previous_sha256":
        data[field] = build.__globals__["PREVIOUS"]["R9.5"]
    elif field == "wrong_size":
        data["runs"][index]["capacity"] = synthetic(60)["runs"][0]["capacity"]
    elif field == "unexpected_check":
        checks["portal_practice_rollback"] = True
    else:
        del checks[field]
    path.write_text(json.dumps(data))
    output = portal_matrix.parent / "unverified.zip"
    with pytest.raises(ValueError):
        build(portal_matrix, output, "R10.4")
    assert not output.exists()


def test_precheck_kit_binds_r104_predecessor_and_unchanged_classroom_requirements(build, tmp_path):
    module = build.__globals__
    release = "R10.8"
    pins, prior = module["R108_DIGESTS"], module["R104_DIGESTS"]
    assert set(pins) == set(prior)
    assert {key for key in pins if pins[key] != prior[key]} == {KIT, RUNNER, "Autograde-Classroom.pyz"}
    assert module["PREVIOUS"][release] == prior[KIT] == "bcf704bf59d4403dbd4478fd38ea4d1ca5a557db9ac965cb21ca7e29b3e4e1b4"
    assert all(re.fullmatch("[0-9a-f]{64}", digest) for digest in pins.values())
    renderer = runpy.run_path(str(module["HERE"] / "render_python_capacity.py"))
    launcher = runpy.run_path(str(module["HERE"] / "build_classroom_trial.py"))
    assert renderer["RELEASES"][pins[KIT]] == (release, pins[RUNNER])
    assert launcher["build"](tmp_path.resolve() / "trial.pyz", release=release) == pins["Autograde-Classroom.pyz"]
    hosts, scenarios = module["TRIALS"][release]
    assert hosts == {"mac-switch.json": ("fresh", "upgrade"), "ubuntu-switch.json": ("fresh", "upgrade")}
    fresh = set(scenarios["fresh"][1].split())
    upgrade = set(scenarios["upgrade"][1].split())
    previous = module["TRIALS"]["R10.4"][1]
    assert fresh == set(previous["fresh"][1].split()) | {"precheck_lesson"}
    assert renderer["RELEASE_CHECKS"][release] == fresh | {"capacity"}
    assert upgrade == (
        set(previous["upgrade"][1].split()) - {"portal_practice_transition", "portal_practice_revert"}
        | {"portal_practice_rollback", "precheck_lesson", "precheck_transition", "precheck_revert"})


def test_precheck_kit_reports_verified_host_timings_and_offline_lesson(build, precheck_matrix):
    path = precheck_matrix / "ubuntu-class.json"
    data = json.loads(path.read_text())
    metrics = data["runs"][0]["capacity"]
    metrics["first_result_seconds"]["p95"] = 12.345
    metrics["final_result_seconds"]["p95"] = 16.714
    path.write_text(json.dumps(data))
    outputs = [precheck_matrix.parent / f"bundle-{n}.zip" for n in (1, 2)]
    for output in outputs:
        result = build(precheck_matrix, output, "R10.8")
        assert result["files"] == 16 and result["production_approved"] is False
    assert outputs[0].read_bytes() == outputs[1].read_bytes()
    with zipfile.ZipFile(outputs[0]) as archive:
        pins = build.__globals__["R108_DIGESTS"]
        guide = archive.read("README.md").decode()
        assert "{{" not in guide and pins[RUNNER] in guide and "--sha256 " + pins[KIT] in guide
        assert "--previous-sha256 " + build.__globals__["R104_DIGESTS"][KIT] in guide
        assert "python-precheck-r10.4-r10.8" in guide and "R10.7 시연 ZIP" in guide
        assert "신규 설치 | 26" in guide and "R10.4 → R10.8 → R10.4 | 31" in guide and "동시 수업 | 27" in guide
        assert all(check in guide for check in ("precheck_lesson", "precheck_transition", "precheck_revert",
                                                "portal_practice_rollback", "문법 점검 예시 열기", "print("))
        pages = {"Python-Readiness.html", "mac-class.html", "ubuntu-class.html"}
        assert set(re.findall(r"\]\(([^)]+)\)", guide)) == pages
        for name in pages:
            html = archive.read(name).decode()
            assert set(re.findall(r'href="([^"]+)"', html)) == pages - {name}
            assert html.count('aria-current="page"') == 1 and "<script" not in html
            assert "기관 평가판 · R10.8" in html and "R9.8" not in html and "R10.7" not in html
            assert "Mac 40명" in html and "Ubuntu 40명" in html
            if name == "Python-Readiness.html":
                assert html.count("26 / 26 통과") == html.count("31 / 31 통과") == 2
                assert html.count("<li>") == 114 and "R10.4 → R10.8 → R10.4" in html
                assert "R10.4 복귀 후 연습 ZIP" in html and "문법 점검 예시 열기" in html
                assert "<summary>힌트 보기" in html and "<summary>수정 예시 보기" in html
                assert "if n &gt; 5:" in html and "P95" in html
                assert 'Ubuntu<small>40명 · 제출 80건</small></th><td>12.345초</td><td>16.714초</td>' in html
                assert 'Mac<small>40명 · 제출 80건</small></th><td>23.300초</td><td>26.000초</td>' in html
            else:
                assert "27개 항목 통과" in html and "40명의 제출 80건" in html
        assert sorted(archive.read("SHA256SUMS").decode().splitlines()) == sorted(
            f"{hashlib.sha256(archive.read(n)).hexdigest()}  {n}" for n in archive.namelist() if n != "SHA256SUMS")


@pytest.mark.parametrize("host", ["mac", "ubuntu"])
@pytest.mark.parametrize("kind,index,field", [
    ("class", 0, "precheck_lesson"), ("class", 0, "wrong_size"), ("class", 0, "wrong_python"),
    ("class", 0, "runner_sha256"), ("class", 0, "missing"),
    ("switch", 0, "missing"), ("switch", 0, "precheck_lesson"), ("switch", 0, "web_results_scope"),
    ("switch", 1, "precheck_lesson"), ("switch", 1, "precheck_transition"), ("switch", 1, "precheck_revert"),
    ("switch", 1, "portal_practice_rollback"), ("switch", 1, "portal_practice_revert"),
    ("switch", 1, "previous_sha256"), ("switch", 1, "kit_sha256"), ("switch", 1, "failed"),
])
def test_precheck_kit_rejects_partial_mixed_or_stale_trials(build, precheck_matrix, host, kind, index, field):
    path = precheck_matrix / f"{host}-{kind}.json"
    report = json.loads(path.read_bytes())
    checks = report["runs"][index]["checks"]
    if field == "previous_sha256":
        report[field] = build.__globals__["PREVIOUS"]["R10.4"]
    elif field in {"kit_sha256", "runner_sha256"}:
        report[field] = build.__globals__["R104_DIGESTS"][KIT if field == "kit_sha256" else RUNNER]
    elif field == "wrong_size":
        report["runs"][index]["capacity"] = synthetic(60)["runs"][0]["capacity"]
    elif field == "wrong_python":
        report["python"] = "3.12.20"
    elif field == "portal_practice_revert":
        checks[field] = True
    elif field == "failed":
        checks["precheck_lesson"] = False
    elif field != "missing":
        del checks[field]
    if field == "missing":
        path.unlink()
    else:
        path.write_text(json.dumps(report))
    output = precheck_matrix.parent / "unverified.zip"
    with pytest.raises(ValueError):
        build(precheck_matrix, output, "R10.8")
    assert not output.exists()


def test_table_kit_binds_previous_kit_and_exact_classroom_tool(build, tmp_path):
    module = build.__globals__
    release = "R10.10"
    pins, prior = module["R1010_DIGESTS"], module["R108_DIGESTS"]
    assert "R10.9" not in module["TRIALS"]
    assert set(pins) == set(prior) | {"Autograde-Prepare.py"}
    assert {key for key in prior if pins[key] != prior[key]} == {KIT, RUNNER, "Autograde-Classroom.pyz"}
    assert pins["Autograde-Prepare.py"] == hashlib.sha256(
        (module["HERE"] / "prepare_python_install_cache.py").read_bytes()).hexdigest()
    assert module["PREVIOUS"][release] == prior[KIT] == "0b817534bff5c518949477f023ecf6ca88109e6e23fbdd98c49ccf7128785d44"
    assert all(re.fullmatch("[0-9a-f]{64}", digest) for digest in pins.values())
    renderer = runpy.run_path(str(module["HERE"] / "render_python_capacity.py"))
    launcher = runpy.run_path(str(module["HERE"] / "build_classroom_trial.py"))
    assert renderer["RELEASES"][pins[KIT]] == (release, pins[RUNNER])
    assert launcher["build"](tmp_path.resolve() / "trial.pyz", release=release) == pins["Autograde-Classroom.pyz"]
    hosts, scenarios = module["TRIALS"][release]
    assert hosts == {"mac-switch.json": ("fresh", "upgrade"), "ubuntu-switch.json": ("fresh", "upgrade")}
    fresh = set(scenarios["fresh"][1].split())
    upgrade = set(scenarios["upgrade"][1].split())
    previous = module["TRIALS"]["R10.8"][1]
    assert fresh == set(previous["fresh"][1].split()) | {"table_authoring"}
    assert renderer["RELEASE_CHECKS"][release] == fresh | {"capacity"}
    assert upgrade == (
        set(previous["upgrade"][1].split()) - {"precheck_transition", "precheck_revert"}
        | {"table_authoring", "table_transition", "table_revert"})


def test_table_kit_includes_dry_run_with_student_boundary_and_rollback(build, table_matrix):
    outputs = [table_matrix.parent / f"kit-{number}.zip" for number in (1, 2)]
    for output in outputs:
        result = build(table_matrix, output, "R10.10")
        assert result["files"] == 17 and result["production_approved"] is False
    assert outputs[0].read_bytes() == outputs[1].read_bytes()
    with zipfile.ZipFile(outputs[0]) as archive:
        guide = archive.read("README.md").decode()
        pins = build.__globals__["R1010_DIGESTS"]
        assert "{{" not in guide and pins[RUNNER] in guide and "--sha256 " + pins[KIT] in guide
        assert "--previous-sha256 " + build.__globals__["R108_DIGESTS"][KIT] in guide
        assert "python-table-r10.8-r10.10" in guide and "R10.9 시연 ZIP" in guide
        assert pins["Autograde-Prepare.py"] in guide and "16개 파일" in guide
        assert archive.read("Autograde-Prepare.py") == (table_matrix / "Autograde-Prepare.py").read_bytes()
        for action in ("prepare", "verify", "classroom"):
            assert f'python3.12 -IB Autograde-Prepare.py {action} --cache "$HOME/ag-r1010-cache"' in guide
        assert "--class-size 40 --output ./trial-local" in guide and "이 장비" in guide
        assert "컴퓨터 전체의 인터넷 연결을 차단하지 않습니다" in guide
        assert "ECONNRESET" in guide and "외부에 올리거나" in guide
        assert "Autograde-Classroom.pyz --class-size 40 --output ./trial-retry-01" in guide
        assert "신규 설치 | 27" in guide and "R10.8 → R10.10 → R10.8 | 32" in guide and "동시 수업 | 28" in guide
        assert all(value in guide for value in ("table_authoring", "table_transition", "table_revert",
                                                "학생 미리보기", "표에서 여러 테스트 추가", "덧셈 예시 넣기",
                                                "print(abs(x + y))", "문법 점검 예시 열기"))
        pages = {"Python-Readiness.html", "mac-class.html", "ubuntu-class.html"}
        assert set(re.findall(r"\]\(([^)]+)\)", guide)) == pages
        for name in pages:
            html = archive.read(name).decode()
            assert set(re.findall(r'href="([^"]+)"', html)) == pages - {name}
            assert html.count('aria-current="page"') == 1 and "<script" not in html
            assert "기관 평가판 · R10.10" in html and "R10.4" not in html and "R10.9" not in html
            assert "Mac 40명" in html and "Ubuntu 40명" in html
            assert not any(value in html for value in ("-10 1", "print(abs(x + y))", "print(x + y)", "990001"))
            if name == "Python-Readiness.html":
                assert html.count("27 / 27 통과") == html.count("32 / 32 통과") == 2
                assert html.count("<li>") == 118 and "R10.8 → R10.10 → R10.8" in html
                assert "R10.8 복귀 후 연습 ZIP" in html and "R10.8 복귀 후 표 입력 도구" in html
                assert "표에서 여러 테스트 추가" in html and "학생 미리보기" in html
                assert "문법 점검 예시 열기" in html and "<summary>힌트 보기" in html
                assert html.count("40명 · 제출 80건") == 2 and "P95" in html
            else:
                assert "28개 항목 통과" in html and "40명의 제출 80건" in html
        assert sorted(archive.read("SHA256SUMS").decode().splitlines()) == sorted(
            f"{hashlib.sha256(archive.read(n)).hexdigest()}  {n}" for n in archive.namelist() if n != "SHA256SUMS")


@pytest.mark.parametrize("change", ["absent", "swapped", "oversized"])
def test_table_kit_requires_exact_dependency_preparer(build, table_matrix, change, monkeypatch):
    path = table_matrix / "Autograde-Prepare.py"
    if change == "absent":
        path.unlink()
    elif change == "swapped":
        path.write_bytes(path.read_bytes()[:-1] + b"x")
    else:
        path.write_bytes(b" " * ((1 << 20) + 1))
        monkeypatch.setitem(build.__globals__["R1010_DIGESTS"], path.name, hashlib.sha256(path.read_bytes()).hexdigest())
    out = table_matrix.parent / "unchecked-helper.zip"
    with pytest.raises(ValueError, match="Autograde-Prepare.py"):
        build(table_matrix, out, "R10.10")
    assert not out.exists()


@pytest.mark.parametrize("host", ["mac", "ubuntu"])
@pytest.mark.parametrize("kind,index,field", [
    ("class", 0, "table_authoring"), ("class", 0, "wrong_size"), ("class", 0, "runner_sha256"),
    ("class", 0, "precheck_lesson"), ("switch", 0, "table_authoring"), ("switch", 0, "web_results_scope"),
    ("switch", 1, "table_authoring"), ("switch", 1, "table_transition"), ("switch", 1, "table_revert"),
    ("switch", 1, "portal_practice_rollback"), ("switch", 1, "precheck_lesson"), ("switch", 1, "precheck_revert"),
    ("switch", 1, "previous_sha256"), ("switch", 1, "kit_sha256"), ("switch", 1, "failed"),
])
def test_table_kit_rejects_cross_release_and_missing_evidence(build, table_matrix, host, kind, index, field):
    path = table_matrix / f"{host}-{kind}.json"
    report = json.loads(path.read_bytes())
    checks = report["runs"][index]["checks"]
    if field == "previous_sha256":
        report[field] = build.__globals__["PREVIOUS"]["R10.8"]
    elif field in {"kit_sha256", "runner_sha256"}:
        report[field] = build.__globals__["R108_DIGESTS"][KIT if field == "kit_sha256" else RUNNER]
    elif field == "wrong_size":
        report["runs"][index]["capacity"] = synthetic(60)["runs"][0]["capacity"]
    elif field == "precheck_revert":
        checks[field] = True
    elif field == "failed":
        checks["table_authoring"] = False
    else:
        del checks[field]
    path.write_text(json.dumps(report))
    output = table_matrix.parent / "partial.zip"
    with pytest.raises(ValueError):
        build(table_matrix, output, "R10.10")
    assert not output.exists()
