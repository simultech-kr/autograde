"""The classroom handoff only includes the reviewed public ZIP and locally built tool."""
from hashlib import sha256
import io
import json
from pathlib import Path
import runpy
import tarfile
from zipfile import ZipFile

import pytest


builder = runpy.run_path(str(Path(__file__).parents[2] / "scripts/build_field_handoff.py"))
build = builder["build"]
field = builder["field"]


def test_reject_arbitrary_or_aliased_archive_before_unpack(monkeypatch, tmp_path):
    target = tmp_path / builder["OUTPUT"]
    kit = tmp_path / "bad.tar.gz"
    kit.write_bytes(b"unreviewed")
    monkeypatch.setattr(tarfile, "open", lambda *_a, **_k: pytest.fail("untrusted input opened"))
    with pytest.raises(ValueError, match="R10.46"):
        build(kit, output=target)
    alias = tmp_path / "alias"
    alias.symlink_to(kit)
    with pytest.raises(ValueError):
        build(alias, output=target)
    assert not target.exists()


@pytest.fixture
def synthetic(tmp_path, monkeypatch):
    package = io.BytesIO()
    data = dict(bridge="<script>function bridge(){}</script>", worker="test",
                version="preview", assets={}, notices=[], pyodide="public")
    with ZipFile(package, "w") as z:
        z.writestr("Autograde-Python-Lab.html", '<script type="application/json" id="data">' +
                   json.dumps(data).replace("<", r"\u003c") + "</script>")
    raw = package.getvalue()
    archive = tmp_path / "source.tar.gz"
    with tarfile.open(archive, mode="w:gz") as t:
        for name, payload in (("release/" + builder["LAB"][0], raw), ("private.zip", b"PRIVATE_SOLUTION")):
            entry = tarfile.TarInfo("Autograde-Institution-Python/source/" + name)
            entry.size = len(payload)
            t.addfile(entry, io.BytesIO(payload))

    def station(path, *, room):
        assert room is True
        path.write_bytes(b"station")
        return dict(runner_sha256=builder["RUNNER"], sha256=sha256(b"station").hexdigest())

    monkeypatch.setattr(builder["station"], "build", station)
    monkeypatch.setitem(build.__globals__, "ARCHIVE", sha256(archive.read_bytes()).hexdigest())
    monkeypatch.setitem(build.__globals__, "LAB", (builder["LAB"][0], len(raw), sha256(raw).hexdigest()))
    return archive, raw, tmp_path / builder["OUTPUT"]


def test_packaging_scope_and_deterministic_rebuild(synthetic):
    archive, raw, target = synthetic
    report = build(archive, output=target)
    assert report == build(archive, check=target) and report["production_approved"] is False
    with ZipFile(target) as z:
        entries = {k:z.read(k) for k in z.namelist()}
    assert set(entries) == {"Autograde-Python-Lab.zip", "START.html", "Autograde-Station.pyz", "SHA256SUMS"}
    assert entries["Autograde-Python-Lab.zip"] == raw
    assert all(b"PRIVATE_SOLUTION" not in v for v in entries.values())
    assert entries.pop("SHA256SUMS").decode() == "".join(
        f"{sha256(v).hexdigest()}  {k}\n" for k, v in sorted(entries.items()))
    page = entries["START.html"].decode()
    assert all(marker in page for marker in ("autograde.field.v3", "autograde.station.v2", "report.room !== room.id",
                                              "점검 요청서 받기", "--room ", "connect-src 'none'"))
    assert "기관 설치 ZIP의" not in page and "R10.39" not in page
    with pytest.raises(ValueError):
        build(archive, output=target)
    target.write_bytes(b"changed")
    with pytest.raises(ValueError):
        build(archive, check=target)


@pytest.mark.parametrize("part", ["LAB", "RUNNER"])
def test_reject_nested_mismatch_even_in_valid_archive(synthetic, monkeypatch, part):
    archive, raw, target = synthetic
    monkeypatch.setitem(build.__globals__, part,
                        (builder["LAB"][0], len(raw), "b"*64) if part == "LAB" else "a"*64)
    with pytest.raises(ValueError, match="검토"):
        build(archive, output=target)
    assert not target.exists()


def _current_inputs(tmp_path, monkeypatch, tarball, *, decimal=False):
    """Pin classroom archive bytes separately from the disjoint mock editions."""
    standard, google = tarball.read_bytes(), tarball.read_bytes() + b"\0"
    editions = {"standard": standard, "google": google}
    pins = {name: sha256(raw).hexdigest() for name, raw in editions.items()}
    monkeypatch.setitem(build.__globals__, "DECIMAL_KITS" if decimal else "KITS", pins)

    def repack(items):
        saved = tmp_path / "institution.zip"
        with ZipFile(saved, "w") as outer:
            for name, data in items:
                outer.writestr(name + "/Autograde-Institution-Python.tar.gz", data)
            outer.writestr("instructor/private.zip", b"MUST_NOT_LEAK")
        key = "DECIMAL_INSTITUTION" if decimal else "INSTITUTION"
        monkeypatch.setitem(build.__globals__, key, sha256(saved.read_bytes()).hexdigest())
        return saved

    return editions, repack


@pytest.mark.parametrize("reason", ["missing", "swapped", "duplicated", "changed"])
@pytest.mark.parametrize("decimal", [False, True])
def test_current_bundle_checks_both_nested_installers_even_after_outer_validation(synthetic, monkeypatch, reason, decimal):
    source, _, target = synthetic
    editions, repack = _current_inputs(target.parent, monkeypatch, source, decimal=decimal)
    if reason == "missing":
        saved = repack([("standard", editions["standard"])])
    elif reason == "duplicated":
        with pytest.warns(UserWarning, match="Duplicate"):
            saved = repack([*editions.items(), ("google", editions["google"])])
    elif reason == "swapped":
        saved = repack([("standard", editions["google"]), ("google", editions["standard"])])
    else:
        saved = repack([("standard", editions["standard"]), ("google", b"different")])
    with pytest.raises(ValueError, match="기관 ZIP"):
        build(saved, output=target)
    assert not target.exists()


def test_current_handoff_and_individual_equivalence(synthetic, monkeypatch):
    source, lab, legacy = synthetic
    editions, repack = _current_inputs(legacy.parent, monkeypatch, source)
    whole = repack(editions.items())
    target = legacy.with_name("Autograde-Field-R10.49.7.zip")
    with pytest.raises(ValueError, match="R10.49.7"):
        build(whole, output=legacy)
    with pytest.raises(ValueError, match="연결 도구"):
        build(whole, output=target)
    # The legacy test archive is synthetic, so prefer the actual current
    # edition over its legacy digest when checking the two individual inputs.
    monkeypatch.setitem(build.__globals__, "ARCHIVE", "f" * 64)
    blob = io.BytesIO()
    with ZipFile(blob, "w") as station:
        station.writestr("__main__.py", b'RELEASE="R10.46"')
        station.writestr("isolated.py", b"x=42")
    details = blob.getvalue()
    monkeypatch.setitem(build.__globals__, "STATION", sha256(details).hexdigest())

    def station_builder(path, *, room):
        assert room
        path.write_bytes(details)
        return dict(runner_sha256=builder["RUNNER"])

    monkeypatch.setattr(builder["station"], "build", station_builder)
    report = build(whole, output=target)
    assert report["release"] == "R10.49.7" and report["production_approved"] is False
    for name, raw in editions.items():
        archive = legacy.parent / (name + ".tar.gz")
        archive.write_bytes(raw)
        assert build(archive, check=target) == report
    with ZipFile(target) as bundle:
        assert set(bundle.namelist()) == {"Autograde-Python-Lab.zip", "START.html", "Autograde-Station.pyz", "SHA256SUMS"}
        assert bundle.read("Autograde-Python-Lab.zip") == lab
        assert all(b"MUST_NOT_LEAK" not in bundle.read(name) for name in bundle.namelist())
        page = bundle.read("START.html").decode()
        assert "R10.46" not in page and target.name in page and "autograde.field.v4" in page
        assert "report.portal_release === 'R10.49.7'" in page
        probe = bundle.read("Autograde-Station.pyz")
        assert sha256(probe).hexdigest() == report["station_sha256"]
        with ZipFile(io.BytesIO(probe)) as packed:
            assert packed.read("__main__.py") == b'RELEASE="R10.49.7"'
            assert packed.read("isolated.py") == b"x=42"


def test_decimal_handoff_binds_runner_isolation_lesson_and_anonymous_schema(synthetic, monkeypatch):
    source, lab, legacy = synthetic
    editions, repack = _current_inputs(legacy.parent, monkeypatch, source, decimal=True)
    bundle = repack(editions.items())
    target = legacy.with_name("Autograde-Field-R10.49.9.zip")
    with pytest.raises(ValueError, match="실행기"):
        build(bundle, output=target)
    monkeypatch.setitem(build.__globals__, "ARCHIVE", "f" * 64)
    base = io.BytesIO()
    with ZipFile(base, "w") as station:
        station.writestr("__main__.py", 'RELEASE="R10.46"')
        station.writestr("portal_station_http.py", builder["OLD_FRAME"])
        station.writestr("portal_station_browser.py", r'const code = "n = int(input())\n"')
    data = base.getvalue()

    def station_builder(path, *, room):
        assert room
        path.write_bytes(data)
        return dict(runner_sha256=builder["DECIMAL_RUNNER"])

    monkeypatch.setattr(builder["station"], "build", station_builder)
    with pytest.raises(ValueError, match="연결 도구"):
        build(bundle, output=target)
    monkeypatch.setitem(build.__globals__, "DECIMAL_STATION", sha256(data).hexdigest())
    report = build(bundle, output=target)
    assert report["release"] == "R10.49.9" and not report["production_approved"]
    for edition, contents in editions.items():
        tarball = legacy.parent / (edition + ".tar.gz")
        tarball.write_bytes(contents)
        assert build(tarball, check=target) == report
    with ZipFile(target) as z:
        assert z.read("Autograde-Python-Lab.zip") == lab
        assert set(z.namelist()) == {"Autograde-Python-Lab.zip", "START.html", "Autograde-Station.pyz", "SHA256SUMS"}
        page = z.read("START.html").decode()
        assert "report.portal_release === 'R10.49.9'" in page and "autograde.field.v5" in page
        assert "R10.49.7" not in page and "덧셈" not in page and "MUST_NOT_LEAK" not in page
        assert "자전거 요금 예제 3개" in page and "30 → 100 → 30점" in page
        assert "최신 30점과 최고 100점" in page and "Autograde-Instructor-Python.zip" in page
        assert "function runOneInput(" in page and "assert not hasattr(sys," in page
        with ZipFile(io.BytesIO(z.read("Autograde-Station.pyz"))) as station:
            assert station.read("__main__.py") == b'RELEASE="R10.49.9"'
            assert b"assert getcontext().prec == 28" in station.read("portal_station_browser.py")
            assert station.read("portal_station_http.py") == builder["DECIMAL_FRAME"].encode()


def test_decimal_frame_is_the_actual_https_bridge_and_not_a_shared_interpreter():
    route = Path(__file__).resolve().parents[2] / "web/src/app/python-lab/frame/route.ts"
    bridge = route.read_text(encoding="utf-8").split("const bridge = String.raw`", 1)[1].split("`;", 1)[0]
    assert sha256(bridge.encode()).hexdigest() == builder["DECIMAL_FRAME"] != builder["OLD_FRAME"]
    assert "inputs:[inputs[results.length]]" in bridge and "new Worker(url)" in bridge


def test_dashboard_matches_reviewed_pack_and_both_application_kits():
    profiles = {name: (outer, editions) for name, outer, editions in builder["_profiles"]()}
    release = "R10.49.13"
    assert release == builder["DASHBOARD"] and release in builder["ISOLATED"]
    assert profiles[release] == (
        "8365cb9051fafb7b869ca4c04c97ffc6536e4eaf4db9199904c548f5251b42f5",
        {"standard": "dd2b90b541db4109d109ae5c5583e24610185d895b6947a58d304b748c50dec5",
         "google": "e9fd367c242c59aacb8e49973420ad56c0d4b244f2a702079d6f3bfe701031fd"},
    )


def render(release):
    controller = {key: field._text(field.STATIC / (key + ".js"))
                  for key in ("model", "room", "readiness", "network")}
    page = builder["_configure"](field._text(field.STATIC / "room.html"), controller, release=release)
    return page, controller


def test_dashboard_observations_are_edition_bound_and_explicit():
    page, scripts = render("R10.49.13")
    assert "대표하는 PC 한 대" in page and "Autograde-Field-R10.49.13.zip" in page
    assert "autograde.field.v8" in scripts["model"] and "autograde.field.v7" not in scripts["model"]
    assert "report.portal_release === 'R10.49.13'" in scripts["network"]
    assert "실습실 연결 1건" in scripts["readiness"]
    tasks = json.loads(scripts["room"].split("const tests = ")[1].split(";", 1)[0])
    keys = json.loads(scripts["model"].split("const observations = ")[1].split(";", 1)[0])
    assert keys == [key for key, _, _ in tasks] == [
        "installation", "publish", "login", "submit", "feedback", "turnover", "reconcile", "restore"]
    prompts = {key: text for key, _, text in tasks}
    assert "작업자 4개" in prompts["installation"] and "서버 버전" in prompts["installation"]
    assert "확인했어요" in prompts["feedback"] and "다른 계정" in prompts["feedback"]
    assert "탭만 닫으면" in prompts["turnover"] and "피드백" in prompts["restore"]
    _, old = render("R10.49.11")
    assert "autograde.field.v7" in old["model"] and "feedback" not in old["model"]
    assert "report.portal_release === 'R10.49.11'" in old["network"]


def test_seat_field_matches_reviewed_installers():
    profiles = {name: (outer, editions) for name, outer, editions in builder["_profiles"]()}
    release = "R10.49.14"
    assert release == builder["SEAT"] and release in builder["ISOLATED"]
    assert profiles[release][0] == "f9c5bbdf85e75cc0fe49191e82df46e52339a850b68ca85baac229a31451537d"
    assert profiles[release][1] == {
        "standard": "d12e895dd5a5875cc495b1e6774b18d2ab31505ca9cd56522949599f24bf72cf",
        "google": "b3d7a856844543ebc5006077a13c23ef82c6ae7797e317642ab9c03ff9c16443",
    }


def test_seat_requires_cancel_confirm_and_next_login_as_distinct_observations():
    page, scripts = render("R10.49.14")
    assert "대표하는 PC 한 대" in page and "Autograde-Field-R10.49.14.zip" in page
    assert "autograde.field.v9" in scripts["model"] and "autograde.field.v8" not in scripts["model"]
    assert "report.portal_release === 'R10.49.14'" in scripts["network"]
    assert "R10.49.13" not in page + "".join(scripts.values())
    tasks = json.loads(scripts["room"].split("const tests = ")[1].split(";", 1)[0])
    keys = json.loads(scripts["model"].split("const observations = ")[1].split(";", 1)[0])
    assert keys == [key for key, _, _ in tasks] == [
        "installation", "publish", "login", "submit", "feedback", "tabs", "turnover", "reconcile", "restore"]
    prompts = {key: text for key, _, text in tasks}
    assert "R10.49.14" in prompts["installation"]
    assert "피드백 확인 대기" in prompts["feedback"] and "30 → 100 → 30점" in prompts["feedback"]
    for text in ("미제출 답안 경고", "계속 작업하기", "코드가 유지", "다른 탭의 작업도 지우고 로그아웃",
                 "로그아웃 안내", "로그인 화면", "자동 제출은 없어야"):
        assert text in prompts["tabs"]
    for text in ("정리 완료", "학생 B", "코드·입력·점수·피드백", "좌석 사용을 중지"):
        assert text in prompts["turnover"]
    assert 'observations.tabs === "blocked"' in scripts["readiness"]
    _, old = render("R10.49.13")
    assert 'observations.tabs' not in old["readiness"] and "두 탭" not in old["room"]


def test_batch_field_matches_reviewed_installers():
    profiles = {name: (outer, editions) for name, outer, editions in builder["_profiles"]()}
    release = "R10.49.15"
    assert release == builder["BATCH"] and release in builder["ISOLATED"]
    assert profiles[release][0] == "e98f58b706138c4d56ad8f2a3d37572fc16d6d757ab5fbc86464075cf37b4573"
    assert profiles[release][1] == {
        "standard": "e9a9a98827f3eb742d572d1be1c267adf7fa22bab1379e150815d1574168769c",
        "google": "e09818681e1d64297a0cf7885c8045e6c8f26f7169e4a88e66f4fc69d74f1bab",
    }


def test_batch_field_records_selection_and_acknowledgement_separately():
    page, scripts = render("R10.49.15")
    assert "Autograde-Field-R10.49.15.zip" in page
    assert "autograde.field.v10" in scripts["model"] and "autograde.field.v9" not in scripts["model"]
    assert "report.portal_release === 'R10.49.15'" in scripts["network"]
    assert "R10.49.14" not in page + "".join(scripts.values())
    tasks = json.loads(scripts["room"].split("const tests = ")[1].split(";", 1)[0])
    keys = json.loads(scripts["model"].split("const observations = ")[1].split(";", 1)[0])
    assert keys == [key for key, _, _ in tasks] == [
        "installation", "publish", "login", "submit", "batch", "feedback", "tabs", "turnover", "reconcile", "restore"]
    prompts = {key: text for key, _, text in tasks}
    assert "R10.49.15" in prompts["installation"] and "A·B·C" in prompts["login"]
    for text in ("실패 인원", "공통 피드백 작성", "A·B만 선택", "미리보기에서는 세 학생 모두에게 보이지",
                 "2명에게 공개", "C에게는 보이지", "30점"):
        assert text in prompts["batch"]
    for text in ("확인했어요", "피드백 확인 대기", "B만 남는지", "30 → 100 → 30점", "공식 제출 이력", "A만 확인 시각"):
        assert text in prompts["feedback"]
    assert 'observations.tabs === "blocked"' in scripts["readiness"]
    _, previous = render("R10.49.14")
    assert "공통 피드백" not in previous["room"]
    prior = json.loads(previous["room"].split("const tests = ")[1].split(";", 1)[0])
    assert tasks[-4:] == prior[-4:]


def test_followup_field_matches_reviewed_installers():
    profiles = {name: (outer, editions) for name, outer, editions in builder["_profiles"]()}
    release = "R10.49.16"
    assert release == builder["FOLLOWUP"] and release in builder["ISOLATED"]
    assert profiles[release] == (
        "6dcd92537f6fbd8427849d9e50995ab0c910f1791040f77e78cc9ef20b4c0a59", {
            "standard": "f9ea99e0c05196ef20712e3ec11fe33ec92b117ccc7664a3201219bec9d427a7",
            "google": "aa4d064aeb2f9f4bd04c2a90452419df35bc58cf890e17fa7f1dad9fb3f2f5bf",
        })


def test_followup_field_differentiates_acknowledgement_from_newest_submission():
    page, scripts = render("R10.49.16")
    assert "Autograde-Field-R10.49.16.zip" in page
    assert "autograde.field.v11" in scripts["model"] and "autograde.field.v10" not in scripts["model"]
    assert "report.portal_release === 'R10.49.16'" in scripts["network"]
    assert "R10.49.15" not in page + "".join(scripts.values())
    tasks = json.loads(scripts["room"].split("const tests = ")[1].split(";", 1)[0])
    keys = json.loads(scripts["model"].split("const observations = ")[1].split(";", 1)[0])
    assert keys == [key for key, _, _ in tasks] == [
        "installation", "publish", "login", "submit", "batch", "feedback", "followup",
        "tabs", "turnover", "reconcile", "restore"]
    prompts = {key: text for key, _, text in tasks}
    assert "R10.49.16" in prompts["installation"] and "A·B만 선택" in prompts["batch"]
    for text in ("재제출 대기", "C는 목록에 없는지", "피드백 이후 변화", "코드 비교"):
        assert text in prompts["feedback"]
    for text in ("확인 응답 없음", "B만 남아야", "30 → 100 → 30점", "이전 최고 100점", "#1과 #3", "점수 유지"):
        assert text in prompts["followup"]
    _, prior = render("R10.49.15")
    assert "followup" not in prior["model"] and "피드백 이후 변화" not in prior["room"]
    assert tasks[-4:] == json.loads(prior["room"].split("const tests = ")[1].split(";", 1)[0])[-4:]


def test_guided_field_accepts_reviewed_individual_edition_archives():
    release = builder["GUIDED"]
    assert release == "R10.49.17" and release in builder["ISOLATED"]
    profiles = {name: editions for name, _, editions in builder["_profiles"]()}
    assert profiles[release] == {
        "standard": "5ab47ad97311481b63d1d8ddb729fd86d3e7ad047e19618eca0e67d9a8b8afb1",
        "google": "f4b56028ae38476850e87cf7e298b48d74c90e2e592a775d6dc2070106377242",
    }


def test_guided_field_compares_public_decimal_examples_and_keeps_the_note_on_version_one():
    from decimal import Context, Decimal

    page, scripts = render("R10.49.17")
    assert "Autograde-Field-R10.49.17.zip" in page
    assert "report.portal_release === 'R10.49.17'" in scripts["network"]
    assert "autograde.field.v12" in scripts["model"] and "autograde.field.v11" not in scripts["model"]
    assert "R10.49.16" not in page + "".join(scripts.values())
    tasks = json.loads(scripts["room"].split("const tests = ")[1].split(";", 1)[0])
    keys = json.loads(scripts["model"].split("const observations = ")[1].split(";", 1)[0])
    assert keys == [key for key, _, _ in tasks] == [
        "installation", "publish", "login", "submit", "batch", "compare", "feedback", "version",
        "followup", "tabs", "turnover", "reconcile", "restore"]
    prompts = {key: text for key, _, text in tasks}
    for text in ("버전 1", "서버 제출본으로 이어서 실습", "교수자 피드백 보기", "입력 비교",
                 "비교 실행", "공식 제출은 1건", "확인 응답은 없어야"):
        assert text in prompts["compare"]
    for value in (1, 2):
        output = Context(prec=2).divide(Decimal(value), Decimal(3))
        assert f"입력 {value}은 {output}" in prompts["compare"] or f"입력 {value}는 {output}" in prompts["compare"]
    correct = Context(prec=28).divide(Decimal(2), Decimal(3))
    assert str(correct) in prompts["feedback"]
    for text in ("확인했어요", "B만 남는지", "제출 전 확인하기", "코드 비교", "30 → 100점"):
        assert text in prompts["feedback"]
    for text in ("복습하러 가기", "버전 1의 피드백이 보이면 실패", "공식 제출 이력", "이전 최고 30점", "공식 제출 2건"):
        assert text in prompts["version"]
    _, previous = render("R10.49.16")
    older = json.loads(previous["room"].split("const tests = ")[1].split(";", 1)[0])
    assert tasks[1:5] == older[1:5] and tasks[-5:] == older[-5:]
    assert "복습하러 가기" not in previous["room"]


def test_maintenance_kit_checks_new_installation_evidence_without_changing_previous_observations():
    release = builder["MAINTENANCE"]
    assert release == "R10.49.18" and release in builder["ISOLATED"]
    profiles = {name: editions for name, _, editions in builder["_profiles"]()}
    assert profiles[release] == {
        "standard": "eb4e277ab5f62c638b567f3b1253256f4bdcb1794978b0d2832adfc24a836989",
        "google": "6eaa4f595bcff55bbcf72919f9046c63f69848a5a051b59c944c003532e460b8",
    }
    page, scripts = render(release)
    assert f"Autograde-Field-{release}.zip" in page
    assert f"report.portal_release === '{release}'" in scripts["network"]
    assert "autograde.field.v13" in scripts["model"] and "autograde.field.v12" not in scripts["model"]
    assert "R10.49.17" not in page + "".join(scripts.values())
    _, older = render("R10.49.17")
    tasks, prior = (json.loads(view["room"].split("const tests = ")[1].split(";", 1)[0])
                    for view in (scripts, older))
    keys = json.loads(scripts["model"].split("const observations = ")[1].split(";", 1)[0])
    assert len(keys) == 13 and keys == [key for key, _, _ in tasks]
    assert tasks[1:] == prior[1:] and keys[0] == "installation"
    for text in ("R10.49.18-standard", "R10.49.18-google", "이전 판의 ZIP", "작업자 4개"):
        assert text in tasks[0][2]
    assert "R10.49.18" not in "".join(older.values())


def test_current_field_workflow_tracks_saved_code_and_bicycle_grading_only():
    release = builder["LEARNER"]
    version, archive, kits = next(p for p in builder["_profiles"]() if p[0] == release)
    assert version == "R10.49.20" and release in builder["ISOLATED"]
    assert archive == "32b1256b8437acbdf025f48c4011188704e25a15daabc138679a70fa48f4a748"
    assert kits == {
        "standard": "3bbe50ae66729bd025235a2f9073c281d0eae70861f7d52910ea478791abc385",
        "google": "c4dcbc561603d9fa6890c8f7b58ed9bb6cca4db5d77631e82376e79c6663b4e0",
    }
    page, view = render(release)
    assert f"report.portal_release === '{release}'" in view["network"]
    assert "autograde.field.v14" in view["model"] and "autograde.field.v13" not in view["model"]
    assert f"Autograde-Field-{release}.zip" in page
    questions = json.loads(view["room"].split("const tests = ")[1].split(";", 1)[0])
    prompts = {key: description for key, _, description in questions}
    assert len(prompts) == len(questions)
    assert list(prompts) == ["installation", "publish", "login", "copycheck", "submit", "batch",
                             "compare", "feedback", "version", "followup", "tabs", "turnover", "reconcile", "restore"]
    assert all(key not in view["room"] for key in ("Decimal", "30점", "0.33", "0.67"))
    for key, terms in {
        "publish": ["Instructor.zip", "검증용 오답 0점", "공개 예제 3개"],
        "copycheck": ["Ctrl+S", "취소", "다시 저장", "파일 확인했어요", "main.py", "0건"],
        "submit": ["60점", "피드백"], "batch": ["A·B", "C에게는 보이지"],
        "compare": ["40분과 41분", "500", "1건"], "feedback": ["500과 1000", "60 → 100점"],
        "version": ["최신 점수 100점", "이전 최고 60점", "공식 제출 2건"],
        "followup": ["60 → 100 → 60점", "이전 최고 100점"],
        "reconcile": ["최신 60점", "최고 100점"],
    }.items():
        assert all(t in prompts[key] for t in terms)
    _, earlier = render("R10.49.18")
    assert "copycheck" not in earlier["model"] and "Decimal" in earlier["room"]
